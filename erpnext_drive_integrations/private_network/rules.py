"""Private network devices (P196): every decision about the admin page, with no Frappe, so it is tested on its own.

The admin page lists the private network's devices (Headscale nodes) and lets an administrator approve a waiting
thin-client stick, remove a device, make a one-time key or expire a device now (owner, 7 December 2026: "build me
that admin panel"; a moved stick, or one whose 30 days ran out, waits for an administrator's approval).

Settings live in the site config `cloud_private_network` (written by the deployment profile), with a default and a
range for each, checked here when they are read. The API key is a secret: it is read here and never returned,
shown or logged.
"""
import ipaddress
import re
import urllib.parse

DEFAULT_ROLE = 'System Manager'
DEFAULT_USER = 'admin'                      # the Headscale user that owns tagged devices (the policy's tag owner)
DEFAULT_TAGS = ('tag:thinclient', 'tag:phone', 'tag:server', 'tag:admin')
APPROVE_TAG = 'tag:thinclient'              # an approved stick is always a thin client
KEY_HOURS = (1, 24, 1)                      # one-time key lifetime: minimum, maximum, default
EXPIRY_DAYS = (1, 365, 30)                  # a thin client's time on the network before it needs approval again
TAG = re.compile(r'tag:[a-z0-9][a-z0-9-]{0,30}')
USER = re.compile(r'[A-Za-z0-9._@-]{1,64}')
ROLE = re.compile(r'[A-Za-z0-9 _-]{1,140}')
API_KEY = re.compile(r'[A-Za-z0-9._-]{20,200}')
CODE = re.compile(r'[A-Za-z0-9_-]{8,64}')
AUTH_PREFIX = 'hskey-authreq-'
WEAK_SUFFIX = '-weak'                       # the stick adds it to its name when the PC has fewer than two strong IDs


class SettingsError(ValueError):
    """The site's private-network settings are wrong; the message names no secret."""


def _int(raw, name, low, high, default):
    value = raw.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise SettingsError(f'cloud_private_network.{name} must be a whole number from {low} to {high}.')
    return value


def base_url(value):
    """https on any name, or http only on a private or tailnet address (the control server on the test VM)."""
    if not isinstance(value, str) or not value:
        raise SettingsError('cloud_private_network.base_url is missing.')
    parts = urllib.parse.urlsplit(value)
    if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/'):
        raise SettingsError('cloud_private_network.base_url must be a plain address, like https://vpn.example.com.')
    host = parts.hostname or ''
    if parts.scheme == 'https' and re.fullmatch(r'[a-z0-9.-]+', host):
        return f'https://{parts.netloc}'
    if parts.scheme == 'http':
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address and (address.is_private or address in ipaddress.ip_network('100.64.0.0/10')) \
                and not address.is_loopback:
            return f'http://{parts.netloc}'
    raise SettingsError('cloud_private_network.base_url must be https, or http on a private address.')


def settings(raw, features=None):
    """Checked settings from site config `cloud_private_network`, or None when the page is not set up here.

    {"base_url": "https://vpn.example.com", "api_key": "<from the control server>", "role": "System Manager",
     "service_user": "admin", "tags": ["tag:thinclient", "tag:phone"], "key_hours": 1,
     "thinclient_expiry_days": 30}
    """
    if not raw or (features or {}).get('private_network') is False:
        return None
    if not isinstance(raw, dict):
        raise SettingsError('cloud_private_network must be an object.')
    if raw.get('enabled') is False:
        return None
    key = raw.get('api_key')
    if not isinstance(key, str) or not API_KEY.fullmatch(key):
        raise SettingsError('cloud_private_network.api_key is missing or not a control-server API key.')
    role = raw.get('role') or DEFAULT_ROLE
    if not isinstance(role, str) or not ROLE.fullmatch(role):
        raise SettingsError('cloud_private_network.role must be a role name.')
    user = raw.get('service_user') or DEFAULT_USER
    if not isinstance(user, str) or not USER.fullmatch(user):
        raise SettingsError('cloud_private_network.service_user must be a control-server user name.')
    tags = raw.get('tags') or list(DEFAULT_TAGS)
    if not isinstance(tags, list) or not tags or len(tags) > 12 or not all(
            isinstance(t, str) and TAG.fullmatch(t) for t in tags):
        raise SettingsError('cloud_private_network.tags must be 1 to 12 tags like tag:thinclient.')
    low, high, default = KEY_HOURS
    key_hours = _int(raw, 'key_hours', low, high, default)
    low, high, default = EXPIRY_DAYS
    expiry_days = _int(raw, 'thinclient_expiry_days', low, high, default)
    return {'base_url': base_url(raw.get('base_url')), 'api_key': key, 'role': role, 'service_user': user,
            'tags': list(dict.fromkeys(tags)), 'key_hours': key_hours, 'thinclient_expiry_days': expiry_days}


def public(config):
    """The settings the page may show: everything but the key."""
    return {k: v for k, v in (config or {}).items() if k != 'api_key'}


def may_manage(roles, config):
    return bool(config) and config['role'] in set(roles or ())


def auth_id(code):
    """The control server's auth id from the code a stick shows ("L0UD CCUT yW71 …", with or without the
    hskey-authreq- prefix). None when it is not a code."""
    if not isinstance(code, str):
        return None
    bare = re.sub(r'\s+', '', code)
    if bare.startswith(AUTH_PREFIX):
        bare = bare[len(AUTH_PREFIX):]
    return AUTH_PREFIX + bare if CODE.fullmatch(bare) else None


def node_id(value):
    text = str(value if value is not None else '').strip()
    return text if re.fullmatch(r'[0-9]{1,12}', text) else None


def key_hours(value, config):
    low, high, _ = KEY_HOURS
    try:
        hours = int(value) if value not in (None, '') else config['key_hours']
    except (TypeError, ValueError):
        return None
    return hours if low <= hours <= high else None


def confirmed(typed, expected):
    """A typed confirmation must repeat the device name, the code or the word the page shows, exactly."""
    return isinstance(typed, str) and isinstance(expected, str) and bool(expected) \
        and re.sub(r'\s+', '', typed) == re.sub(r'\s+', '', expected)


def device(node):
    """One device for the page, from a control-server node; no keys."""
    node = node if isinstance(node, dict) else {}
    name = str(node.get('givenName') or node.get('name') or '')
    user = node.get('user') if isinstance(node.get('user'), dict) else {}
    tags = [t for t in (node.get('tags') or []) if isinstance(t, str)]
    return {
        'id': str(node.get('id') or ''),
        'name': name,
        'tags': tags,
        'user': str(user.get('name') or ''),
        'addresses': [a for a in (node.get('ipAddresses') or []) if isinstance(a, str)],
        'online': bool(node.get('online')),
        'last_seen': str(node.get('lastSeen') or ''),
        'expiry': str(node.get('expiry') or ''),
        'weak_fingerprint': name.endswith(WEAK_SUFFIX),
    }


def devices(nodes):
    rows = [device(n) for n in (nodes or []) if isinstance(n, dict)]
    return sorted(rows, key=lambda d: (not d['online'], d['name']))
