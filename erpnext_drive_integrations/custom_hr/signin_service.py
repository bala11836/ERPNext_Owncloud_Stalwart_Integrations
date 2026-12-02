"""The sign-in service's calls for device and presence security (P172), in one place.

The ERP calls the sign-in service (authentik) with the same issuing account as phone sign-up (P82): the site
config `cloud_signup_authentik` (url, token), filled from the private deployment profile, never from code. The
calls and their exact paths are the sign-in service's: its `integrations/authentik/app-keys/CONTRACT.md` (P173, the
sign-in half). **Until that contract names them, the paths below are placeholders** (`PATHS`), and the tests mock
this module; nothing else in the ERP knows a path.

* `suspend_key(user, reason)`: the person's phone key stops signing in (an absent-day incident).
* `lift_suspension(user, reason)`: HR's or the admin's decision to restore it.
* `end_second_device_sessions(user)`: the person's laptop, desktop, thin-client and tablet sessions end at the
  sign-in service (the network rule; an incident).
* `phone_public_key(user)`: the enrolled phone key's public key, as a JWK (EC P-256), to check what the phone signs
  (the check-in, the heartbeat). Kept in the cache for `KEY_CACHE_SECONDS`, and forgotten when the key changes
  (a re-key) or is suspended.

The user name in the sign-in service is the person's mail address in small letters (P82, `signup.username`). No
token, key or link is ever put into an error or a log line.
"""
import urllib.parse

import frappe

CONFIG_KEY = 'cloud_signup_authentik'
KEY_CACHE_SECONDS = 600
# Placeholders until the sign-in service's CONTRACT.md (P173) names them. One place to change.
PATHS = {
    'suspend': 'custom/app-keys/{user}/suspend/',
    'lift': 'custom/app-keys/{user}/lift/',
    'end_second': 'custom/app-keys/{user}/end-second-device-sessions/',
    'public_key': 'custom/app-keys/{user}/phone-key/',
}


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


def _path(name, user):
    return PATHS[name].format(user=urllib.parse.quote(username(user), safe=''))


def _call(method, name, user, data=None):
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        return client().call(method, _path(name, user), data, ok=(200, 201, 204))
    except signup_authentik.SigninServiceError as error:
        raise Unavailable(str(error)) from None


def _key_cache(user):
    return 'p172:phone-key:' + username(user)


def forget_key(user):
    try:
        frappe.cache.delete_value(_key_cache(user))
    except Exception:  # noqa: BLE001 - a cache that is down holds nothing to forget
        pass


def suspend_key(user, reason):
    forget_key(user)
    return _call('POST', 'suspend', user, {'reason': str(reason or '')[:200]})


def lift_suspension(user, reason):
    forget_key(user)
    return _call('POST', 'lift', user, {'reason': str(reason or '')[:200]})


def end_second_device_sessions(user):
    return _call('POST', 'end_second', user, {})


def phone_public_key(user):
    """The enrolled phone key's public key (a JWK), or Unavailable."""
    key = _key_cache(user)
    try:
        found = frappe.cache.get_value(key)
    except Exception:  # noqa: BLE001
        found = None
    if isinstance(found, dict):
        return found
    answer = _call('GET', 'public_key', user) or {}
    jwk = answer.get('jwk') if isinstance(answer, dict) else None
    if not isinstance(jwk, dict):
        raise Unavailable('The sign-in service gave no phone key for this person.')
    try:
        frappe.cache.set_value(key, jwk, expires_in_sec=KEY_CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    return jwk
