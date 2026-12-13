"""Approving a thin client from the phone app (P234; owner, 13 December 2026), the rules with no Frappe.

A thin client that waits for an approval shows the code an administrator types and, beside it, a QR code. A person
with the role "Approves Thin Clients" (given by the admin, owner: "those with approved role can add that client")
scans it in the phone app and signs with the phone key. The ERP checks the request (`phone_approval.py`) and asks the
approval service next to the control server (`integrations/headscale/thinclient_approval.py`) to approve it; the ERP
never holds the control server's API key.

The QR code's text (the thin client's `tcapproval.qr_text`): `UFTC1:<code>:<machine key>:<time>:<name>`.

Site config `cloud_thinclient_approval` (written by the deployment profile, never in Git):
  {"url": "http://100.64.0.10:8087", "token": "<the service's token, from the password manager>"}
`enabled: false`, or no block, turns the phone path off (`not_available`); the typed-code path is not affected.
"""
import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request

ROLE = 'Approves Thin Clients'   # the owner's wording ("approves thin clients"), given in the admin panel
METHOD = 'approve_thinclient'
LOG_SUBJECT = 'Thin client approval'
PREFIX = 'UFTC1'
QR = re.compile(r'UFTC1:([A-Za-z0-9_-]{8,64}):([0-9a-f]{32}):([0-9]{9,11}):([a-z][a-z0-9-]{0,62})')
QR_MAX = 300
FUTURE_SECONDS = 120   # fixed: a thin client's clock may run this far ahead of the server's
TIMEOUT = 20
TOKEN = re.compile(r'[A-Za-z0-9._~-]{32,200}')

# The service's refusals, as the app sees them (code, sentence).
SERVICE_REFUSALS = {
    'unknown_code': 'No thin client is waiting with this code. It may be approved already, or it waited too long: '
                    'restart the thin client and scan its new code.',
    'key_mismatch': 'This code belongs to another device than the thin client that showed it. Nothing was approved. '
                    'Tell the admin.',
    'not_a_thin_client': 'This is not a thin client of ours. Nothing was approved.',
    'daily_limit': 'The approval service has approved as many thin clients as it may today. The admin can still '
                   'approve with the typed code.',
}


class RuleError(ValueError):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def service_config(raw):
    """The checked site config, or None when the phone path is off here. Errors name no secret."""
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise RuleError('cloud_thinclient_approval must be an object.', 'not_available')
    if raw.get('enabled') is False:
        return None
    parts = urllib.parse.urlsplit(raw.get('url') or '')
    ok = False
    if not (parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/')):
        host = parts.hostname or ''
        if parts.scheme == 'https' and re.fullmatch(r'[a-z0-9.-]+', host):
            ok = True
        elif parts.scheme == 'http':
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                address = None
            ok = bool(address and not address.is_loopback and (
                address.is_private or address in ipaddress.ip_network('100.64.0.0/10')))
    if not ok:
        raise RuleError('cloud_thinclient_approval.url must be https, or http on a private address.', 'not_available')
    token = raw.get('token')
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise RuleError('cloud_thinclient_approval.token is missing or too short.', 'not_available')
    return {'url': f'{parts.scheme}://{parts.netloc}', 'token': token}


def parse_qr(text):
    """The scanned QR code's parts, {code, machine_key, time, name}; refused `not_a_thin_client` when it is not a
    thin client's."""
    if not isinstance(text, str) or len(text) > QR_MAX:
        raise RuleError('This QR code is not a thin client\'s approval code.', 'not_a_thin_client')
    match = QR.fullmatch(text.strip())
    if not match:
        raise RuleError('This QR code is not a thin client\'s approval code.', 'not_a_thin_client')
    code, key, when, name = match.groups()
    return {'code': code, 'machine_key': key, 'time': int(when), 'name': name}


def check_age(parsed, now, minutes):
    """A QR code drawn more than `minutes` ago is refused `code_expired`; one more than FUTURE_SECONDS ahead of the
    server's clock is refused `code_time_wrong` (the thin client's clock is wrong). Returns the age in seconds."""
    age = int(now) - int(parsed['time'])
    if age < -FUTURE_SECONDS:
        raise RuleError('The thin client\'s clock is wrong, so its code cannot be checked. Tell the admin.',
                        'code_time_wrong')
    if age > int(minutes) * 60:
        raise RuleError(f'This code was shown more than {int(minutes)} minutes ago. Scan the thin client\'s screen '
                        'again.', 'code_expired')
    return max(age, 0)


class Service:
    """The approval service's one call. Errors are RuleError with the service's code (never the token)."""

    def __init__(self, config, opener=None):
        self.url = config['url'].rstrip('/') + '/approve'
        self._token = config['token']
        self._open = opener or urllib.request.urlopen

    def approve(self, parsed):
        body = json.dumps({'code': parsed['code'], 'machine_key': parsed['machine_key'],
                           'name': parsed['name']}).encode()
        request = urllib.request.Request(self.url, data=body, method='POST', headers={
            'Authorization': 'Bearer ' + self._token, 'Content-Type': 'application/json',
            'Accept': 'application/json'})
        try:
            with self._open(request, timeout=TIMEOUT) as answer:
                data = json.loads(answer.read().decode('utf-8', 'replace') or '{}')
        except urllib.error.HTTPError as error:
            try:
                code = str(json.loads(error.read().decode('utf-8', 'replace')).get('code') or '')
            except (ValueError, AttributeError):
                code = ''
            if code in SERVICE_REFUSALS:
                raise RuleError(SERVICE_REFUSALS[code], code) from None
            raise RuleError('The approval service refused the request. Tell the admin.',
                            'approval_service_error') from None
        except (urllib.error.URLError, OSError, ValueError):
            raise RuleError('The approval service cannot be reached. Try again in a minute, or ask the admin to '
                            'approve with the typed code.', 'approval_service_error') from None
        if not isinstance(data, dict) or data.get('ok') is not True or not re.fullmatch(
                r'[0-9]{1,12}', str(data.get('node_id') or '')):
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return {'node_id': str(data['node_id']), 'name': str(data.get('name') or parsed['name']),
                'until': str(data.get('until') or '')}


def log_subject(result, name):
    return f'{LOG_SUBJECT}: {result}: {name or "-"}'[:140]
