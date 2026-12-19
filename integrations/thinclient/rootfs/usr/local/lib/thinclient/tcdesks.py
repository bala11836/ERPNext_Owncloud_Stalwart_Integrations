"""A multi-desk PC's desks join without codes (P295; owner, 18 December 2026: "yes, build it for next update. purpose of
approval is to bind the usb.key. approval per desk is not necessary").

The PC (the host, P281) is approved once, with its code, as before: that binds its stick or its disk. Its desks then
need no code of their own:

  1. A desk that has no node yet, whose node needs a new login (expired, deleted), or that joined before P295 as a thin
     client of its own (no desk name kept), asks its host for its key: thinclient-tailnet leaves JOIN_WANTED, the desk's
     channel (thinclient-desk run) sends {"join": "want"}.
  2. The host asks the desks' keys service (integrations/headscale/thinclient_desks.py) through the sign-in gate on the
     private network: POST /desk-key {"desk": N}. The service knows the host by its private-network address only, so a
     host can only ever get keys for its own desks, and only while it is an approved thin client.
  3. The host answers the desk {"join": {"name": "<host>-d<N>", "key": "..."}}; the desk's channel writes the key to
     KEY_FILE (root only, in memory) and the name to JOIN_FILE; thinclient-tailnet joins with it under that name and
     removes the key. The key is single-use and lasts minutes; it is never logged.
  4. A Universal Client's desk also takes the PC's enrolment from the host ({"enrol": "want"}), so it shows no
     first-start page: the PC's company is the desk's company.
  5. The host tells the service which desks it has (POST /desks) after every join of its own and every hour; a desk it
     no longer has (fewer desks, or the PC is no longer a host) is deleted by the service.

No screen text: a desk waiting for its key shows what a thin client shows before it has joined.

Off by default (owner, 19 December 2026; the signed setting host.desk_keys, false): the desks' keys service needs a
Headscale API key kept on the server, so unless the setting is true steps 1, 2, 3 and 5 do not happen. The host starts
its desks without tc_desk_keys=1 on their kernel line, never contacts the service, and each desk enrols by itself as
any thin client does: its own one-time approval code on its own monitor until an administrator approves it, then its
saved state at every later start. Step 4 stays in both cases: it needs no service. Written with AI assistance (Claude
Code).
"""
import base64
import http.client
import json
import os
import re

import tchost

RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
TAILNET_CONF = tchost.TAILNET_CONF
JOIN_WANTED = os.path.join(RUN, 'desk-join-wanted')      # thinclient-tailnet in a desk: it needs its key
JOIN_FILE = os.path.join(RUN, 'desk-join.json')           # the desk's name, from the host
KEY_FILE = os.path.join(RUN, 'tailnet-authkey')           # the key, as thinclient-tailnet takes a single-use key
ENROL_WANTED = os.path.join(RUN, 'desk-enrol-wanted')    # thinclient-enrol in a desk: it has no company yet
ENROL_FILE = os.path.join(RUN, 'desk-enrol.json')         # the PC's enrolment, from the host
NAME_FILE = 'desk-name'    # kept with the desk's node state: the name it joined under (a desk joined before P295 has none)
ENROL_BASES = (os.environ.get('THINCLIENT_VAULT', '/run/thinclient-vault'),
               os.environ.get('THINCLIENT_DATA', '/run/thinclient-data'), os.path.join(RUN, 'memory'))
ENROL_FOLDER = 'enrolment'          # tcenrol.FOLDER, read here without importing the enrolment's checks
KEY = re.compile(r'^[A-Za-z0-9_-]{16,200}$')
NAME = re.compile(r'^[a-z][a-z0-9-]{0,62}$')
CODE = re.compile(r'^[0-9A-Z]{4}(-[0-9A-Z]{4}){5}$')
SOURCES = ('approved', 'migrated', 'host')


class DeskKeyError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


# ---------- the host: the desks' keys service ----------

def gate(conf_path=None):
    """The sign-in gate's private-network address from the PC's tailnet settings, or ''."""
    try:
        with open(conf_path or TAILNET_CONF, encoding='utf-8') as handle:
            got = json.load(handle).get('signin_address') or ''
    except (OSError, ValueError, AttributeError):
        return ''
    return got if re.fullmatch(r'100\.\d{1,3}\.\d{1,3}\.\d{1,3}', got) else ''


def ask(path, body, address=None, connect=None):
    """One POST to the desks' keys service; its JSON answer, or DeskKeyError with the service's code (or no_gate,
    unreachable)."""
    address = address if address is not None else gate()
    if not address:
        raise DeskKeyError('no_gate')
    conn = (connect or http.client.HTTPConnection)(address, tchost.DESK_KEYS_PORT, timeout=tchost.DESK_KEYS_TIMEOUT)
    try:
        data = json.dumps(body).encode()
        conn.request('POST', path, body=data, headers={'Content-Type': 'application/json'})
        answer = conn.getresponse()
        text = answer.read(8192)
    except (OSError, http.client.HTTPException):
        raise DeskKeyError('unreachable') from None
    finally:
        conn.close()
    try:
        got = json.loads(text.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise DeskKeyError('unreachable') from None
    if not isinstance(got, dict) or not got.get('ok'):
        raise DeskKeyError(str((got or {}).get('code') or f'http_{answer.status}') if isinstance(got, dict)
                           else 'unreachable')
    return got


def desk_key(desk, **kw):
    """(name, key) for this PC's desk N."""
    got = ask('/desk-key', {'desk': int(desk)}, **kw)
    name, key = got.get('name'), got.get('key')
    if not isinstance(name, str) or not NAME.match(name) or not isinstance(key, str) or not KEY.match(key):
        raise DeskKeyError('bad_answer')
    return name, key


def sync(desks, **kw):
    """Tell the service the desks this PC has now (a list of numbers; [] when it is not a host)."""
    return ask('/desks', {'desks': sorted(int(d) for d in desks)}, **kw)


def host_enrolment(bases=ENROL_BASES):
    """The PC's own enrolment as kept by thinclient-enrol (the bundle, its signature, the code, the server, where it
    came from), for its desks; None when the PC has none (an image built for one company) or it is too big."""
    for base in bases:
        folder = os.path.join(base, ENROL_FOLDER)
        try:
            with open(os.path.join(folder, 'enrol.json'), 'rb') as handle:
                bundle = handle.read(96 * 1024 + 1)
            with open(os.path.join(folder, 'enrolment.json'), encoding='utf-8') as handle:
                info = json.load(handle)
        except (OSError, ValueError):
            continue
        try:
            with open(os.path.join(folder, 'enrol.json.sig'), 'rb') as handle:
                signature = handle.read(64 * 1024 + 1)
        except OSError:
            signature = b''
        if not isinstance(info, dict) or len(bundle) > 96 * 1024:
            return None
        out = {'bundle': base64.b64encode(bundle).decode('ascii'),
               'signature': base64.b64encode(signature).decode('ascii'),
               'code': str(info.get('code') or ''), 'server': str(info.get('server') or ''),
               'source': str(info.get('source') or '')}
        if len(tchost.agent_message('enrol', out)) > tchost.AGENT_LINE_MAX:
            return None
        return out
    return None


# ---------- the desk: what the host answered ----------

def _write(path, text, mode=0o600):
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(text)
    os.replace(path + '.new', path)


def _remove(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def wanted():
    """What the desk's own services wait for: 'join', 'enrol' (in that order of asking)."""
    return [kind for kind, flag in (('enrol', ENROL_WANTED), ('join', JOIN_WANTED)) if os.path.exists(flag)]


def answer(line):
    """The host's answer about the key or the enrolment, (kind, value), or None. A key answer is
    {"join": {"name", "key"}}; an enrolment {"enrol": {...}}; {"enrol": "none"} when the PC has none."""
    try:
        msg = json.loads(line)
    except ValueError:
        return None
    if not isinstance(msg, dict) or len(msg) != 1:
        return None
    kind, value = next(iter(msg.items()))
    if kind == 'join' and isinstance(value, dict) and set(value) == {'name', 'key'} \
            and isinstance(value['name'], str) and NAME.match(value['name']) \
            and isinstance(value['key'], str) and KEY.match(value['key']):
        return 'join', value
    if kind == 'enrol' and value == 'none':
        return 'enrol', None
    if kind == 'enrol' and isinstance(value, dict) and set(value) == {'bundle', 'signature', 'code', 'server', 'source'} \
            and all(isinstance(v, str) for v in value.values()) and value['source'] in SOURCES:
        return 'enrol', value
    return None


def take(kind, value):
    """Keep the host's answer where the desk's services wait for it. Returns True when something was kept."""
    if kind == 'join' and os.path.exists(JOIN_WANTED):
        _write(KEY_FILE, value['key'])
        _write(JOIN_FILE, json.dumps({'name': value['name']}) + '\n', 0o644)
        _remove(JOIN_WANTED)
        return True
    if kind == 'enrol' and os.path.exists(ENROL_WANTED):
        _write(ENROL_FILE, json.dumps(value if value is not None else {'none': True}) + '\n')
        _remove(ENROL_WANTED)
        return True
    return False


def keys_from_host(line=None):
    """True in a desk whose PC started it with tc_desk_keys=1 (host.desk_keys is true): its private-network key comes
    from its PC. False, the default: the desk enrols by itself, with its own approval code."""
    return tchost.cmdline_value(line if line is not None else tchost.cmdline(), 'tc_desk_keys') == '1'


def desk_number(line=None):
    value = tchost.cmdline_value(line if line is not None else tchost.cmdline(), 'tc_desk')
    return int(value) if value and value.isdigit() and 1 <= int(value) <= tchost.DESKS_LIMIT else 0
