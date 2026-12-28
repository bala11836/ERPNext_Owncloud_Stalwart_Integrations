"""The ERP's calls to the private network's control server (Headscale v0.29, REST API /api/v1), with no Frappe.

Every call sends the API key as a bearer token; the key is never put in an error, a log line or an answer. Errors
carry the HTTP status only (P241: never the control server's message, which may repeat what was sent).

Before the first call the server says who it is (`/version`, asked without the key): a container's address can belong to
another program after a restart, which would then be handed the key. A redirect is not followed, for the same reason.
"""
import datetime
import http.client
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 15
NO_ANSWER = (urllib.error.URLError, OSError, ValueError, http.client.HTTPException, RecursionError)   # no answer, or none that can be read
INSIDE = [ipaddress.ip_network(net) for net in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7')]


class HeadscaleError(RuntimeError):
    """code: `another_server` when something else, or nothing that says it is the control server, answers there."""
    def __init__(self, message, status=None, code=''):
        super().__init__(message)
        self.status, self.code = status, code


def log_another_server(error):
    """Something else answers there: one line in the error log an hour, however often a page asks. The row is written after
    the request (defer_insert), so a refusal's rollback, or that of a call that only reads, does not take it away."""
    if getattr(error, 'code', '') != 'another_server':
        return
    import frappe
    try:
        if frappe.cache.set(frappe.cache.make_key('private-network:another-server'), 1, nx=True, ex=3600):
            frappe.log_error(title='private-network: another server answers at the control server\'s address',
                             message='cloud_private_network.base_url', defer_insert=True)
    except Exception:  # noqa: BLE001 - the page still says that the server could not be reached
        pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _open(request, timeout):
    return urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout)


def _inside(host):
    """A bare name (`rules.base_url`) must lead to a private address: our own container network."""
    try:
        ipaddress.ip_address(host)
        return True                     # `rules.base_url` has looked at it
    except ValueError:
        pass
    found = {ipaddress.ip_address(row[4][0].partition('%')[0]) for row in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    return bool(found) and all(any(a in net for net in INSIDE) for a in found)


class Headscale:
    def __init__(self, config, opener=None):
        self.base = config['base_url'].rstrip('/')
        self._key = config['api_key']
        self.user = config['service_user']
        self._open = opener or _open
        self._proved = False

    def _prove(self):
        """The server's own word that it is Headscale, asked without the key. Not a proof against a forger: against a mix-up."""
        if self._proved:
            return
        parts = urllib.parse.urlsplit(self.base)
        try:
            if parts.scheme == 'http' and not _inside(parts.hostname):
                raise ValueError
            with self._open(urllib.request.Request(self.base + '/version', headers={'Accept': 'application/json'}), timeout=TIMEOUT) as answer:
                said = json.loads(answer.read(4096).decode('utf-8', 'replace'))
            if not (isinstance(said, dict) and re.fullmatch(r'v?\d+\.\d+\.\d+\S*', str(said.get('version'))) and said.get('commit')):
                raise ValueError
        except NO_ANSWER as error:
            # 502, 503, 504: the proxy in front says that the control server itself is down
            silent = error.code in (502, 503, 504) if isinstance(error, urllib.error.HTTPError) else isinstance(error, OSError)
            raise HeadscaleError('The control server could not be reached.', code='' if silent else 'another_server') from None
        self._proved = True

    def _call(self, method, path, body=None, query=None):
        self._prove()
        url = self.base + '/api/v1/' + path + ('?' + urllib.parse.urlencode(query) if query else '')
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method, headers={
            'Authorization': 'Bearer ' + self._key, 'Accept': 'application/json',
            **({'Content-Type': 'application/json'} if data is not None else {})})
        try:
            with self._open(request, timeout=TIMEOUT) as answer:
                text = answer.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            # The status only: the control server's own message may repeat what was sent (a key), and errors are logged.
            raise HeadscaleError(f'The control server answered {error.code}.', error.code) from None
        except NO_ANSWER:
            raise HeadscaleError('The control server could not be reached.') from None
        try:
            said = json.loads(text) if text.strip() else {}
        except RecursionError:
            raise HeadscaleError('The control server could not be reached.') from None
        except ValueError:
            raise HeadscaleError('The control server sent an answer that is not JSON.') from None
        if not isinstance(said, dict):
            raise HeadscaleError('The control server could not be reached.')
        return said

    def nodes(self):
        return self._call('GET', 'node').get('nodes') or []

    def register(self, auth_id):
        """A waiting request (a stick's approval code) becomes a node of the service user."""
        node = self._call('POST', 'auth/register', {'user': self.user, 'authId': auth_id}).get('node') or {}
        if not node.get('id'):
            raise HeadscaleError('The control server did not return the approved device.')
        return node

    def set_tags(self, node_id, tags):
        return self._call('POST', f'node/{node_id}/tags', {'tags': list(tags)}).get('node') or {}

    def expire(self, node_id, when=None):
        """Expire now, or set the expiry to `when` (an aware datetime)."""
        query = {'expiry': when.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} if when else None
        return self._call('POST', f'node/{node_id}/expire', query=query).get('node') or {}

    def delete(self, node_id):
        self._call('DELETE', f'node/{node_id}')

    def user_id(self):
        for user in self._call('GET', 'user').get('users') or []:
            if user.get('name') == self.user:
                return str(user.get('id'))
        raise HeadscaleError('The service user is not on the control server.')

    def one_time_key(self, tag, hours):
        """A single-use key for one device with one tag; returned once, never kept here."""
        until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)
        answer = self._call('POST', 'preauthkey', {
            'user': self.user_id(), 'reusable': False, 'ephemeral': False,
            'expiration': until.strftime('%Y-%m-%dT%H:%M:%SZ'), 'aclTags': [tag]})
        key = (answer.get('preAuthKey') or {}).get('key')
        if not key:
            raise HeadscaleError('The control server did not return a key.')
        return key, until
