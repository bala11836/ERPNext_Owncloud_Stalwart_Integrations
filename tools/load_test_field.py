#!/usr/bin/env python3
"""P144 load test: 30 to 50 made-up supervisors starting a shift at the same moment, against the TEST SITE only.

    python3 tools/load_test_field.py --base https://<test site> --keys /root/p144-load-keys.json [--shift NAME]

Before: on the test server, switch on the site's stand-in for the phone hardware check (site config
`custom_hr_face_test_stand_in: true`, test copy only) and make the accounts and their keys with
`custom_hr.load_test.make_accounts` (docs/sop/load-test.md). After: `custom_hr.load_test.remove_keys`, switch the
stand-in off, and delete the keys file.

Each made-up supervisor runs, in its own thread:
  1. setup, one after another: `bootstrap`, then `face_phone_challenge` and `face_phone_register` with a self-signed
     P-256 key made here (the server's stand-in accepts it only on the test site, only for made-up accounts);
  2. then all together, released by one barrier (the start of a shift): `bootstrap`, `team`, `face_download`,
     `face_sync` (empty, complete) and one `save_capture` for the first worker of the team with `chosen_by: by_hand`
     and no failed checks, which the rules refuse (`mark_by_hand_not_open`): it measures the server's whole path
     without recording any attendance.

Prints one line per call kind (count, errors, p50, p95, max in ms) and every answer code seen. Never prints a key.
Refuses a base address that is not https. Read the result with the server's own load (CPU, workers, queue) taken at
the same time (docs/sop/load-test.md).
"""
import argparse
import base64
import datetime
import json
import secrets
import ssl
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

APP_VERSION = 'load-test-p144'
METHOD = '/api/method/erpnext_drive_integrations.custom_hr.'


def self_signed_chain():
    """One self-signed certificate holding a fresh P-256 key, as Base64 DER (the stand-in's 'chain')."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'p144 load test')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    return [base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode('ascii')]


class Client:
    def __init__(self, base, user, api_key, api_secret, context, timings, lock):
        self.base, self.user = base.rstrip('/'), user
        self.auth = f'token {api_key}:{api_secret}'
        self.context, self.timings, self.lock = context, timings, lock

    def call(self, kind, path, data=None, method='POST'):
        url = self.base + METHOD + path
        body = None
        if method == 'GET' and data:
            url += '?' + urllib.parse.urlencode(data)
        elif data is not None:
            body = urllib.parse.urlencode({k: json.dumps(v) if isinstance(v, (dict, list)) else v
                                           for k, v in data.items()}).encode()
        request = urllib.request.Request(url, data=body, method=method, headers={
            'Authorization': self.auth, 'X-App-Version': APP_VERSION, 'Accept': 'application/json',
            'X-Request-ID': secrets.token_hex(16)})
        started = time.perf_counter()
        status, code, answer = 0, '', {}
        try:
            with urllib.request.urlopen(request, timeout=120, context=self.context) as response:
                status = response.status
                answer = json.loads(response.read() or b'{}')
        except urllib.error.HTTPError as error:
            status = error.code
            try:
                answer = json.loads(error.read() or b'{}')
            except ValueError:
                answer = {}
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            code = type(error).__name__
        took = (time.perf_counter() - started) * 1000
        message = answer.get('message') if isinstance(answer.get('message'), dict) else {}
        code = code or str(answer.get('code') or message.get('code') or answer.get('exc_type') or status)
        with self.lock:
            self.timings.setdefault(kind, []).append((took, status, code))
        return status, message


def run_supervisor(client, barrier, shift_hint):
    device, site, shift = secrets.token_urlsafe(24), None, shift_hint
    try:
        status, boot = client.call('setup bootstrap', 'api.bootstrap', method='GET')
        sites = (boot or {}).get('sites') or []
        site = next((s for s in sites if s.get('supervisor')), sites[0] if sites else None)
        status, challenge = client.call('setup challenge', 'face_api.face_phone_challenge', {'device_id': device})
        if status == 200:
            client.call('setup register', 'face_api.face_phone_register',
                        {'device_id': device, 'chain': self_signed_chain()})
        now = (site or {}).get('shift_now')
        shift = shift_hint or (now.get('name') if isinstance(now, dict) else now) or ''
    finally:
        barrier.wait(timeout=600)  # every thread reaches the start line, even after a failed setup
    client.call('bootstrap', 'api.bootstrap', method='GET')
    team = {}
    if site:
        status, team = client.call('team', 'api.team', {'site': site['name'], 'shift': shift}, method='GET')
    client.call('face_download', 'face_api.face_download', {'device_id': device})
    client.call('face_sync', 'face_api.face_sync', {'device_id': device, 'captures': [], 'attempts': [],
                                                     'request_id': secrets.token_hex(16), 'complete': 1})
    rows = (team or {}).get('workers') or (team or {}).get('team') or []
    if site and rows:
        employee = rows[0].get('employee') or rows[0].get('name')
        client.call('save_capture', 'api.save_capture', {'payload': {
            'site': site['name'], 'shift': shift, 'employee': employee, 'request_id': secrets.token_hex(16),
            'capture_id': secrets.token_hex(16), 'attendance_status': 'Present', 'chosen_by': 'by_hand',
            'session_attempts': []}})


def report(timings, out=sys.stdout):
    for kind in sorted(timings):
        rows = timings[kind]
        times = sorted(t for t, _, _ in rows)
        errors = sum(1 for _, status, _ in rows if status >= 500 or status == 0)
        p95 = times[min(len(times) - 1, int(round(0.95 * (len(times) - 1))))]
        codes = {}
        for _, _, code in rows:
            codes[code] = codes.get(code, 0) + 1
        print(f'{kind:18} n={len(rows):3} errors={errors:3} p50={statistics.median(times):7.0f} '
              f'p95={p95:7.0f} max={times[-1]:7.0f} ms  codes={json.dumps(codes, sort_keys=True)}', file=out)


def main(argv=None):
    parser = argparse.ArgumentParser(description='P144 load test against the test site (made-up supervisors).')
    parser.add_argument('--base', required=True, help='the test site, https only')
    parser.add_argument('--keys', required=True, help='the keys file written by custom_hr.load_test.make_accounts')
    parser.add_argument('--count', type=int, default=0, help='use only this many accounts (default: all)')
    parser.add_argument('--shift', default='', help='the shift to ask for (default: the site\'s current shift)')
    args = parser.parse_args(argv)
    if urllib.parse.urlsplit(args.base).scheme != 'https':
        parser.error('the base address must be https')
    users = json.loads(Path(args.keys).read_text())['users']
    if args.count:
        users = users[:args.count]
    if not 1 <= len(users) <= 60:
        parser.error('between 1 and 60 accounts')
    timings, lock = {}, threading.Lock()
    context = ssl.create_default_context()
    barrier = threading.Barrier(len(users))
    threads = [threading.Thread(target=run_supervisor, args=(
        Client(args.base, u['user'], u['api_key'], u['api_secret'], context, timings, lock), barrier, args.shift))
        for u in users]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(f'{len(users)} made-up supervisors, {time.perf_counter() - started:.1f} s in all')
    report(timings)
    return 0


if __name__ == '__main__':
    sys.exit(main())
