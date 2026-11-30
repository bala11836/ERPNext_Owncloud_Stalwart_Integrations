"""Our native phone app's sign-in on this site (P134): its OAuth client and its Android App Link file.

The app signs in in the phone's browser with Frappe's own OAuth (`frappe.integrations.oauth2.authorize`,
`get_token`, `revoke_token`; PKCE S256, a public client without a secret) and comes back through an https App Link,
`https://<this site's host><link_path>`. Android opens that link in the app only when this host serves
`/.well-known/assetlinks.json` naming the app and its signing certificate, without a sign-in.

Everything comes from the private deployment profile, as the site config key `cloud_native_app`:

    client_id     the OAuth client's ID: 8 to 40 small letters or digits. Not a secret; the app build has the same
                  (`erpClientId`).
    package       the Android app ID, for example `com.example.app` (`erpAppId`).
    fingerprints  the SHA-256 fingerprint(s) of the app's signing certificate(s), 32 pairs of hex digits joined
                  by colons. Without one, `/.well-known/assetlinks.json` answers 404.
    link_path     the return link's path (`erpAppLinkPath`), default `/app/signed-in`.
    app_name      the client's name in the Desk, default `Unformat app`.

Nothing here is a setting for the admin panel: these are details of one deployment and its app build.
`ensure_client` (after every migrate and every test-copy bootstrap) makes the client exactly as described; a client
changed by hand is put back. Without `cloud_native_app` nothing is made or changed. portal/mobile.py accepts the
client's tokens (with `cloud_native_mobile_enabled` on), bound to the browser's sign-in session as for every native
client.
"""
import json
import re
from urllib.parse import urlsplit

import frappe

CONFIG_KEY = 'cloud_native_app'
DEFAULT_LINK_PATH = '/app/signed-in'
DEFAULT_APP_NAME = 'Unformat app'
SCOPES = 'all openid'
ASSETLINKS_PATH = '/.well-known/assetlinks.json'
ASSETLINKS_METHOD = 'erpnext_drive_integrations.portal.native_app.assetlinks'

CLIENT_ID = re.compile(r'[a-z0-9]{8,40}')
PACKAGE = re.compile(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+')
FINGERPRINT = re.compile(r'[0-9A-F]{2}(:[0-9A-F]{2}){31}')
LINK_PATH = re.compile(r'(/[A-Za-z0-9._-]+)+')
APP_NAME = re.compile(r'[A-Za-z0-9 ._-]{1,60}')


class ConfigError(ValueError):
    """The deployment profile's `cloud_native_app` cannot be used as it is."""


def read(value):
    """The checked description of the app, or None when the site has none. Raises ConfigError on a wrong value, so a
    typo in the profile is found at the migrate instead of a sign-in that fails on a phone."""
    if value in (None, '', {}):
        return None
    if not isinstance(value, dict):
        raise ConfigError(CONFIG_KEY + ' must be an object')
    unknown = set(value) - {'client_id', 'package', 'fingerprints', 'link_path', 'app_name'}
    if unknown:
        raise ConfigError(CONFIG_KEY + ' has unknown keys: ' + ', '.join(sorted(unknown)))
    client_id = str(value.get('client_id') or '')
    if not CLIENT_ID.fullmatch(client_id):
        raise ConfigError('client_id must be 8 to 40 small letters or digits')
    package = str(value.get('package') or '')
    if package and not PACKAGE.fullmatch(package):
        raise ConfigError('package must be an Android app ID such as com.example.app')
    prints = value.get('fingerprints') or []
    if isinstance(prints, str):
        prints = [prints]
    prints = [str(p).strip().upper() for p in prints]
    if any(not FINGERPRINT.fullmatch(p) for p in prints):
        raise ConfigError('each fingerprint must be a SHA-256: 32 pairs of hex digits joined by colons')
    if prints and not package:
        raise ConfigError('fingerprints need the package they belong to')
    link_path = str(value.get('link_path') or DEFAULT_LINK_PATH)
    if not LINK_PATH.fullmatch(link_path) or '..' in link_path:
        raise ConfigError('link_path must be a plain path such as /app/signed-in')
    app_name = str(value.get('app_name') or DEFAULT_APP_NAME)
    if not APP_NAME.fullmatch(app_name):
        raise ConfigError('app_name: 1 to 60 letters, digits, spaces, dots, dashes or underscores')
    return {'client_id': client_id, 'package': package, 'fingerprints': list(dict.fromkeys(prints)),
            'link_path': link_path, 'app_name': app_name}


def redirect_uri(app, host_name):
    """`https://<this site's host><link_path>`: the return link is always on the site's own host, where the proxy
    serves the App Link file."""
    parts = urlsplit(str(host_name or ''))
    if parts.scheme != 'https' or not parts.hostname:
        raise ConfigError('the site needs host_name as https://<host> for the app\'s return link')
    host = parts.hostname + (f':{parts.port}' if parts.port else '')
    return 'https://' + host + app['link_path']


def client_values(app, host_name):
    """The OAuth Client as the app needs it: public (no secret at the token endpoint; PKCE S256 is enforced by
    portal/mobile.py), Authorization Code, scopes `all openid`, no consent page, one redirect URI."""
    uri = redirect_uri(app, host_name)
    return {'app_name': app['app_name'], 'scopes': SCOPES, 'grant_type': 'Authorization Code', 'response_type': 'Code',
            'token_endpoint_auth_method': 'None', 'skip_authorization': 1, 'redirect_uris': uri,
            'default_redirect_uri': uri}


def statements(app):
    """The Digital Asset Links statement list, or None when the site names no app or no fingerprint."""
    if not app or not app['package'] or not app['fingerprints']:
        return None
    return [{'relation': ['delegate_permission/common.handle_all_urls'],
             'target': {'namespace': 'android_app', 'package_name': app['package'],
                        'sha256_cert_fingerprints': app['fingerprints']}}]


def current():
    """This site's app, or None. A wrong value counts as none here (it is reported at the migrate)."""
    try:
        return read(frappe.conf.get(CONFIG_KEY))
    except ConfigError:
        return None


def client_id():
    app = current()
    return app['client_id'] if app else None


def ensure_client():
    """Make or put back the app's OAuth client (after_migrate and the test-copy bootstrap). Idempotent; returns
    `created`, `updated`, `unchanged`, or None when the site has no app."""
    app = read(frappe.conf.get(CONFIG_KEY))
    if not app:
        return None
    values = client_values(app, frappe.conf.get('host_name'))
    if not frappe.db.exists('OAuth Client', app['client_id']):
        doc = frappe.get_doc({'doctype': 'OAuth Client', **values})
        doc.insert(ignore_permissions=True, set_name=app['client_id'])
        frappe.db.commit()
        return 'created'
    doc = frappe.get_doc('OAuth Client', app['client_id'])
    changed = {k: v for k, v in values.items() if str(doc.get(k) or '') != str(v)}
    if not changed:
        return 'unchanged'
    doc.update(changed)
    doc.save(ignore_permissions=True)
    frappe.db.commit()
    return 'updated'


@frappe.whitelist(allow_guest=True, methods=['GET'])
def assetlinks():
    """`/.well-known/assetlinks.json`, public. The proxy sends exactly that path (GET only) here (register FRAPPE-14):
    Frappe answers every other `/.well-known/` path itself and has no hook for this one. 404 without an app."""
    from werkzeug.wrappers import Response
    found = statements(current())
    if not found:
        return Response('Not found\n', status=404, mimetype='text/plain')
    return Response(json.dumps(found, indent=2) + '\n', status=200, mimetype='application/json')

