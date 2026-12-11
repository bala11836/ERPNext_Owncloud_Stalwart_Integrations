"""The support screen's consent gate (P194; owner, 7 December 2026): no screen is shared without the person's
consent. Accept, decline, no answer, "End now", nobody at the screen, a second request while one runs, and the log
entry. The gate and its parts are imported for real from the image's own file; only the network and wayvnc are faked
(socket pairs). Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc-gate'
EXTENSION = ROOT / 'integrations/thinclient/rootfs/usr/share/thinclient/consent-extension'


def load_gate():
    loader = importlib.machinery.SourceFileLoader('thinclient_vnc_gate', str(GATE))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


gate_module = load_gate()


class FakeShare:
    def __init__(self):
        self.terminated = False

    def terminate(self):
        self.terminated = True


class Person(threading.Thread):
    """The browser side: reads the gate's messages and answers like the person would."""

    def __init__(self, conn, answer=None, end_after=None):
        super().__init__(daemon=True)
        self.conn, self.answer, self.end_after = conn, answer, end_after
        self.seen = []

    def run(self):
        buffer = b''
        try:
            while True:
                chunk = self.conn.recv(4096)
                if not chunk:
                    return
                buffer += chunk
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    msg = json.loads(line)
                    self.seen.append(msg)
                    if msg['type'] == 'request' and self.answer:
                        self.conn.sendall((json.dumps({'type': 'answer', 'id': msg['id'], 'answer': self.answer}) + '\n').encode())
                    if msg['type'] == 'active' and self.end_after is not None:
                        time.sleep(self.end_after)
                        self.conn.sendall(b'{"type": "end"}\n')
        except OSError:
            return


class Consent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, 'support-log.jsonl')
        self.screen = gate_module.Screen()
        self.shares = []
        self.desks = []

    def person(self, **kw):
        ours, theirs = socket.socketpair()
        self.screen.add(ours)
        p = Person(theirs, **kw)
        p.start()
        time.sleep(0.05)
        return p

    def gate(self, timeout=2, wayvnc_side=None):
        def share(_path):
            proc = FakeShare()
            self.shares.append(proc)
            return proc
        return gate_module.Gate(
            self.screen, {'consent_timeout_seconds': timeout, 'max_session_minutes': 5}, 'thinclient-a1b2c3',
            whois_fn=lambda ip: {'node': 'admin-laptop', 'user': 'admin@example.com', 'address': ip},
            share_fn=share, record_fn=lambda e: gate_module.record(e, self.log),
            connect_fn=lambda _path: wayvnc_side, desk_fn=lambda: self.desks.append('desk'))

    def entries(self):
        with open(self.log, encoding='utf-8') as handle:
            return [json.loads(line) for line in handle]

    def test_accept_shares_the_screen_until_end_now(self):
        person = self.person(answer='accept', end_after=0.3)
        admin, admin_gate_end = socket.socketpair()
        wayvnc, wayvnc_gate_end = socket.socketpair()
        result = {}
        worker = threading.Thread(target=lambda: result.update(self.gate(wayvnc_side=wayvnc_gate_end)
                                                               .handle(admin_gate_end, '100.100.0.9')))
        worker.start()
        admin.sendall(b'RFB 003.008\n')
        wayvnc.settimeout(2)
        self.assertEqual(wayvnc.recv(100), b'RFB 003.008\n', 'bytes reach the screen share only after consent')
        worker.join(5)
        self.assertEqual(result['answer'], 'session over (ended)')
        self.assertTrue(self.shares[0].terminated, 'the share stops when the session ends')
        for _ in range(40):   # the person's side reads the last message on its own thread
            if 'ended' in [m['type'] for m in person.seen]:
                break
            time.sleep(0.05)
        types = [m['type'] for m in person.seen]
        self.assertEqual(types[:2], ['request', 'active'])
        self.assertIn('ended', types)
        request = person.seen[0]
        self.assertIn('admin-laptop', request['who'])
        self.assertEqual(request['device'], 'thinclient-a1b2c3')
        self.assertEqual([e['answer'] for e in self.entries()], ['accept', 'session over (ended)'])

    def test_decline_refuses_and_never_starts_the_share(self):
        self.person(answer='decline')
        admin, admin_gate_end = socket.socketpair()
        entry = self.gate().handle(admin_gate_end, '100.100.0.9')
        self.assertEqual(entry['answer'], 'decline')
        self.assertEqual(self.shares, [])
        self.assertEqual(self.desks, ['desk'], 'P219: the Desk comes to the front before the prompt')
        admin.settimeout(2)
        self.assertEqual(admin.recv(10), b'', 'the connection is closed')

    def test_no_answer_within_the_timeout_is_refused(self):
        person = self.person(answer=None)
        _admin, admin_gate_end = socket.socketpair()
        entry = self.gate(timeout=0.3).handle(admin_gate_end, '100.100.0.9')
        self.assertEqual(entry['answer'], 'timeout')
        self.assertEqual(self.shares, [])
        time.sleep(0.1)
        self.assertIn('withdrawn', [m['type'] for m in person.seen], 'the prompt is taken away again')

    def test_nobody_at_the_screen_is_refused(self):
        _admin, admin_gate_end = socket.socketpair()
        entry = self.gate().handle(admin_gate_end, '100.100.0.9')
        self.assertEqual(entry['answer'], 'nobody')
        self.assertEqual(self.shares, [])
        self.assertEqual(self.desks, [], 'nobody to show the Desk to')

    def test_a_second_request_while_one_runs_is_refused(self):
        self.person(answer=None)
        g = self.gate(timeout=1)
        _a, first = socket.socketpair()
        worker = threading.Thread(target=g.handle, args=(first, '100.100.0.9'))
        worker.start()
        time.sleep(0.1)
        _b, second = socket.socketpair()
        self.assertEqual(g.handle(second, '100.100.0.10')['answer'], 'refused: busy')
        worker.join(3)

    def test_every_request_and_answer_is_logged(self):
        self.person(answer='decline')
        _admin, admin_gate_end = socket.socketpair()
        self.gate().handle(admin_gate_end, '100.100.0.9')
        entry = self.entries()[0]
        self.assertEqual({k: entry[k] for k in ('node', 'user', 'address', 'device', 'answer')},
                         {'node': 'admin-laptop', 'user': 'admin@example.com', 'address': '100.100.0.9',
                          'device': 'thinclient-a1b2c3', 'answer': 'decline'})
        self.assertRegex(entry['time'], r'^\d{4}-\d{2}-\d{2}T')

    def test_the_timeout_setting_stays_within_its_range(self):
        path = os.path.join(self.tmp.name, 'support.json')
        for value, expected in ((45, 45), (5, 30), (500, 30), (True, 30), ('x', 30)):
            Path(path).write_text(json.dumps({'consent_timeout_seconds': value}), encoding='utf-8')
            self.assertEqual(gate_module.support_settings(path)['consent_timeout_seconds'], expected, value)

    def test_only_a_real_click_answers_and_only_our_extension_reaches_the_gate(self):
        content = (EXTENSION / 'content.js').read_text(encoding='utf-8')
        self.assertIn('e.isTrusted', content)
        self.assertIn("attachShadow({mode: 'closed'})", content)
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('key', manifest)
        host = json.loads((EXTENSION.parent / 'in.unformat.thinclient_consent.json').read_text(encoding='utf-8'))
        import base64
        import hashlib
        der = base64.b64decode(manifest['key'])
        ident = ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(der).hexdigest()[:32])
        self.assertEqual(host['allowed_origins'], [f'chrome-extension://{ident}/'])


if __name__ == '__main__':
    unittest.main()
