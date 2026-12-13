"""The ERP's calls to the private network's control server (Headscale v0.29, REST API /api/v1), with no Frappe.

Every call sends the API key as a bearer token; the key is never put in an error, a log line or an answer. Errors
carry the HTTP status and the control server's short message only.
"""
import datetime
import json
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 15


class HeadscaleError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Headscale:
    def __init__(self, config, opener=None):
        self.base = config['base_url'].rstrip('/')
        self._key = config['api_key']
        self.user = config['service_user']
        self._open = opener or urllib.request.urlopen

    def _call(self, method, path, body=None, query=None):
        url = self.base + '/api/v1/' + path + ('?' + urllib.parse.urlencode(query) if query else '')
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method, headers={
            'Authorization': 'Bearer ' + self._key, 'Accept': 'application/json',
            **({'Content-Type': 'application/json'} if data is not None else {})})
        try:
            with self._open(request, timeout=TIMEOUT) as answer:
                text = answer.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            message = ''
            try:
                message = str(json.loads(error.read().decode('utf-8', 'replace')).get('message') or '')[:200]
            except (ValueError, AttributeError):
                pass
            raise HeadscaleError(f'The control server answered {error.code}' + (f': {message}' if message else ''),
                                 error.code) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise HeadscaleError('The control server could not be reached.') from None
        try:
            return json.loads(text) if text.strip() else {}
        except ValueError:
            raise HeadscaleError('The control server sent an answer that is not JSON.') from None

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

    def _preauth(self, tag, until, ephemeral=False):
        """A single-use key for one device with one tag, valid until `until`: the control server's whole answer
        (`key`, `id`, ...). Never kept here."""
        answer = self._call('POST', 'preauthkey', {
            'user': self.user_id(), 'reusable': False, 'ephemeral': ephemeral,
            'expiration': until.strftime('%Y-%m-%dT%H:%M:%SZ'), 'aclTags': [tag]})
        made = answer.get('preAuthKey') or {}
        if not made.get('key'):
            raise HeadscaleError('The control server did not return a key.')
        return made

    def one_time_key(self, tag, hours):
        """A single-use key for one device with one tag; returned once, never kept here."""
        until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)
        return self._preauth(tag, until)['key'], until

    def join_key(self, tag, seconds, ephemeral):
        """A phone's single-use join key (P2xx): `key` (returned once, never kept here) and its `id` (kept, so the
        device it makes can be traced to the person it was made for)."""
        until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
        made = self._preauth(tag, until, ephemeral)
        return {'key': made['key'], 'id': str(made.get('id') or '')}

    def expire_key(self, key):
        """Expire a single-use key now (one the ERP will not hand out)."""
        self._call('POST', 'preauthkey/expire', {'user': self.user_id(), 'key': key})
