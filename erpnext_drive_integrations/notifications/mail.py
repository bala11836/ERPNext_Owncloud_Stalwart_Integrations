"""Mail alerts on the phone (P149; owner, 1 December 2026): the mail server's signed webhook in, content-free alerts
out through the phones' push path (`mobile_push`). The rules are in `mail_rules.py`.

Private site config `cloud_mail_alerts` (never in this repository; see the module README):
- `signature_key_file`: a file, readable by the Frappe user only and outside the site folder, holding the key the
  mail server signs its webhook with;
- `jmap_url` and `account_reader_file`: the mail server's address as the ERP reaches it, and a file holding
  `login:secret` of a mail-server account that may only list accounts (permission `sysAccountGet`), so the ERP
  learns who reaches which mailbox. Nothing else is read with it.
`cloud_mail_logins` (optional, private): {ERP user: mail login}, the same table as the sign-in service's mail scope;
without it a person's mail login is their own address.

Admin settings (Notification Service Settings): `mail_alerts` (on by default) and `mail_quiet_at_night` (on by
default: outside the day window new mail arrives silently). `cloud_features.mail_alerts: false` switches it off too.
"""
import base64
import gzip
import json
import urllib.request

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.notifications import mail_rules, rules, service

CACHE_OWNERS = 'cloud_mail_alerts:owners'
CACHE_READ = 'cloud_mail_alerts:read:'
OWNERS_SECONDS = 600


def _config():
    return frappe.conf.get('cloud_mail_alerts') or {}


def _read_file(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read().strip()


def _setting(name, default=True):
    try:
        value = frappe.get_cached_doc(service.SETTINGS).get(name)
    except Exception:   # noqa: BLE001 - the settings may not exist before the migrate
        return default
    return default if value in (None, '') else bool(int(value))


def enabled():
    return (service._feature('mail_alerts') and service._feature('mobile_push') and bool(_config().get('signature_key_file'))
            and _setting('mail_alerts'))


def _accounts():
    """The mail server's accounts (id, type, names, groups), through the account-listing login."""
    config = _config()
    credential = _read_file(config['account_reader_file'])
    body = json.dumps({'using': ['urn:ietf:params:jmap:core'],
                       'methodCalls': [['x:Account/get', {'properties': ['id', '@type', 'name', 'emailAddress',
                                                                         'memberGroupIds']}, 'a']]}).encode()
    request = urllib.request.Request(config['jmap_url'].rstrip('/') + '/jmap', data=body, headers={
        'Authorization': 'Basic ' + base64.b64encode(credential.encode()).decode(), 'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=15) as response:
        data = response.read()
    if data[:2] == b'\x1f\x8b':
        data = gzip.decompress(data)
    name, result, _ = json.loads(data)['methodResponses'][0]
    if name == 'error':
        raise ValueError('The mail server refused the account list.')
    return result.get('list') or []


def owners(refresh=False):
    """{mailbox JMAP ID: ERP users who reach it}, kept for ten minutes; refreshed at once for a mailbox not known yet."""
    cached = None if refresh else frappe.cache.get_value(CACHE_OWNERS)
    if cached is not None:
        return cached
    users = frappe.get_all('User', filters={'enabled': 1, 'user_type': 'System User',
                                            'name': ['not in', ['Guest', 'Administrator']]}, pluck='name')
    logins = mail_rules.logins_by_address(users, frappe.conf.get('cloud_mail_logins'))
    table = mail_rules.owners(_accounts(), logins)
    frappe.cache.set_value(CACHE_OWNERS, table, expires_in_sec=OWNERS_SECONDS)
    return table


def _read_due(mailbox):
    """At most one `read` alert per mailbox in READ_EVERY_SECONDS: the webmail changes mail often."""
    key = CACHE_READ + mailbox
    if frappe.cache.get_value(key):
        return False
    frappe.cache.set_value(key, 1, expires_in_sec=mail_rules.READ_EVERY_SECONDS)
    return True


@frappe.whitelist(allow_guest=True, methods=['POST'])
def stalwart_events():
    """The mail server's webhook. Refused unless signed with the shared key; the body is never stored or logged."""
    if not enabled():
        frappe.throw('Mail alerts are off.', frappe.PermissionError)
    body = frappe.request.get_data(cache=False) or b''
    if len(body) > mail_rules.MAX_BODY:
        frappe.throw('Too large.', frappe.ValidationError)
    try:
        key = _read_file(_config()['signature_key_file'])
    except OSError:
        frappe.log_error('Mail alerts: no signature key', 'The signature key file could not be read.')
        frappe.throw('Mail alerts are off.', frappe.PermissionError)
    if not mail_rules.signed(key, body, frappe.get_request_header('X-Signature')):
        frappe.throw('Not signed.', frappe.PermissionError)
    try:
        found = mail_rules.changes(json.loads(body))
    except (ValueError, mail_rules.RuleError):
        frappe.throw('Not a batch of mail-server events.', frappe.ValidationError)
    if not found:
        return {'alerts': 0}
    try:
        table = owners()
        if any(mailbox not in table for _, mailbox in found):
            table = owners(refresh=True)
    except (OSError, ValueError, KeyError):
        frappe.log_error('Mail alerts: no account list', 'The mail server did not list its accounts.')
        return {'alerts': 0}
    from erpnext_drive_integrations.mobile_push import sender
    in_day = rules._in_day(now_datetime(), service.timing())
    quiet = _setting('mail_quiet_at_night')
    sent = 0
    for kind, mailbox in found:
        users = table.get(mailbox) or []
        if not users or (kind == mail_rules.READ and not _read_due(mailbox)):
            continue
        sender.send(users, kind, marks={user: mailbox for user in users},
                    extra={'sound': mail_rules.sound(kind, in_day, quiet)}, include_actor=True)
        sent += 1
    return {'alerts': sent}
