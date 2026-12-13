"""P234 (owner, 13 December 2026): the approval page shows a QR code beside the typed code, for the phone app.

The QR code holds the code, the PC's machine key (public half, from tailscaled's state), the minute it was drawn and
the node's name; the typed code stays as it was. The encoder is our own: the two fixed matrices below were decoded
with OpenCV's QRCodeDetector (4.x) when they were made, and the decode test runs again wherever OpenCV is installed.
"""
import base64
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-tailnet'
sys.dont_write_bytecode = True   # nothing compiled may land in the folder copied into the image
sys.path.insert(0, str(LIB))
import tcapproval as t  # noqa: E402

TEXT = 'UFTC1:LAzpnEyHxUd6DONgq7bDVkLW:185f9df460a383c487f43f14e18c1750:1797134880:tc-a1b2c3'
FIXED = {TEXT: (37, 'dc6e506e2c4e77b9a90a5dc347ccbae9b282e4d0047b3bc3906619f0322fe340'),
         TEXT.replace('tc-a1b2c3', 'thinclient-0a1b2c-weak'):
             (41, '6ae9988b290142eba63aa03b7c253fc805e58e14e81bcfa747c94512683db303')}


def digest(matrix):
    return hashlib.sha256(''.join('1' if d else '0' for row in matrix for d in row).encode()).hexdigest()


def state(private_hex):
    return json.dumps({'_machinekey': base64.b64encode(f'privkey:{private_hex}'.encode()).decode()})


class MachineKey(unittest.TestCase):
    def test_x25519_matches_rfc_7748(self):
        alice = bytes.fromhex('77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a')
        self.assertEqual(t.x25519_base(alice).hex(),
                         '8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a')
        bob = bytes.fromhex('5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb')
        self.assertEqual(t.x25519_base(bob).hex(),
                         'de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f')

    def test_the_fingerprint_is_the_public_half_only(self):
        folder = Path(tempfile.mkdtemp())
        path = folder / 'tailscaled.state'
        private = '77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a'
        path.write_text(state(private), encoding='utf-8')
        fp = t.machine_key_fingerprint(str(path))
        self.assertEqual(fp, '8520f0098930a754748b7ddcb43ef75a')
        self.assertNotIn(private[:16], fp)
        for bad in ('{}', 'not json', json.dumps({'_machinekey': 'bm9wZQ=='}),
                    json.dumps({'_machinekey': base64.b64encode(b'privkey:zz').decode()}), '[]'):
            path.write_text(bad, encoding='utf-8')
            self.assertEqual(t.machine_key_fingerprint(str(path)), '', bad)
        self.assertEqual(t.machine_key_fingerprint(str(folder / 'missing')), '')


class Text(unittest.TestCase):
    def test_the_line_the_app_reads(self):
        fp = '185f9df460a383c487f43f14e18c1750'
        self.assertEqual(t.qr_text('LAzp nEyH xUd6 DONg q7bD VkLW', fp, 1797134880, 'tc-a1b2c3'), TEXT)
        self.assertEqual(t.qr_text('hskey-authreq-LAzpnEyHxUd6DONgq7bDVkLW', fp, 1797134880, 'tc-a1b2c3'), TEXT)

    def test_nothing_is_drawn_without_every_part(self):
        fp = '185f9df460a383c487f43f14e18c1750'
        for args in (('', fp, 1, 'tc'), ('LAzpnEyHxUd6', '', 1, 'tc'), ('LAzpnEyHxUd6', fp[:-1], 1, 'tc'),
                     ('LAzpnEyHxUd6', fp, 0, 'tc'), ('LAzpnEyHxUd6', fp, 1, ''), ('LAzpnEyHxUd6', fp, 1, 'TC'),
                     ('LAzp:nEyHxUd6', fp, 1, 'tc'), ('LAzpnEyHxUd6', fp, '1', 'tc')):
            self.assertEqual(t.qr_text(*args), '', args)
        self.assertEqual(t.qr_svg(''), '')


class Encoder(unittest.TestCase):
    def test_fixed_matrices(self):
        for text, (size, want) in FIXED.items():
            matrix = t.qr_matrix(text)
            self.assertEqual(len(matrix), size, text)
            self.assertEqual(digest(matrix), want, text)

    def test_structure(self):
        for n in (1, 14, 30, 60, 90, 120, 150, 180):
            matrix = t.qr_matrix('x' * n)
            size = len(matrix)
            version = (size - 17) // 4
            self.assertTrue(1 <= version <= 9)
            for row, col in ((0, 0), (0, size - 7), (size - 7, 0)):   # the three finder patterns
                self.assertTrue(all(matrix[row][col + i] for i in range(7)))
                self.assertTrue(all(matrix[row + 2 + i][col + 2 + j] for i in range(3) for j in range(3)))
            self.assertTrue(matrix[size - 8][8], 'the dark module')
            # the format bits read back from around the top-left finder form a valid BCH (15, 5) word for level M
            bits = [matrix[i][8] for i in range(6)] + [matrix[7][8], matrix[8][8], matrix[8][7]] + \
                   [matrix[8][14 - i] for i in range(9, 15)]
            word = sum(int(b) << i for i, b in enumerate(bits)) ^ 0x5412
            data, rem = word >> 10, word >> 10
            for _ in range(10):
                rem = (rem << 1) ^ ((rem >> 9) * 0x537)
            self.assertEqual(word & 0x3FF, rem & 0x3FF)
            self.assertEqual(data >> 3, 0, 'error correction level M')
        with self.assertRaises(ValueError):
            t.qr_matrix('x' * 181)

    def test_the_page_draws_it_crisp_and_scalable(self):
        svg = t.qr_svg(TEXT)
        self.assertTrue(svg.startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45"'))
        self.assertIn('shape-rendering="crispEdges"', svg)
        self.assertNotIn('<script', svg)

    @unittest.skipUnless(importlib.util.find_spec('cv2') and importlib.util.find_spec('numpy'), 'OpenCV not installed')
    def test_an_independent_decoder_reads_it(self):
        import cv2
        import numpy
        for n in (5, 40, 84, 89, 106, 150, 180):
            text = (TEXT * 3)[:n]
            matrix = t.qr_matrix(text)
            size = len(matrix) + 8
            image = numpy.full((size, size), 255, numpy.uint8)
            for r, row in enumerate(matrix):
                for c, dark in enumerate(row):
                    if dark:
                        image[r + 4, c + 4] = 0
            image = cv2.resize(image, (size * 6, size * 6), interpolation=cv2.INTER_NEAREST)
            self.assertEqual(cv2.QRCodeDetector().detectAndDecode(image)[0], text, n)


def load(conf, data, run):
    os.environ.update(THINCLIENT_TAILNET_CONF=str(conf), THINCLIENT_DATA=str(data), THINCLIENT_RUN=str(run),
                      THINCLIENT_LIB=str(LIB))
    loader = importlib.machinery.SourceFileLoader('thinclient_tailnet_qr', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_tailnet_qr', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Page(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.conf = self.root / 'tailnet.json'
        self.data, self.run = self.root / 'data', self.root / 'run'
        self.data.mkdir()
        self.run.mkdir()
        self.conf.write_text(json.dumps({'login_server': 'https://vpn.example.com', 'hostname_prefix': 'tc'}),
                             encoding='utf-8')
        self.mod = load(self.conf, self.data, self.run)

    def test_the_typed_code_stays_and_the_qr_code_is_beside_it(self):
        page = self.mod.approval_page('ABCD EFGH', '', '<svg>q</svg>')
        self.assertIn("administrator's approval", page)
        self.assertIn('ABCD EFGH', page)
        self.assertIn('<svg>q</svg>', page)
        self.assertIn('Approve this thin client', page)
        self.assertIn('display:none', self.mod.approval_page('ABCD EFGH'), 'no machine key: the typed code only')

    def test_the_qr_code_carries_the_machine_key_and_the_minute(self):
        self.mod.set_vault_status('weak')   # P227: the state is kept under /run (memory), not on the stick
        state_file = Path(self.mod.state_file())
        self.assertEqual(state_file, self.run / 'tailscale' / 'tailscaled.state')
        state_file.parent.mkdir()
        state_file.write_text(state('77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a'),
                              encoding='utf-8')
        with mock.patch.object(self.mod.tcapproval, 'qr_svg', side_effect=lambda text: text):
            svg, when = self.mod.approval_qr('LAzpnEyHxUd6DONgq7bDVkLW', 'tc-a1b2c3', now=1797134899)
        self.assertEqual(when, '1797134880')
        self.assertEqual(svg, 'UFTC1:LAzpnEyHxUd6DONgq7bDVkLW:8520f0098930a754748b7ddcb43ef75a:1797134880:tc-a1b2c3')
        state_file.unlink()
        self.assertEqual(self.mod.approval_qr('LAzpnEyHxUd6DONgq7bDVkLW', 'tc-a1b2c3'), ('', ''))

    def test_a_weak_pc_keeps_its_state_in_memory_as_a_file(self):
        # P227 kept a weak PC's node in memory (`mem:`); P234 keeps it in a root-only folder under /run, also memory,
        # so the page can read the machine key. A stick's vault is used as before.
        self.mod.set_vault_status('weak')
        with mock.patch.object(self.mod.os, 'execv', side_effect=SystemExit) as execv:
            with self.assertRaises(SystemExit):
                self.mod.cmd_daemon()
        args = execv.call_args.args[1]
        self.assertIn(f'--state={self.run / "tailscale" / "tailscaled.state"}', args)
        self.assertNotIn('--state=mem:', args)
        self.assertFalse(any(a.startswith('--statedir') for a in args))
        if os.name == 'posix':
            self.assertEqual((self.run / 'tailscale').stat().st_mode & 0o777, 0o700)
        self.mod.set_vault_status('open')
        with mock.patch.object(self.mod, 'mounted', return_value=True), \
                mock.patch.object(self.mod.os, 'execv', side_effect=SystemExit) as execv:
            with self.assertRaises(SystemExit):
                self.mod.cmd_daemon()
        self.assertIn(f'--state={os.path.join(self.mod.VAULT, "tailscale", "tailscaled.state")}', execv.call_args.args[1])

    def test_a_broken_qr_code_never_hides_the_typed_code(self):
        server = self.mod.serve_approval(lambda: 'ABCD EFGH', lambda: 1 / 0)
        try:
            import urllib.request
            port = server.server_address[1]
            answer = json.loads(urllib.request.urlopen(f'http://127.0.0.1:{port}/code', timeout=5).read())
            self.assertEqual(answer, {'code': 'ABCD EFGH', 'qr': '', 'qr_time': ''})
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
