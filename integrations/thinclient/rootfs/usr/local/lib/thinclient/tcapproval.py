"""The approval page's QR code (P234; owner, 13 December 2026: "let it show qr code. but give the regular code to the
admin. can be done either way").

A thin client that waits for an approval shows the code an administrator types, as before, and beside it a QR code that
a person with the role "Approves Thin Clients" scans with the phone app and signs with the phone key. The QR code holds
one line of text, `UFTC1:<code>:<machine key>:<time>:<name>`:

  code         the control server's auth id without its `hskey-authreq-` prefix (what the administrator types)
  machine key  the first 32 hexadecimal digits of this PC's private-network machine key (public half). Headscale keeps
               it with the waiting request and returns it on the node it registers, so the approval service checks that
               the node it approved is the one whose screen was scanned. The node key would do the same, but the client
               learns it only once it is approved (Tailscale 1.104.4 shows zeros until then); the machine key it has
               from its first start.
  time         when this QR code was drawn (Unix seconds, to the minute). The page draws it again every minute, so a
               photo of the screen is refused after the ERP's `thinclient_code_minutes` (10, 2 to 30). The time is
               the thin client's own and not signed: it stops a stale photo, not someone who knows the code; the code
               itself stays the secret, as when it is typed.
  name         the node's name (`<prefix>-<6 hex>`, `-weak` added on a weak PC), shown in the app before signing

The QR encoder is our own (byte mode, error correction M, versions 1 to 9), so the image needs no new package; its
output is checked against an independent decoder in tests/test_thinclient_approval_qr.py. No Frappe, no network.
"""
import base64
import json
import re

PREFIX = 'UFTC1'
CODE = re.compile(r'[A-Za-z0-9_-]{8,64}')
NAME = re.compile(r'[a-z][a-z0-9-]{0,62}')
FINGERPRINT_DIGITS = 32

# ---------- the machine key's public half (X25519, RFC 7748) ----------

_P = 2 ** 255 - 19


def x25519_base(private):
    """The X25519 public key of a 32-byte private key (RFC 7748, the Montgomery ladder on the base point 9)."""
    k = bytearray(private)
    if len(k) != 32:
        raise ValueError('an X25519 key has 32 bytes')
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    scalar = int.from_bytes(bytes(k), 'little')
    x1, x2, z2, x3, z3, swap = 9, 1, 0, 9, 1, 0
    for t in reversed(range(255)):
        bit = (scalar >> t) & 1
        swap ^= bit
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b = (x2 + z2) % _P, (x2 - z2) % _P
        aa, bb = a * a % _P, b * b % _P
        e = (aa - bb) % _P
        c, d = (x3 + z3) % _P, (x3 - z3) % _P
        da, cb = d * a % _P, c * b % _P
        x3, z3 = (da + cb) ** 2 % _P, x1 * (da - cb) ** 2 % _P
        x2, z2 = aa * bb % _P, e * (aa + 121665 * e) % _P
    if swap:
        x2, z2 = x3, z3
    return (x2 * pow(z2, _P - 2, _P) % _P).to_bytes(32, 'little')


def machine_key_fingerprint(state_path):
    """The first 32 hexadecimal digits of the machine key's public half (Headscale lists it as `mkey:<hex>`), read
    from tailscaled's state file (`_machinekey`: base64 of `privkey:<64 hex>`); '' when it cannot be read. The private
    half is read into memory here only to derive the public one, and is never written, logged or returned."""
    try:
        with open(state_path, encoding='utf-8') as handle:
            state = json.load(handle)
        text = base64.b64decode(state['_machinekey'], validate=True).decode('ascii')
        kind, digits = text.split(':', 1)
        if kind != 'privkey' or not re.fullmatch(r'[0-9a-f]{64}', digits):
            return ''
        return x25519_base(bytes.fromhex(digits)).hex()[:FINGERPRINT_DIGITS]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ''


def qr_text(code, fingerprint, when, name):
    """The QR code's text; '' when a part is missing or not what the thin client makes (then only the typed code is
    shown)."""
    code = re.sub(r'\s+', '', code or '')
    if code.startswith('hskey-authreq-'):
        code = code[len('hskey-authreq-'):]
    if not (CODE.fullmatch(code) and re.fullmatch(r'[0-9a-f]{%d}' % FINGERPRINT_DIGITS, fingerprint or '')
            and NAME.fullmatch(name or '') and isinstance(when, int) and when > 0):
        return ''
    return f'{PREFIX}:{code}:{fingerprint}:{when}:{name}'


# ---------- QR code: byte mode, error correction M, versions 1 to 9 (ISO/IEC 18004) ----------

# version: (error-correction codewords per block, [(blocks, data codewords per block), ...]), level M
_BLOCKS = {1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
           6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)])}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
          9: [6, 26, 46]}
_EC_M = 0   # the format bits of level M

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i], _LOG[_x] = _x, _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a, b):
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _generator(degree):
    poly = [1]
    for i in range(degree):
        poly = [(poly[j] if j < len(poly) else 0) ^ (_mul(poly[j - 1], _EXP[i]) if j else 0)
                for j in range(len(poly) + 1)]
    return poly


def _ec(data, degree):
    gen = _generator(degree)
    rest = list(data) + [0] * degree
    for i in range(len(data)):
        coef = rest[i]
        if coef:
            for j in range(1, len(gen)):
                rest[i + j] ^= _mul(gen[j], coef)
    return rest[len(data):]


def _capacity(version):
    return sum(count * size for count, size in _BLOCKS[version][1])


def _codewords(payload, version):
    bits = [0, 1, 0, 0] + [int(b) for b in format(len(payload), '08b')]
    for byte in payload:
        bits += [int(b) for b in format(byte, '08b')]
    room = _capacity(version) * 8
    bits += [0] * min(4, room - len(bits))
    bits += [0] * (-len(bits) % 8)
    data = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(data) < _capacity(version):
        data.append(pad)
        pad ^= 0xEC ^ 0x11
    degree, groups = _BLOCKS[version]
    blocks, at = [], 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(data[at:at + size])
            at += size
    out = []
    for i in range(max(len(b) for b in blocks)):
        out += [b[i] for b in blocks if i < len(b)]
    ecs = [_ec(b, degree) for b in blocks]
    for i in range(degree):
        out += [e[i] for e in ecs]
    return out


class _Grid:
    def __init__(self, version):
        self.version, self.size = version, 17 + 4 * version
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]

    def put(self, row, col, dark):
        self.dark[row][col], self.fixed[row][col] = bool(dark), True

    def functions(self):
        n = self.size
        for i in range(n):
            self.put(6, i, i % 2 == 0)
            self.put(i, 6, i % 2 == 0)
        for row, col in ((3, 3), (3, n - 4), (n - 4, 3)):
            for dr in range(-4, 5):
                for dc in range(-4, 5):
                    r, c = row + dr, col + dc
                    if 0 <= r < n and 0 <= c < n:
                        ring = max(abs(dr), abs(dc))
                        self.put(r, c, ring not in (2, 4))
        spots = _ALIGN[self.version]
        last = len(spots) - 1
        for i, row in enumerate(spots):
            for j, col in enumerate(spots):
                if (i, j) in ((0, 0), (0, last), (last, 0)):
                    continue
                for dr in range(-2, 3):
                    for dc in range(-2, 3):
                        self.put(row + dr, col + dc, max(abs(dr), abs(dc)) != 1)
        self.format_bits(0)
        if self.version >= 7:
            rem = self.version
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.version << 12 | rem
            for i in range(18):
                bit = (bits >> i) & 1
                a, b = n - 11 + i % 3, i // 3
                self.put(b, a, bit)
                self.put(a, b, bit)

    def format_bits(self, mask):
        n = self.size
        data = _EC_M << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412

        def bit(i):
            return (bits >> i) & 1
        for i in range(6):
            self.put(i, 8, bit(i))
        self.put(7, 8, bit(6))
        self.put(8, 8, bit(7))
        self.put(8, 7, bit(8))
        for i in range(9, 15):
            self.put(8, 14 - i, bit(i))
        for i in range(8):
            self.put(8, n - 1 - i, bit(i))
        for i in range(8, 15):
            self.put(n - 15 + i, 8, bit(i))
        self.put(n - 8, 8, 1)

    def place(self, codewords):
        n = self.size
        bits = [(byte >> (7 - k)) & 1 for byte in codewords for k in range(8)]
        i, col, upward = 0, n - 1, True
        while col > 0:
            if col == 6:
                col -= 1
            for step in range(n):
                row = n - 1 - step if upward else step
                for c in (col, col - 1):
                    if not self.fixed[row][c]:
                        self.dark[row][c] = bool(bits[i]) if i < len(bits) else False
                        i += 1
            upward = not upward
            col -= 2


_MASKS = (lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0,
          lambda r, c: (r + c) % 3 == 0, lambda r, c: (r // 2 + c // 3) % 2 == 0,
          lambda r, c: (r * c) % 2 + (r * c) % 3 == 0, lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
          lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0)


def _penalty(dark):
    n = len(dark)
    score = 0
    lines = [row for row in dark] + [[dark[r][c] for r in range(n)] for c in range(n)]
    finder = ([True, False, True, True, True, False, True, False, False, False, False],
              [False, False, False, False, True, False, True, True, True, False, True])
    for line in lines:
        run = 1
        for i in range(1, n + 1):
            if i < n and line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + run - 5
                run = 1
        for i in range(n - 10):
            if line[i:i + 11] in finder:
                score += 40
    for r in range(n - 1):
        for c in range(n - 1):
            if dark[r][c] == dark[r][c + 1] == dark[r + 1][c] == dark[r + 1][c + 1]:
                score += 3
    total = n * n
    count = sum(sum(row) for row in dark)
    score += (abs(count * 20 - total * 10) + total - 1) // total * 10 - 10 if abs(count * 20 - total * 10) else 0
    return score


def qr_matrix(text):
    """The QR code of `text` (UTF-8, byte mode, level M) as rows of booleans (True = dark), without the quiet zone."""
    payload = text.encode('utf-8')
    version = next((v for v in _BLOCKS if 12 + 8 * len(payload) <= _capacity(v) * 8), None)
    if version is None:
        raise ValueError('too long for a QR code of version 9 at level M')
    grid = _Grid(version)
    grid.functions()
    grid.place(_codewords(payload, version))
    best = None
    for number, mask in enumerate(_MASKS):
        trial = _Grid(version)
        trial.fixed = grid.fixed
        trial.dark = [[(grid.dark[r][c] != mask(r, c)) if not grid.fixed[r][c] else grid.dark[r][c]
                       for c in range(grid.size)] for r in range(grid.size)]
        trial.fixed = [row[:] for row in grid.fixed]
        trial.format_bits(number)
        score = _penalty(trial.dark)
        if best is None or score < best[0]:
            best = (score, trial.dark)
    return best[1]


def qr_svg(text, quiet=4):
    """The QR code as a small SVG (black on white, the quiet zone included), scaled by the page; '' for no text."""
    if not text:
        return ''
    dark = qr_matrix(text)
    n = len(dark) + 2 * quiet
    path = []
    for r, row in enumerate(dark):
        c = 0
        while c < len(row):
            if row[c]:
                start = c
                while c < len(row) and row[c]:
                    c += 1
                path.append(f'M{start + quiet} {r + quiet}h{c - start}v1h-{c - start}z')
            else:
                c += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" width="100%" height="100%" '
            f'shape-rendering="crispEdges"><rect width="{n}" height="{n}" fill="#fff"/>'
            f'<path fill="#000" d="{"".join(path)}"/></svg>')
