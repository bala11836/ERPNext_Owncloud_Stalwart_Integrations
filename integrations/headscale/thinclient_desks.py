#!/usr/bin/env python3
"""The desks' keys (P295; owner, 18 December 2026: "yes, build it for next update. purpose of approval is to bind the
usb.key. approval per desk is not necessary").

A PC that runs several desks (P281, host mode) is one approved thin client: its own node, tag:thinclient, approved
once with its code. Each desk is a VM with its own node. Before P295 every desk asked for its own approval code. Now
the PC asks this service for a key for its own desk N, passes it to the desk over the desk's channel, and the desk joins
with it. The approval still binds the PC (its stick or its disk, sealed to the PC); a new PC or a new stick still asks
for its one code, as before.

  POST /desk-key  {"desk": N}         a single-use, short-lived tag:thinclient key for the asking PC's desk N; answers
                                      {"ok": true, "name": "<PC's name>-d<N>", "key": "...", "minutes": M}
  POST /desks     {"desks": [1, 2]}   the desks the asking PC has now; the nodes of its other desks are deleted.
                                      A PC that is no longer a host sends []. Answers {"ok": true, "desks": {...},
                                      "removed": n}
  GET  /healthz

Who asks: the PC is known only by where its request comes from on the private network. Requests reach this service
only through the sign-in gate (signin-gate.compose.yml), which passes connections from the private network on port
8088 here with the PROXY protocol header naming the asker's private-network address; WireGuard makes that address the
node's own (it cannot be borrowed). This service answers only the gate's address (DESKS_ALLOW_FROM), and takes the
asker's address only from that header. The address is looked up in Headscale's node list: the node must carry exactly
tag:thinclient, have a thin client's name (<prefix>[-<6 hex>][-weak]), not be expired, and not be a desk itself. The
request names only a desk number: the PC is never named by the request, so no one can ask for another PC's desk.

The key: one use, DESK_KEY_MINUTES long (10), tag:thinclient (a constant: no request can ask for another tag), under
HEADSCALE_USER. Never logged, never kept: the answer is the only copy. At most DESK_KEYS_PER_HOST_HOUR keys a PC an hour
and DESK_KEYS_PER_DAY_MAX in all a day.

Which node is which desk: Headscale notes on each node the key it last joined with. When the desk has joined, this
service (at the PC's next request, and every DESKS_SWEEP_MINUTES) finds the node by that key, records it as the PC's
desk N, and names it <PC's name>-d<N>. A desk that joined before P295 as a thin client of its own (an approved node
with a name of its own) joins again with its key on the same machine key: Headscale keeps the node (same number and
address) and it is renamed, so nothing is left over. When the desk node changes (a desk disk made anew), the earlier
node of that desk is deleted.

Clean-up: a desk the PC no longer has (POST /desks) is deleted; when the PC's own node is gone (deleted by the admin,
or replaced by a new stick's node), its desks are deleted at the next sweep.

Settings (environment, `/etc/headscale-thinclient-desks.env`; the unit `systemd/headscale-thinclient-desks.service`):

  DESKS_BIND              required: one address to listen on (where the gate reaches this host), never 0.0.0.0
  DESKS_PORT              8088 (1024 to 65535)
  DESKS_ALLOW_FROM        required: the sign-in gate's address(es), comma-separated
  HEADSCALE_URL           required: Headscale's own address, http on a private address or https
  HEADSCALE_USER          thinclient-approvals: the Headscale user the keys are made under
  THINCLIENT_NAME_PREFIX  thinclient: the thin clients' hostname_prefix
  DESKS_MAX               4 (1 to 4): the highest desk number
  DESK_KEY_MINUTES        10 (1 to 60)
  DESK_KEYS_PER_HOST_HOUR 6 (1 to 20)
  DESK_KEYS_PER_DAY_MAX   200 (1 to 1000)
  DESKS_SWEEP_MINUTES     15 (5 to 1440)

The secret comes as a systemd credential, `headscale-api-key` (the same file the approval service reads). State: the
desks it knows, in the state folder (no secret in it). Logs carry node numbers and names and the key's number only.
Standard library only. Written with AI assistance (Claude Code).
"""
import datetime
import ipaddress
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from thinclient_approval import (TAG, Headscale, Refused, SettingsError, _address, _field, _number,  # noqa: E402
                                 headscale_url, log, thin_client_name)

PORT = (1024, 65535, 8088)
DESKS = (1, 4, 4)
KEY_MINUTES = (1, 60, 10)
PER_HOST_HOUR = (1, 20, 6)
PER_DAY = (1, 1000, 200)
SWEEP_MINUTES = (5, 1440, 15)
BODY_MAX = 256
PROXY_LINE_MAX = 108          # the PROXY protocol's version 1 line, at most 107 bytes and its end
PENDING_GRACE = 600           # a key not used by its end and ten minutes more is forgotten
DESK_SUFFIX = re.compile(r'-d[0-9]$')
COPY_SUFFIX = re.compile(r'-[0-9]{1,4}$')


def settings(env, credentials):
    bind = _address(env.get('DESKS_BIND', ''), 'DESKS_BIND')
    if bind.is_unspecified:
        raise SettingsError('DESKS_BIND must be one address, never 0.0.0.0 or ::')
    allow = [_address(a, 'DESKS_ALLOW_FROM') for a in env.get('DESKS_ALLOW_FROM', '').split(',') if a.strip()]
    if not allow:
        raise SettingsError('DESKS_ALLOW_FROM: at least one address (the sign-in gate)')
    user = env.get('HEADSCALE_USER') or 'thinclient-approvals'
    if not re.fullmatch(r'[A-Za-z0-9._@-]{1,64}', user):
        raise SettingsError('HEADSCALE_USER must be a Headscale user name')
    prefix = env.get('THINCLIENT_NAME_PREFIX') or 'thinclient'
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,30}', prefix):
        raise SettingsError('THINCLIENT_NAME_PREFIX must be the thin clients\' hostname_prefix')
    try:
        with open(os.path.join(credentials or '', 'headscale-api-key'), encoding='utf-8') as handle:
            api_key = handle.read().strip()
    except OSError:
        raise SettingsError('the credential headscale-api-key is missing (LoadCredential=)')
    if not re.fullmatch(r'[A-Za-z0-9._-]{20,200}', api_key):
        raise SettingsError('the credential headscale-api-key is not a Headscale API key')
    return {'bind': str(bind), 'port': _number(env, 'DESKS_PORT', PORT), 'allow': allow,
            'headscale': headscale_url(env.get('HEADSCALE_URL')), 'user': user, 'prefix': prefix,
            'desks': _number(env, 'DESKS_MAX', DESKS), 'minutes': _number(env, 'DESK_KEY_MINUTES', KEY_MINUTES),
            'per_host_hour': _number(env, 'DESK_KEYS_PER_HOST_HOUR', PER_HOST_HOUR),
            'per_day': _number(env, 'DESK_KEYS_PER_DAY_MAX', PER_DAY),
            'sweep_minutes': _number(env, 'DESKS_SWEEP_MINUTES', SWEEP_MINUTES), 'api_key': api_key}


# ---------- the PROXY protocol line from the gate ----------

def proxy_source(line):
    """The asker's address from a PROXY protocol v1 line (b'PROXY TCP4 <src> <dst> <sport> <dport>\\r\\n'), or None.
    Only private-network addresses are taken (100.64/10, fd7a:115c:a1e0::/48)."""
    try:
        text = line.decode('ascii')
    except UnicodeDecodeError:
        return None
    parts = text.rstrip('\r\n').split(' ')
    if not text.endswith('\r\n') or len(parts) != 6 or parts[0] != 'PROXY' or parts[1] not in ('TCP4', 'TCP6'):
        return None
    try:
        address = ipaddress.ip_address(parts[2])
    except ValueError:
        return None
    if address in ipaddress.ip_network('100.64.0.0/10') or address in ipaddress.ip_network('fd7a:115c:a1e0::/48'):
        return str(address)
    return None


# ---------- Headscale's nodes ----------

def node_id(node):
    return str(_field(node, 'id') or '')


def node_ips(node):
    return [str(a) for a in (_field(node, 'ipAddresses', 'ip_addresses') or []) if isinstance(a, str)]


def given_name(node):
    return str(_field(node, 'givenName', 'given_name', 'name') or '')


def key_id(node):
    found = _field(node, 'preAuthKey', 'pre_auth_key')
    return str(_field(found, 'id') or '') if isinstance(found, dict) else ''


def node_tags(node):
    return sorted(t for t in (node.get('tags') or []) if isinstance(t, str))


def expired(node, now):
    """True when the node's expiry has passed (Headscale's JSON gives it as text or as seconds)."""
    value = node.get('expiry')
    when = None
    if isinstance(value, dict) and str(value.get('seconds', '')).lstrip('-').isdigit():
        seconds = int(value['seconds'])
        when = datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc) if seconds > 0 else None
    elif isinstance(value, str) and value and not value.startswith('0001-'):
        try:
            when = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            when = None
    return bool(when and when.year > 1970 and when <= now)


def nodes(client):
    got = client.call('GET', 'node').get('nodes')
    return [n for n in got if isinstance(n, dict) and node_id(n)] if isinstance(got, list) else []


def desk_name(host_name, desk):
    return f'{host_name}-d{desk}'


# ---------- what the service keeps ----------

class State:
    """{"hosts": {"<PC's node>": {"name": ..., "desks": {"<N>": {"node": "<id>" or null, "pending": {"key": "<key's
    number>", "at": <time>} or null}}, "issued": [times]}}, "issued": [times]} in the state folder."""

    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding='utf-8') as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            data = {}
        self.data = data if isinstance(data, dict) else {}
        self.data.setdefault('hosts', {})
        self.data.setdefault('issued', [])

    def host(self, host_id):
        return self.data['hosts'].setdefault(host_id, {'name': '', 'desks': {}, 'issued': []})

    def desk_nodes(self):
        """{desk node id: (PC's node id, desk number)}."""
        out = {}
        for host_id, rec in self.data['hosts'].items():
            for desk, d in rec.get('desks', {}).items():
                if d.get('node'):
                    out[d['node']] = (host_id, desk)
        return out

    def save(self):
        tmp = self.path + '.new'
        with open(tmp, 'w', encoding='utf-8') as handle:
            json.dump(self.data, handle, indent=1, sort_keys=True)
        os.replace(tmp, self.path)


def _delete(client, nid, why):
    try:
        client.call('DELETE', f'node/{nid}')
        log(f'deleted desk node {nid} ({why})')
        return True
    except Refused as error:
        log(f'desk node {nid} not deleted ({error.code}): {why}')
        return False


def settle(config, client, state, host_id, found, now):
    """Bring what is known of the PC's desks up to date with Headscale's node list (found): a desk that joined with
    its key is recorded and named <PC>-d<N>; an earlier node of that desk is deleted; nodes gone are forgotten."""
    by_id = {node_id(n): n for n in found}
    rec = state.host(host_id)
    host = by_id.get(host_id)
    if host is not None:
        rec['name'] = given_name(host)
    for desk, d in sorted(rec['desks'].items()):
        if d.get('node') and d['node'] not in by_id:
            log(f'desk {desk} of node {host_id}: its node {d["node"]} is gone')
            d['node'] = None
        pending = d.get('pending')
        if pending:
            joined = [n for n in found if key_id(n) == pending.get('key')]
            if joined:
                node = joined[0]
                nid = node_id(node)
                if node_tags(node) != [TAG]:
                    _delete(client, nid, 'a desk key gave a node another tag')
                elif nid in state.data['hosts'] or state.desk_nodes().get(nid, (host_id, desk)) != (host_id, desk):
                    log(f'desk {desk} of node {host_id}: node {nid} is another PC or desk; not taken')
                else:
                    if d.get('node') and d['node'] != nid:
                        _delete(client, d['node'], f'desk {desk} of node {host_id} joined again as node {nid}')
                    d['node'] = nid
                    want = desk_name(rec['name'], desk) if rec['name'] else ''
                    if want and given_name(node) != want:
                        stale_holder(client, state, found, nid, want, host_id, desk)
                        try:
                            client.call('POST', f'node/{nid}/rename/{want}')
                            log(f'desk {desk} of node {host_id}: node {nid} named {want}')
                        except Refused as error:
                            log(f'desk {desk} of node {host_id}: node {nid} not renamed ({error.code})')
                    log(f'desk {desk} of node {host_id} is node {nid}')
                d['pending'] = None
            elif now - float(pending.get('at', 0)) > config['minutes'] * 60 + PENDING_GRACE:
                d['pending'] = None
        if not d.get('node') and not d.get('pending'):
            del rec['desks'][desk]


def stale_holder(client, state, found, nid, want, host_id, desk):
    """An earlier node still holds the desk's name (<PC>-d<N>) though this service no longer counts it as that desk: its
    record was lost, or it was the desk before its disk was made anew (19 December 2026: after the PC ran one desk and
    came back, the old desk nodes kept the names offline). Headscale then gives the new node a numbered name and the
    rename fails. Such a node is deleted, but only when it is offline, a thin client and not counted as another PC's
    desk or a PC: the name is this PC's desk's own."""
    for other in found:
        oid = node_id(other)
        if oid == nid or given_name(other) != want or other.get('online') is True or node_tags(other) != [TAG]:
            continue
        if oid in state.data['hosts'] or state.desk_nodes().get(oid, (host_id, desk)) != (host_id, desk):
            continue
        _delete(client, oid, f'it still held the name {want} of desk {desk} of node {host_id}, offline')


def the_host(config, state, found, address, now):
    """The asking PC's node, from its private-network address; Refused when it may not have desks."""
    host = next((n for n in found if address in node_ips(n)), None)
    if host is None:
        raise Refused(403, 'unknown_node', 'no node has this address')
    hid, name = node_id(host), given_name(host)
    if node_tags(host) != [TAG]:
        raise Refused(403, 'not_a_thin_client', 'the node is not a thin client')
    if expired(host, now):
        raise Refused(403, 'expired', 'the node has expired')
    hostname = str(_field(host, 'name') or '')
    # Headscale gives a second node with a name already taken a number (<name>-1): a re-approved stick before its old
    # node is deleted, or two PCs with the same name. Either name may carry the thin clients' form.
    looks = thin_client_name(hostname, config['prefix']) or thin_client_name(COPY_SUFFIX.sub('', name), config['prefix'])
    if not looks or DESK_SUFFIX.search(name) or DESK_SUFFIX.search(hostname) or hid in state.desk_nodes():
        raise Refused(403, 'not_a_host', 'the node is a desk or has no thin client\'s name')
    return hid, name


def user_id(client, name):
    got = client.call('GET', 'user', query={'name': name}).get('users')
    for user in got if isinstance(got, list) else []:
        if isinstance(user, dict) and user.get('name') == name and str(user.get('id', '')).isdigit():
            return str(user['id'])
    raise Refused(502, 'no_user', 'the Headscale user for the keys is missing')


def issue(config, client, state, address, desk, now=None):
    """A key for the asking PC's desk N. The key goes only into the answer."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    t = now.timestamp()
    if not isinstance(desk, int) or isinstance(desk, bool) or not 1 <= desk <= config['desks']:
        raise Refused(400, 'bad_request', 'desk is a number from 1 to DESKS_MAX')
    found = nodes(client)
    hid, name = the_host(config, state, found, address, now)
    settle(config, client, state, hid, found, t)
    rec = state.host(hid)
    rec['issued'] = [x for x in rec.get('issued', []) if t - x < 3600]
    state.data['issued'] = [x for x in state.data['issued'] if t - x < 86400]
    if len(rec['issued']) >= config['per_host_hour']:
        state.save()
        raise Refused(429, 'host_limit', 'this PC has had its keys for this hour')
    if len(state.data['issued']) >= config['per_day']:
        state.save()
        raise Refused(429, 'daily_limit', 'the service\'s own daily limit is reached')
    want = desk_name(name, desk)
    if len(want) > 63:
        raise Refused(409, 'not_a_host', 'the name is too long for a desk')
    until = now + datetime.timedelta(minutes=config['minutes'])
    made = client.call('POST', 'preauthkey', {
        'user': user_id(client, config['user']), 'reusable': False, 'ephemeral': False,
        'expiration': until.strftime('%Y-%m-%dT%H:%M:%SZ'), 'aclTags': [TAG]})
    made = _field(made, 'preAuthKey', 'pre_auth_key') or {}
    key, kid = str(made.get('key') or ''), str(made.get('id') or '')
    if not key or not kid:
        raise Refused(502, 'headscale_unreachable', 'Headscale made no key')
    rec['desks'].setdefault(str(desk), {'node': None})['pending'] = {'key': kid, 'at': t}
    rec['issued'].append(t)
    state.data['issued'].append(t)
    state.save()
    log(f'desk key {kid}: node {hid} ({name}) desk {desk} as {want}, {config["minutes"]} min')
    return {'ok': True, 'name': want, 'key': key, 'minutes': config['minutes']}


def sync(config, client, state, address, desks, now=None):
    """The asking PC has these desks now: the nodes of its other desks are deleted."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if not isinstance(desks, list) or len(desks) > config['desks'] or any(
            not isinstance(d, int) or isinstance(d, bool) or not 1 <= d <= config['desks'] for d in desks):
        raise Refused(400, 'bad_request', 'desks is a list of desk numbers')
    found = nodes(client)
    hid, name = the_host(config, state, found, address, now)
    settle(config, client, state, hid, found, now.timestamp())
    rec = state.host(hid)
    keep = {str(d) for d in desks}
    removed = 0
    for desk in sorted(set(rec['desks']) - keep):
        nid = rec['desks'][desk].get('node')
        if nid and not _delete(client, nid, f'desk {desk} of node {hid} ({name}) is no longer there'):
            continue          # tried again at the next request or sweep
        removed += 1 if nid else 0
        del rec['desks'][desk]
    if not rec['desks']:
        state.data['hosts'].pop(hid, None)
    state.save()
    return {'ok': True, 'removed': removed,
            'desks': {d: desk_name(name, d) for d, v in sorted(rec['desks'].items()) if v.get('node')}}


def sweep(config, client, state, now=None):
    """Every DESKS_SWEEP_MINUTES: desks of a PC whose node is gone are deleted; joined desks are recorded."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    found = nodes(client)
    ids = {node_id(n) for n in found}
    for hid in list(state.data['hosts']):
        if hid not in ids:
            for desk, d in state.data['hosts'][hid].get('desks', {}).items():
                if d.get('node'):
                    _delete(client, d['node'], f'desk {desk} of node {hid}, which is gone')
            del state.data['hosts'][hid]
            continue
        settle(config, client, state, hid, found, now.timestamp())
        if not state.data['hosts'][hid]['desks']:
            del state.data['hosts'][hid]
    state.save()


# ---------- the server ----------

def handler(config, client, state):
    class Desks(BaseHTTPRequestHandler):
        timeout = 10
        server_version = 'thinclient-desks'
        sys_version = ''

        def log_message(self, *args):
            pass

        def setup(self):
            super().setup()
            self.asker = None
            if self.client_address[0] not in {str(a) for a in config['allow']}:
                return
            try:
                self.asker = proxy_source(self.rfile.readline(PROXY_LINE_MAX))
            except OSError:
                self.asker = None

        def handle(self):
            if not self.asker:
                # No PROXY line from the gate (or not the gate): refused before anything is read as a request.
                gate = self.client_address[0] in {str(a) for a in config['allow']}
                code = 'no_private_address' if gate else 'not_allowed_from'
                log(f'refused {code} from {self.client_address[0]}')
                self.request_version, self.command, self.requestline = 'HTTP/1.1', '', ''
                self.close_connection = True
                return self.answer(403, {'ok': False, 'code': code})
            return super().handle()

        def answer(self, status, body):
            data = json.dumps(body).encode()
            try:
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                log('the asker left before the answer')   # a key in such an answer is spent unused in minutes

        def do_GET(self):
            if self.path == '/healthz':
                return self.answer(200, {'ok': True})
            self.answer(404, {'ok': False, 'code': 'not_found'})

        def do_POST(self):
            if self.path not in ('/desk-key', '/desks'):
                return self.answer(404, {'ok': False, 'code': 'not_found'})
            if self.client_address[0] not in {str(a) for a in config['allow']}:
                log(f'refused not_allowed_from {self.client_address[0]}')
                return self.answer(403, {'ok': False, 'code': 'not_allowed_from'})
            if not self.asker:
                log('refused no_private_address (no PROXY line from the gate)')
                return self.answer(403, {'ok': False, 'code': 'no_private_address'})
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                length = -1
            if not 0 < length <= BODY_MAX:
                return self.answer(400, {'ok': False, 'code': 'bad_request'})
            try:
                try:
                    data = json.loads(self.rfile.read(length).decode('utf-8'))
                except (UnicodeDecodeError, ValueError):
                    raise Refused(400, 'bad_request', 'not JSON')
                field = 'desk' if self.path == '/desk-key' else 'desks'
                if not isinstance(data, dict) or set(data) != {field}:
                    raise Refused(400, 'bad_request', f'exactly {field}')
                if field == 'desk':
                    return self.answer(200, issue(config, client, state, self.asker, data['desk']))
                return self.answer(200, sync(config, client, state, self.asker, data['desks']))
            except Refused as error:
                log(f'refused {error.code} for {self.asker} ({self.path})')
                return self.answer(error.status, {'ok': False, 'code': error.code})

        def do_PUT(self):
            self.answer(405, {'ok': False, 'code': 'not_found'})

        do_DELETE = do_PATCH = do_PUT
    return Desks


def main():
    try:
        config = settings(os.environ, os.environ.get('CREDENTIALS_DIRECTORY'))
    except SettingsError as error:
        print(f'thinclient-desks: {error}', file=sys.stderr)
        return 2
    folder = (os.environ.get('STATE_DIRECTORY') or '/var/lib/headscale-thinclient-desks').split(':')[0]
    client = Headscale(config['headscale'], config['api_key'])
    state = State(os.path.join(folder, 'desks.json'))
    server = HTTPServer((config['bind'], config['port']), handler(config, client, state))   # one request at a time
    server.timeout = 30
    log(f'listening on {config["bind"]}:{config["port"]} for {len(config["allow"])} gate address(es); desks 1 to '
        f'{config["desks"]}, keys of {config["minutes"]} min')
    last = 0.0
    while True:
        server.handle_request()
        if time.monotonic() - last >= config['sweep_minutes'] * 60:
            last = time.monotonic()
            try:
                sweep(config, client, state)
            except Refused as error:
                log(f'sweep: {error.code}')


if __name__ == '__main__':
    sys.exit(main())
