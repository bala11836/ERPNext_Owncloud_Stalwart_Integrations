"""Mail alerts on the phone (P149; owner, 1 December 2026): the mail server's signed webhook in, content-free alerts
out through the phones' push path (`mobile_push`). The rules are in `mail_rules.py`.

Private site config `cloud_mail_alerts` (never in this repository; see `integrations/mail/README.md`):
- `signature_key_file` and, while the key is being changed, `previous_signature_key_file`: files readable by the
  Frappe user only and outside the site folder, each holding a key the mail server may sign with;
- `jmap_url`: the mail server's address as the ERP reaches it;
- `account_reader_file`: the JSON file the mail set-up writes (`login`, `secret`) for its account-listing login,
  which may only list accounts (`sysAccountGet`).
`cloud_mail_logins` (optional, private): {ERP user: mail login}, the same table as the sign-in service's mail scope;
without it a person's mail login is their own address. Only enabled system users count.

Admin settings (Notification Service Settings): `mail_alerts` (on), `mail_quiet_at_night` (on), and the four
numbers in `mail_rules.LIMITS`. `cloud_features.mail_alerts: false` switches it off too.
"""
import base64
import datetime
import gzip
import json
import urllib.request

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import now_datetime

from erpnext_drive_integrations.notifications import mail_rules, rules, service

CACHE = 'cloud_mail_alerts:'
REFUSED_ALERT_AFTER = 5          # refused signatures within REFUSED_WINDOW before the admin inbox is told
REFUSED_WINDOW = 600


def _config():
    return frappe.conf.get('cloud_mail_alerts') or {}


def _read_file(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read().strip()


def _doc():
    try:
        return frappe.get_cached_doc(service.SETTINGS)
    except Exception:   # noqa: BLE001 - the settings may not exist before the migrate
        return {}


def _switch(name, default=True):
    value = _doc().get(name)
    return default if value in (None, '') else bool(int(value))


def numbers():
    """The admin's four numbers, checked; a stored value out of its limits falls back to its default."""
    doc = _doc()
    try:
        return mail_rules.settings({name: doc.get(name) for name in mail_rules.LIMITS})
    except mail_rules.RuleError:
        _log_once('settings', 'Mail alerts: a setting is out of its limits; the defaults apply.')
        return mail_rules.settings()


def enabled():
    return (service._feature('mail_alerts') and service._feature('mobile_push') and bool(_config().get('signature_key_file'))
            and _switch('mail_alerts'))


def _log_once(key, text):
    """A fixed text, at most once an hour per kind of trouble: the same failure on every event must not fill the log."""
    if frappe.cache.get_value(CACHE + 'logged:' + key):
        return
    frappe.cache.set_value(CACHE + 'logged:' + key, 1, expires_in_sec=3600)
    frappe.log_error('Mail alerts', text)


def _keys():
    config, keys = _config(), []
    for name in ('signature_key_file', 'previous_signature_key_file'):
        if config.get(name):
            try:
                keys.append(_read_file(config[name]))
            except OSError:
                _log_once('key-' + name, f'Mail alerts: the file named by {name} could not be read.')
    return keys


def _refused():
    """Count refused signatures; tell the admin inbox, at most once an hour, when they keep coming."""
    key = CACHE + 'refused'
    count = (frappe.cache.get_value(key) or 0) + 1
    frappe.cache.set_value(key, count, expires_in_sec=REFUSED_WINDOW)
    if count < REFUSED_ALERT_AFTER or frappe.cache.get_value(CACHE + 'refused-told'):
        return
    frappe.cache.set_value(CACHE + 'refused-told', 1, expires_in_sec=3600)
    try:
        from erpnext_drive_integrations.admin_alerts import api as inbox
        if inbox.enabled():
            inbox.upsert('mail-alerts', {'key': 'signature-refused', 'severity': 'warning', 'state': 'open',
                                         'title': 'Mail alerts: webhook calls with a wrong signature',
                                         'detail': f'{count} or more in {REFUSED_WINDOW // 60} minutes. Check the key '
                                                   'files on the mail server and the ERP (a change of key, or someone '
                                                   'calling the method).', 'host': '', 'link': ''})
    except Exception as error:   # noqa: BLE001 - telling the inbox must never break the webhook
        _log_once('inbox', 'Mail alerts: the admin inbox could not be told (' + type(error).__name__ + ').')


def _accounts():
    """The mail server's accounts (id, type, names, groups), through the account-listing login."""
    config = _config()
    reader = json.loads(_read_file(config['account_reader_file']))
    credential = base64.b64encode((reader['login'] + ':' + reader['secret']).encode()).decode()
    body = json.dumps({'using': ['urn:ietf:params:jmap:core'],
                       'methodCalls': [['x:Account/get', {'properties': ['id', '@type', 'name', 'emailAddress',
                                                                         'memberGroupIds']}, 'a']]}).encode()
    request = urllib.request.Request(config['jmap_url'].rstrip('/') + '/jmap', data=body, headers={
        'Authorization': 'Basic ' + credential, 'Content-Type': 'application/json'})
    del credential, reader
    with urllib.request.urlopen(request, timeout=15) as response:
        data = response.read()
    if data[:2] == b'\x1f\x8b':
        data = gzip.decompress(data)
    name, result, _ = json.loads(data)['methodResponses'][0]
    if name == 'error':
        raise ValueError('The mail server refused the account list.')
    return result.get('list') or []


def directory(missing=(), keep=None):
    """{'owners': {mailbox: users}, 'groups': {account: groups}}, kept for `mail_owners_seconds`. A mailbox not in it
    forces one refresh, at most once a minute."""
    keep = keep or mail_rules.LIMITS['mail_owners_seconds'][0]
    cached = frappe.cache.get_value(CACHE + 'directory')
    if cached is not None:
        if not any(m not in cached['owners'] for m in missing) or frappe.cache.get_value(CACHE + 'forced'):
            return cached
        frappe.cache.set_value(CACHE + 'forced', 1, expires_in_sec=60)
    users = frappe.get_all('User', filters={'enabled': 1, 'user_type': 'System User',
                                            'name': ['not in', ['Guest', 'Administrator']]}, pluck='name')
    accounts = _accounts()
    logins = mail_rules.logins_by_address(users, frappe.conf.get('cloud_mail_logins'))
    table = {'owners': mail_rules.owners(accounts, logins), 'groups': mail_rules.groups(accounts)}
    frappe.cache.set_value(CACHE + 'directory', table, expires_in_sec=keep)
    return table


def _once(key, seconds):
    """True the first time within `seconds` (a throttle shared by all workers)."""
    if not seconds:
        return True
    if frappe.cache.get_value(CACHE + key):
        return False
    frappe.cache.set_value(CACHE + key, 1, expires_in_sec=seconds)
    return True


def _send(found, limits):
    from erpnext_drive_integrations.mobile_push import sender
    table = directory()
    if any(m not in table['owners'] for m in {mail_rules.jmap_id(a) for _, _, a, _ in found}):
        table = directory({mail_rules.jmap_id(a) for _, _, a, _ in found}, limits['mail_owners_seconds'])
    alerts = mail_rules.changes(found, lambda mailbox: table['groups'].get(mailbox, []))
    in_day = rules._in_day(now_datetime(), service.timing())
    quiet = _switch('mail_quiet_at_night')
    sent = 0
    for kind, mailbox in alerts:
        users = table['owners'].get(mailbox) or []
        if not users:
            continue
        if kind == mail_rules.READ and not _once('read:' + mailbox, limits['mail_read_every_seconds']):
            continue
        recently = kind == mail_rules.NEW_MAIL and not _once('sounded:' + mailbox, limits['mail_sound_every_seconds'])
        sender.send(users, kind, marks={user: mailbox for user in users},
                    extra={'sound': mail_rules.sound(kind, in_day, quiet, recently)}, include_actor=True)
        sent += 1
    return sent


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=600, seconds=60)
def stalwart_events():
    """The mail server's webhook. Refused unless signed with a current key; the body is never stored or logged, and
    anything that goes wrong after the signature check is logged as a fixed text with the error's type only."""
    if not enabled():
        return {'alerts': 0, 'ignored': True}
    body = frappe.request.get_data(cache=False) or b''
    if len(body) > mail_rules.MAX_BODY:
        frappe.throw('Too large.', frappe.ValidationError)
    if not mail_rules.signed(_keys(), body, frappe.get_request_header('X-Signature')):
        del body
        _refused()
        frappe.throw('Not signed.', frappe.PermissionError)
    try:
        payload = json.loads(body)
        del body
        limits = numbers()
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        found = [e for e in mail_rules.events(payload, now, limits['mail_max_age_seconds'])
                 if _once('event:' + e[0], limits['mail_max_age_seconds'])]
        del payload
        return {'alerts': _send(found, limits) if found else 0}
    except (ValueError, mail_rules.RuleError):
        _log_once('batch', 'Mail alerts: a signed batch could not be read.')
        return {'alerts': 0}
    except Exception as error:   # noqa: BLE001 - see the docstring: no traceback with local values
        _log_once('failed-' + type(error).__name__, 'Mail alerts failed (' + type(error).__name__ + ').')
        return {'alerts': 0}
