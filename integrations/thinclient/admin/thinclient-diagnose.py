#!/usr/bin/env python3
"""Look inside a thin client from the admin's machine (P287; owner, 17 December 2026).

  python3 thinclient-diagnose.py ADDRESS [--key ~/.ssh/id_ed25519] [--sections report,storage,...] [--lines 400]
                                         [--out FILE]

ADDRESS is the thin client's private-network address (100.x.y.z, from the control server's node list). The admin's
machine must be on the private network, and its key's public half must be in the signed settings
(diagnostics.admin_keys). The script takes a single-use challenge from the thin client, signs the request with
`ssh-keygen -Y sign -n thinclient-diagnostics` (OpenSSH 8.1 or later, Windows' own included; a key held in ssh-agent
works too: give its .pub file), sends it, and prints what comes back (or writes it to --out). Sections: hardware
(the PC's make, model, board, firmware version, processor, memory, Secure Boot, TPM; no serials), report (a
fresh support report), storage (disk controllers and their mode: AHCI, RST, VMD), disks (lsblk), boot (efibootmgr -v),
journal (the thin client's services, the last --lines lines), windows (the Windows installer's files and the EFI
partition's boot record, read-only). Default: all. Nothing on the thin client changes. Written with AI assistance
(Claude).
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

PORT = 8771
NAMESPACE = 'thinclient-diagnostics'
SECTIONS = ('hardware', 'report', 'storage', 'disks', 'boot', 'journal', 'windows')


def request_text(node, nonce, sections, lines):
    return (f'thinclient-diagnostics 1\nnode {node}\nnonce {nonce}\nsections {",".join(sections)}\nlines {lines}\n')


def sign(text, key):
    done = subprocess.run(['ssh-keygen', '-Y', 'sign', '-f', key, '-n', NAMESPACE], input=text.encode('utf-8'),
                          capture_output=True, timeout=120)
    if done.returncode != 0 or b'BEGIN SSH SIGNATURE' not in done.stdout:
        raise SystemExit('ssh-keygen could not sign: ' + done.stderr.decode(errors='replace').strip())
    return done.stdout.decode('ascii')


def call(url, data=None, timeout=300):
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('address')
    ap.add_argument('--key', default=os.path.expanduser('~/.ssh/id_ed25519'))
    ap.add_argument('--sections', default=','.join(SECTIONS))
    ap.add_argument('--lines', type=int, default=400)
    ap.add_argument('--out')
    ap.add_argument('--port', type=int, default=PORT)
    a = ap.parse_args(argv)
    sections = [s for s in a.sections.split(',') if s]
    if not sections or any(s not in SECTIONS for s in sections):
        ap.error('sections: ' + ', '.join(SECTIONS))
    host = f'[{a.address}]' if ':' in a.address else a.address
    base = f'http://{host}:{a.port}'
    status, body = call(base + '/challenge', timeout=30)
    if status != 200:
        raise SystemExit(f'the thin client refused the challenge ({status}): {body.decode(errors="replace").strip()}')
    challenge = json.loads(body)
    text = request_text(challenge['node'], challenge['nonce'], sections, a.lines)
    signature = sign(text, a.key)
    status, body = call(base + '/diagnose', json.dumps({'request': text, 'signature': signature}).encode('utf-8'))
    if status != 200:
        raise SystemExit(f'the thin client refused ({status}): {body.decode(errors="replace").strip()}')
    if a.out:
        with open(a.out, 'wb') as handle:
            handle.write(body)
        print(f'{challenge["node"]}: {len(body)} bytes written to {a.out}')
    else:
        sys.stdout.buffer.write(body)
    return 0


if __name__ == '__main__':
    sys.exit(main())
