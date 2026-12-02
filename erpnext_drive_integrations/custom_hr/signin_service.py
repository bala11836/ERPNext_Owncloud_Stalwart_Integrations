"""The sign-in service's calls for device and presence security (P172), in one place.

The ERP calls the sign-in service (authentik) with the same issuing account as phone sign-up (P82): the site
config `cloud_signup_authentik` (url, token), filled from the private deployment profile, never from code. The calls
are the sign-in service's `integrations/authentik/app-keys/CONTRACT.md` section 8 (P173, the sign-in half):

* **Commands** through one policy, `app-keys-command`, and authentik's policy test API: found once
  (`GET /api/v3/policies/all/?search=app-keys-command`, the exact name), then
  `POST /api/v3/policies/all/<pk>/test/` with `{"user": <person pk>, "context": {"action", "reason"}}`. A success is
  `passing` true with `APP_KEYS_OK {json}`; a refusal `passing` false with `APP_KEYS_REFUSED <code>` (`caller`,
  `command`, `reason`, `user-not-allowed`, `user-protected`, `suspension-by-admin`).
  * `suspend_key(user, reason)`, `lift_suspension(user, reason)`, `end_second_device_sessions(user, reason)`,
    `status(user)`.
* **The phone key's public key** (8.3): `GET /api/v3/core/users/<pk>/`, `attributes.app_keys[<key pk>]` with
  `kind` `phone`: `public_key_spki` (DER, standard base64), kept in the cache for `KEY_CACHE_SECONDS` and forgotten
  on a suspension or a lift.

The person is found by user name (`GET /api/v3/core/users/?username=`), their mail address in small letters (P82,
`signup.username`). No token, key or link is ever put into an error or a log line.
"""
import base64
import json
import urllib.parse

import frappe

CONFIG_KEY = 'cloud_signup_authentik'
KEY_CACHE_SECONDS = 600
POLICY = 'app-keys-command'
ACTIONS = ('suspend', 'lift_suspension', 'end_second_device_sessions', 'status')
REASON_MAX = 280


class Unavailable(Exception):
    """The sign-in service is not set up here or could not do it. The message names no secret."""


def config():
    value = frappe.conf.get(CONFIG_KEY) or {}
    url = str(value.get('url') or '').rstrip('/') if isinstance(value, dict) else ''
    token = value.get('token') if isinstance(value, dict) else None
    if not url.startswith('https://') or not isinstance(token, str) or len(token) < 20:
        raise Unavailable('The sign-in service is not set up for device security on this site.')
    return url, token


def client():
    from erpnext_drive_integrations.phone_app import signup_authentik
    url, token = config()
    return signup_authentik.Client(url, token)


def username(user):
    return str(user or '').strip().lower()


class Refused(Unavailable):
    """The sign-in service refused the command (`APP_KEYS_REFUSED <code>`)."""

    def __init__(self, code):
        super().__init__(f'The sign-in service refused it ({code}).')
        self.code = code


def _client_call(method, path, data=None):
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        return client().call(method, path, data, ok=(200, 201, 204))
    except signup_authentik.SigninServiceError as error:
        raise Unavailable(str(error)) from None


def policy_pk():
    """The command policy's pk, found once and kept in the cache."""
    key = 'p172:app-keys-command-pk'
    try:
        found = frappe.cache.get_value(key)
    except Exception:  # noqa: BLE001
        found = None
    if found:
        return found
    rows = (_client_call('GET', 'policies/all/?' + urllib.parse.urlencode({'search': POLICY})) or {}).get(
        'results') or []
    exact = [row for row in rows if row.get('name') == POLICY and row.get('pk')]
    if len(exact) != 1:
        raise Unavailable('The sign-in service has no app-keys command yet.')
    try:
        frappe.cache.set_value(key, str(exact[0]['pk']), expires_in_sec=24 * 3600)
    except Exception:  # noqa: BLE001
        pass
    return str(exact[0]['pk'])


def person_pk(user):
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        person = client().user(username(user))
    except signup_authentik.SigninServiceError as error:
        raise Unavailable(str(error)) from None
    if not person or person.get('pk') is None:
        raise Unavailable('The sign-in service does not know this person.')
    return person['pk']


def reason_text(reason):
    """1 to 280 characters, not padded (the command refuses anything else)."""
    text = ' '.join(str(reason or '').split())[:REASON_MAX].strip()
    return text or 'ERP'


def command(user, action, reason=None):
    """One command; answers the APP_KEYS_OK object, or raises Refused (its code) or Unavailable."""
    if action not in ACTIONS:
        raise ValueError(action)
    context = {'action': action}
    if action != 'status':
        context['reason'] = reason_text(reason)
    answer = _client_call('POST', f'policies/all/{urllib.parse.quote(policy_pk(), safe="")}/test/',
                          {'user': person_pk(user), 'context': context}) or {}
    messages = [str(m) for m in answer.get('messages') or []]
    if answer.get('passing') is True and messages and messages[0].startswith('APP_KEYS_OK'):
        body = messages[0][len('APP_KEYS_OK'):].strip()
        try:
            return json.loads(body) if body else {}
        except ValueError:
            return {}
    refused = next((m for m in messages if m.startswith('APP_KEYS_REFUSED')), '')
    raise Refused(refused[len('APP_KEYS_REFUSED'):].strip() or 'unknown')


def _key_cache(user):
    return 'p172:phone-key:' + username(user)


def forget_key(user):
    try:
        frappe.cache.delete_value(_key_cache(user))
    except Exception:  # noqa: BLE001 - a cache that is down holds nothing to forget
        pass


def suspend_key(user, reason):
    forget_key(user)
    return command(user, 'suspend', reason)


def lift_suspension(user, reason):
    forget_key(user)
    return command(user, 'lift_suspension', reason)


def end_second_device_sessions(user, reason='erp'):
    return command(user, 'end_second_device_sessions', reason)


def status(user):
    return command(user, 'status')


def phone_public_key(user):
    """The enrolled phone key's public key, as {'spki': <DER, standard base64>}, or Unavailable."""
    key = _key_cache(user)
    try:
        found = frappe.cache.get_value(key)
    except Exception:  # noqa: BLE001
        found = None
    if isinstance(found, dict):
        return found
    pk = person_pk(user)
    person = _client_call('GET', f'core/users/{urllib.parse.quote(str(pk), safe="")}/') or {}
    records = ((person.get('attributes') or {}).get('app_keys') or {})
    phones = [r for r in (records.values() if isinstance(records, dict) else []) if isinstance(r, dict)
              and r.get('kind') == 'phone' and r.get('public_key_spki')]
    if len(phones) != 1:
        raise Unavailable('The sign-in service gives no single phone key for this person.')
    try:
        base64.b64decode(phones[0]['public_key_spki'], validate=True)
    except (ValueError, TypeError):
        raise Unavailable('The phone key could not be read.') from None
    value = {'spki': phones[0]['public_key_spki']}
    try:
        frappe.cache.set_value(key, value, expires_in_sec=KEY_CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    return value
