#!/usr/bin/env python3
"""What the TrueNAS server really runs (P130): its own version and update state, and every app's installed and
latest version, read from its API with a read-only key. The upstream watch uses these instead of versions typed into
its profile by hand, which went stale (30 November 2026: the profile said Tailscale 1.104.7, the NAS ran 1.104.2).

TrueNAS 25.04 and later speak JSON-RPC 2.0 over a websocket (`wss://<host>/api/current`); the old REST API is gone
in 27. This is a minimal client on Python's standard library only: one TLS connection, the websocket handshake, text
frames, `auth.login_with_api_key`, then read-only calls (`system.version_short`, `update.status`, `app.query`). The
server's certificate is pinned by its SHA-256 fingerprint when the profile gives one (a self-signed NAS
certificate), and checked against the system's CAs otherwise. Nothing is written to the NAS. The key is never
printed and never sent anywhere but that server.
"""
import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import urllib.parse

GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
TIMEOUT = 30
MAX_MESSAGE = 32 << 20


class TrueNASError(RuntimeError):
    """Anything that stops the read; the message never contains the key."""


def frame(payload, opcode=1, mask=None):
    """One client frame (FIN set, masked as the protocol requires of clients)."""
    mask = mask if mask is not None else os.urandom(4)
    head = bytes([0x80 | opcode])
    size = len(payload)
    if size < 126:
        head += bytes([0x80 | size])
    elif size < 1 << 16:
        head += bytes([0x80 | 126]) + struct.pack('!H', size)
    else:
        head += bytes([0x80 | 127]) + struct.pack('!Q', size)
    return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


class Socket:
    """Exact reads over a connected socket."""

    def __init__(self, sock):
        self.sock, self.buffer = sock, b''

    def read(self, n):
        while len(self.buffer) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buffer)))
            if not chunk:
                raise TrueNASError('the server closed the connection')
            self.buffer += chunk
        data, self.buffer = self.buffer[:n], self.buffer[n:]
        return data

    def line(self):
        while b'\r\n' not in self.buffer:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise TrueNASError('the server closed the connection during the handshake')
            self.buffer += chunk
            if len(self.buffer) > 65536:
                raise TrueNASError('handshake answer too long')
        line, self.buffer = self.buffer.split(b'\r\n', 1)
        return line.decode('latin-1')

    def send(self, data):
        self.sock.sendall(data)


class Client:
    """JSON-RPC over one websocket. [sock] is anything with sendall and recv (tests pass a fake)."""

    def __init__(self, sock, host, path):
        self.io, self.next_id = Socket(sock), 0
        key = base64.b64encode(os.urandom(16)).decode()
        self.io.send(('GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                      'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (path, host, key)).encode())
        status = self.io.line()
        headers = {}
        while True:
            line = self.io.line()
            if not line:
                break
            name, _, value = line.partition(':')
            headers[name.strip().lower()] = value.strip()
        if ' 101 ' not in status + ' ':
            raise TrueNASError('the websocket handshake was refused: ' + status[:80])
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        if headers.get('sec-websocket-accept') != accept:
            raise TrueNASError('the websocket handshake answer does not match')

    def message(self):
        """The next complete text message; pings are answered, a close ends the read."""
        parts = []
        while True:
            b1, b2 = self.io.read(2)
            opcode, size = b1 & 0x0F, b2 & 0x7F
            if size == 126:
                size = struct.unpack('!H', self.io.read(2))[0]
            elif size == 127:
                size = struct.unpack('!Q', self.io.read(8))[0]
            if size > MAX_MESSAGE:
                raise TrueNASError('message too large')
            mask = self.io.read(4) if b2 & 0x80 else None
            payload = self.io.read(size)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 9:  # ping
                self.io.send(frame(payload, 10))
                continue
            if opcode == 10:  # pong
                continue
            if opcode == 8:
                raise TrueNASError('the server closed the websocket')
            if opcode in (0, 1, 2):
                parts.append(payload)
                if b1 & 0x80:
                    return b''.join(parts).decode('utf-8')
                continue
            raise TrueNASError('unexpected websocket frame %d' % opcode)

    def call(self, method, *params):
        self.next_id += 1
        ident = self.next_id
        self.io.send(frame(json.dumps({'jsonrpc': '2.0', 'id': ident, 'method': method,
                                       'params': list(params)}).encode()))
        while True:
            answer = json.loads(self.message())
            if answer.get('id') != ident:  # a notification or an older answer
                continue
            if 'error' in answer:
                error = answer['error'] or {}
                text = (error.get('data') or {}).get('reason') or error.get('message') or 'error'
                raise TrueNASError('%s refused: %s' % (method, str(text)[:200]))
            return answer.get('result')


def connect(url, cert_sha256=None, timeout=TIMEOUT):
    """A TLS socket to [url]'s host, with the certificate pinned or checked."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != 'wss':
        raise TrueNASError('the TrueNAS address must start with wss://')
    host, port = parts.hostname, parts.port or 443
    if cert_sha256:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # the fingerprint below is the check
    else:
        context = ssl.create_default_context()
    raw = socket.create_connection((host, port), timeout=timeout)
    try:
        sock = context.wrap_socket(raw, server_hostname=host)
    except Exception:
        raw.close()
        raise
    if cert_sha256:
        found = hashlib.sha256(sock.getpeercert(binary_form=True)).hexdigest()
        if found != cert_sha256.replace(':', '').lower():
            sock.close()
            raise TrueNASError('the TrueNAS certificate does not match the pinned fingerprint')
    return sock, parts.netloc, parts.path or '/api/current'


def summarise(version, update, apps):
    """The parts the watch uses, from the three answers."""
    new = (update or {}).get('new_version') or None
    current = ((update or {}).get('status') or {}).get('current_version') or {}
    return {
        'truenas': {'version': str(version).replace('TrueNAS-', ''), 'train': current.get('train'),
                    'profile': current.get('profile'),
                    'update': (new or {}).get('version') if isinstance(new, dict) else new},
        'apps': {a['name']: {'app_version': (a.get('metadata') or {}).get('app_version'),
                             'latest_app_version': a.get('latest_app_version'),
                             'version': a.get('version'), 'latest_version': a.get('latest_version'),
                             'upgrade_available': bool(a.get('upgrade_available')),
                             'image_updates_available': bool(a.get('image_updates_available')),
                             'state': a.get('state')}
                 for a in apps or [] if a.get('name')},
    }


def read(url, api_key, cert_sha256=None, connector=connect):
    """{'truenas': {...}, 'apps': {name: {...}}} from the server at [url]."""
    sock, host, path = connector(url, cert_sha256)
    try:
        client = Client(sock, host, path)
        if client.call('auth.login_with_api_key', api_key) is not True:
            raise TrueNASError('the API key was not accepted')
        version = client.call('system.version_short')
        update = client.call('update.status')
        apps = client.call('app.query', [], {'select': ['name', 'state', 'version', 'latest_version',
                                                        'latest_app_version', 'upgrade_available',
                                                        'image_updates_available', 'metadata']})
        return summarise(version, update, apps)
    finally:
        try:
            sock.close()
        except OSError:
            pass
