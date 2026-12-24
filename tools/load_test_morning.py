#!/usr/bin/env python3
"""A made-up morning with up to 200 phones, against a TEST copy only (docs/sop/load-test.md, "The morning").

    python3 tools/load_test_morning.py --practise --phones 20 --ramp 20 --pause 0.5 --quiet 20 --quiet-gap 5
    python3 tools/load_test_morning.py --base https://<test site> --i-may-load <test site> --keys <keys file>
    python3 tools/load_test_morning.py --base ... --keys <keys file> --clean-up

Each phone, started one by one over `--ramp` seconds, does what the phone app does in the morning: the start answer
(its site list), Cockpit's cards, the Inbox, the alerts address, the check-in's step, the own check-in with a photo, a
team face check with a photo, the site map (one phone in `--map-every` also fetches the file), one approval, then a
quiet read of the Inbox every `--quiet-gap` seconds for `--quiet` seconds. Every save is sent twice under one request
ID, as after a lost answer: every other phone sends the second one while the first is still on its way.

It never sends more than `--parallel` calls at once, and stops by itself when, of the last 50 answers, more than
`--stop-errors` percent are errors or 5 percent take longer than `--stop-slow` seconds. Ctrl+C stops it too: calls on
their way end, nothing new leaves.

What the server refuses by design: the made-up accounts sign in with API keys and are no key phone, so the step, the
own check-in and the approval end at the rules (EXPECTED). Such a refusal proves nothing about doubles; the table
says how many request IDs did. The built-in picture shows no face; `--photo` takes a made-up face, never a real one.

It goes only to this computer (loopback), or to an address named again in `--i-may-load` with the word "test" in its
name; only with accounts of the made-up domain; and it begins with one single call that must answer as the first
made-up account (`custom_hr.load_test.make_accounts` makes them on a marked test copy only, so production knows none).
It follows no redirect and prints no address, account or key. Python's own library only.
"""
import argparse
import base64
import collections
import hashlib
import http.server
import ipaddress
import json
import math
import os
import random
import re
import secrets
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

DOMAIN = '@attendance-qa.example.net'  # face_phone.QA_DOMAIN (checked in the tests)
APP = 'erpnext_drive_integrations.'
START = APP + 'custom_hr.api.bootstrap'
CARDS = APP + 'phone_app.api.cockpit_cards'
INBOX = APP + 'notifications.api.waiting'
ALERTS = APP + 'mobile_push.api.register_device'
ALERTS_OFF = APP + 'mobile_push.api.unregister_device'
STEP = APP + 'custom_hr.api.check_in_cue'
CHECK_IN = APP + 'custom_hr.api.self_check_in'
FACE = APP + 'custom_hr.api.face_identify'
MAP = APP + 'custom_hr.site_map.site_map'
MAP_FILE = APP + 'custom_hr.site_map.site_map_file'
APPROVE = APP + 'custom_hr.api.review'
READ_S, SAVE_S = 20, 60  # the app's own limits (core CallLimits)
BUSY = 'in_progress'     # the first call still runs: the app waits 5 s and sends the same again
# Refused by design, no errors: an account without an employee record or a key phone, a picture without a face.
EXPECTED = {(STEP, 'phone_only'), (CHECK_IN, 'no_employee'), (CHECK_IN, 'phone_only'), (APPROVE, 'phone_only')}
RULES = {STEP: 'phone_only', CHECK_IN: 'no_employee', FACE: 'no_clear_face', APPROVE: 'phone_only'}  # practice, 'rules'
WINDOW, WINDOW_MIN = 50, 20


class Stopped(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # as the app: handed back as an error, never followed to another address


def allowed(base, i_may=None):
    """Why this address is refused, or None."""
    url = urllib.parse.urlsplit(base)
    host = (url.hostname or '').lower()
    if not host or url.username or url.query or url.fragment or url.path.strip('/') or url.scheme not in ('http', 'https'):
        return 'The address is http(s)://host and nothing else.'
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == 'localhost'
    if loopback:
        return None
    if url.scheme != 'https':
        return 'Another computer is reached with https only.'
    if (i_may or '').lower() != host:
        return 'Another computer needs --i-may-load with the same host name: only with the owner\'s date and his yes.'
    if 'test' not in re.split(r'[.-]', host):
        return 'Only a test site: its host name has the word "test" in it.'
    return None


def picture():
    """About 0.4 MB of grey noise as a PNG: the size of a selfie, no face."""
    width, height = 640, 600
    rows = b''.join(b'\0' + os.urandom(width) for _ in range(height))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    data = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows, 1)) + chunk(b'IEND', b''))
    return 'data:image/png;base64,' + base64.b64encode(data).decode()


def photo(path):
    kind = {'.jpg': 'jpeg', '.jpeg': 'jpeg', '.png': 'png', '.webp': 'webp'}.get(Path(path).suffix.lower())
    if not kind:
        sys.exit('--photo takes a jpg, png or webp file.')
    return f'data:image/{kind};base64,' + base64.b64encode(Path(path).read_bytes()).decode()


def percentile(ordered, share):
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


class Run:
    def __init__(self, base, args, picture_url, site=''):
        self.base, self.args, self.picture, self.site = base.rstrip('/'), args, picture_url, site
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
        self.slots, self.lock, self.stop = threading.Semaphore(args.parallel), threading.Lock(), threading.Event()
        self.why, self.rows, self.window = '', [], collections.deque(maxlen=WINDOW)
        self.longest_turn = self.doubles = self.proved = self.unproved = self.files = self.failed_phones = 0

    def halt(self, why):
        with self.lock:
            self.why = self.why or why
        self.stop.set()

    def pause(self, seconds, low=0.7, high=1.3):
        """The app's own spread; ends at once when the run stops."""
        if self.stop.wait(seconds * random.uniform(low, high)):
            raise Stopped

    def expected(self, method, code):
        return (method, code) in EXPECTED or (method == FACE and code == 'no_clear_face' and not self.args.photo)

    def call(self, account, kind, method, data=None, get=False, request_id=None):
        """One call as the app makes it: (status, code, message). Never more than `--parallel` at once."""
        asked = time.perf_counter()
        with self.slots:
            if self.stop.is_set():
                raise Stopped
            url, body = f'{self.base}/api/method/{method}', None
            headers = {'Authorization': f"token {account['api_key']}:{account['api_secret']}", 'Accept': 'application/json',
                       'X-App-Version': 'load-test-morning', 'X-Request-ID': request_id or secrets.token_hex(16)}
            if self.site:
                headers['Host'] = self.site
            if get:
                url += '?' + urllib.parse.urlencode(data or {})
            else:
                body = json.dumps(data or {}).encode()
                headers['Content-Type'] = 'application/json'
            request = urllib.request.Request(url, data=body, headers=headers, method='GET' if get else 'POST')
            status, code, answer, wait, began = 0, '', {}, 0, time.perf_counter()
            # ponytail: a new connection for every call (the app keeps some open): a little harder on TLS than life.
            try:
                try:
                    response = self.opener.open(request, timeout=READ_S if get else SAVE_S)
                except urllib.error.HTTPError as error:
                    response = error  # a refusal is an answer too
                with response:
                    status, raw, wait = response.status, response.read(), response.headers.get('Retry-After') or 0
            except Exception as error:  # noqa: BLE001  no answer, or one cut off: an error of the run, never its end
                status, raw, code = 0, b'', type(getattr(error, 'reason', error)).__name__
            took = time.perf_counter() - began
        if method != MAP_FILE or status != 200:
            try:
                answer = json.loads(raw or b'{}')
            except ValueError:
                code = code or ('' if status >= 300 else 'not_json')
        answer = answer if isinstance(answer, dict) else {}
        message = answer.get('message') if isinstance(answer.get('message'), dict) else {}
        code = str(code or answer.get('code') or message.get('code') or answer.get('exc_type') or status)
        bad = (status != 200 or code == 'not_json') and code != BUSY and not self.expected(method, code)
        with self.lock:
            self.longest_turn = max(self.longest_turn, began - asked)
            self.rows.append((kind, began + took, took, status, code, bad))
            # The map file's time is the line's, not the server's: it never counts as a slow answer.
            self.window.append((bad, 0 if method == MAP_FILE else took))
            window = list(self.window)
        if len(window) >= WINDOW_MIN:
            errors = 100 * sum(b for b, _ in window) / len(window)
            slow = percentile(sorted(t for _, t in window), 0.95)
            if errors > self.args.stop_errors:
                self.halt(f'{errors:.0f} % of the last {len(window)} answers were errors')
            elif slow > self.args.stop_slow:
                self.halt(f'5 % of the last {len(window)} answers took longer than {self.args.stop_slow:g} s')
        if status in (429, 503) and str(wait).isdigit():
            self.pause(min(int(wait), 1800), 1, 1)  # as the app (core SlowDown); this phone does nothing meanwhile
        return status, code, message

    def twice(self, account, kind, method, data, request_id, overlap):
        """One save sent twice under one request ID, as after a lost answer; counts what the server did twice."""
        answers = []

        def send(name):
            try:
                answers.append(self.call(account, name, method, data, request_id=request_id))
            except Stopped:
                pass
        if overlap:
            other = threading.Thread(target=send, args=(kind,), daemon=True)
            other.start()
            send(kind + ' again')
            other.join()
        else:
            send(kind)
            self.pause(self.args.pause)
            send(kind + ' again')
        for _ in range(5):
            if not any(code == BUSY for _, code, _ in answers) or self.stop.is_set():
                break
            self.pause(5)
            answers = [a for a in answers if a[1] != BUSY]
            send(kind + ' again')
        done = [message for status, _, message in answers if status == 200]
        fresh = sum(not message.get('repeated') for message in done)
        records = len({message.get('name') for message in done})
        with self.lock:
            self.doubles += max(fresh - 1, records - 1, 0)
            self.proved += len(done) > 1
            self.unproved += len(done) < 2
        if self.stop.is_set():
            raise Stopped

    def phone(self, number, account):
        try:
            self.pause(self.args.ramp * number / self.args.phones, 1, 1)
            status, _, start = self.call(account, 'start answer', START, get=True)
            sites = [s for s in start.get('sites') or [] if isinstance(s, dict) and s.get('supervisor')]
            if status != 200 or start.get('user') != account['user'] or not sites:
                with self.lock:
                    self.failed_phones += 1
                return
            site, overlap, step = sites[0]['name'], number % 2 == 1, lambda: self.pause(self.args.pause)
            self.call(account, 'cockpit cards', CARDS, get=True)
            self.call(account, 'inbox', INBOX, get=True)
            rid = secrets.token_hex(16)
            self.twice(account, 'alerts address', ALERTS,
                       {'token': address(account), 'platform': 'android', 'request_id': rid}, rid, overlap)
            step()
            _, _, cue = self.call(account, 'check-in step', STEP)
            step()
            rid, now = secrets.token_hex(16), time.strftime('%Y-%m-%d %H:%M:%S')
            self.twice(account, 'check-in', CHECK_IN, {'payload': json.dumps({
                'site': site, 'request_id': rid, 'latitude': 0, 'longitude': 0, 'accuracy_m': 10, 'gps_captured_at': now,
                'device_captured_at': now, 'clock_offset_s': 0, 'photo': self.picture, 'cue_id': cue.get('cue_id'),
                'cue': cue.get('cue'), 'cue_result': 'passed'})}, rid, overlap)
            step()
            rid = secrets.token_hex(16)
            self.twice(account, 'face check', FACE, {'site': site, 'shift': sites[0].get('shift_now'),
                                                    'photo': self.picture, 'attempt_id': rid}, rid, overlap)
            step()
            _, _, found = self.call(account, 'site map', MAP, {'site': site}, get=True)
            if found.get('map') and number % self.args.map_every == 0:
                status, _, _ = self.call(account, 'site map file', MAP_FILE, {'site': site}, get=True)
                with self.lock:
                    self.files += status == 200
            step()
            rid = secrets.token_hex(16)
            self.twice(account, 'approval', APPROVE, {'name': 'LOAD-TEST-NO-ENTRY', 'decision': 'Approve', 'remarks': '',
                                                      'revision': 1, 'request_id': rid}, rid, overlap)
            end = time.monotonic() + self.args.quiet
            while time.monotonic() < end:
                self.pause(self.args.quiet_gap, 0.8, 1.2)
                self.call(account, 'inbox (quiet)', INBOX, get=True)
            self.call(account, 'alerts off', ALERTS_OFF, {'token': address(account)})
        except Stopped:
            pass
        except Exception as error:  # noqa: BLE001  a fault of this tool ends the run, never silently one phone
            self.halt(f'a fault in this tool: {type(error).__name__}')

    def report(self, seconds):
        kinds = collections.OrderedDict()
        for row in self.rows:
            kinds.setdefault(row[0], []).append(row)
        print(f'{"call":22}{"answers":>8}{"errors":>7}{"50%":>8}{"95%":>8}{"99%":>8}{"max":>8}  answer codes (times in ms)')
        for kind, rows in [*kinds.items(), ('ALL', self.rows)]:
            times = sorted(r[2] * 1000 for r in rows) or [0]
            codes = collections.Counter(r[4] for r in rows)
            print(f'{kind:22}{len(rows):8}{sum(r[5] for r in rows):7}' + ''.join(f'{percentile(times, p):8.0f}' for p in (.5, .95, .99, 1))
                  + ('  ' + ', '.join(f'{c} x{n}' for c, n in sorted(codes.items())) if kind != 'ALL' else ''))
        busiest = max(collections.Counter(int(r[1]) for r in self.rows).values(), default=0)
        errors = collections.Counter((r[0], r[4]) for r in self.rows if r[5])
        print(f'\nanswers per second: {len(self.rows) / max(seconds, .001):.1f} on average, {busiest} in the busiest second'
              f'\nlongest wait for one of the {self.args.parallel} places: {self.longest_turn * 1000:.0f} ms (not in the times above)'
              f'\nerrors by kind: {", ".join(f"{k} {c} x{n}" for (k, c), n in sorted(errors.items())) or "none"}'
              f'\nphones that could not start: {self.failed_phones}; site map files fetched: {self.files}'
              f'\nDOUBLES MADE BY RETRIES: {self.doubles} (proved on {self.proved} request IDs; {self.unproved} were refused '
              'or unanswered and prove nothing)')


def address(account):
    """A made-up alerts address, the same at every run, so --clean-up finds it. Google knows no such phone."""
    return 'LOAD-TEST:' + hashlib.sha256(account['user'].encode()).hexdigest() * 2


# ---------- the practice server: this computer only, made-up answers ----------

class Practice(http.server.ThreadingHTTPServer):
    """Keeps each request ID once, as custom_hr/request_log.py does. `fault`: 'double' forgets the IDs, 'errors' and
    'slow' answer so, 'rules' refuses what the real server refuses a made-up account (the tests)."""
    daemon_threads, request_queue_size = True, 128

    def __init__(self, fault='', delay=0.03):
        super().__init__(('127.0.0.1', 0), Answers)
        self.fault, self.delay, self.kept, self.records, self.lock = fault, delay, {}, 0, threading.Lock()
        self.busy = self.most = 0
        self.base = f'http://127.0.0.1:{self.server_address[1]}'
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Answers(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_one(self):
        me, method = self.server, self.path.split('?')[0].rsplit('/', 1)[-1]
        raw = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        user = self.headers.get('Authorization', '').removeprefix('token ').split(':')[0]
        with me.lock:
            me.busy += 1
            me.most = max(me.most, me.busy)
        time.sleep(1.5 if me.fault == 'slow' else me.delay * random.uniform(.5, 2))
        if me.fault == 'errors' and method != START:
            status, answer = 500, {'exc_type': 'MadeUpError'}
        elif me.fault == 'rules' and method in RULES:
            status, answer = 417, {'code': RULES[method]}
        elif method == MAP_FILE:
            status, answer = 200, os.urandom(2 << 20)
        elif method in (ALERTS, CHECK_IN, FACE, APPROVE):
            data = json.loads(raw)
            data = json.loads(data['payload']) if 'payload' in data else data
            rid, digest = data.get('request_id') or data.get('attempt_id'), hashlib.sha256(raw).digest()
            with me.lock:
                kept = None if me.fault == 'double' else me.kept.get(rid)
                if kept is None:
                    me.records += 1
                    me.kept[rid] = digest, {'name': f'MADE-UP-{me.records}', 'request_id': rid}
            if kept and kept[0] != digest:
                status, answer = 417, {'code': 'request_id_mismatch'}
            else:
                status, answer = 200, dict(kept[1], repeated=True) if kept else me.kept[rid][1]
        else:
            status, answer = 200, {
                START: {'user': user, 'sites': [{'name': 'MADE-UP-SITE', 'supervisor': True, 'shift_now': 'Day'}]},
                STEP: {'cue_id': secrets.token_hex(16), 'cue': 'blink', 'expires_in_s': 120},
                MAP: {'ok': True, 'map': {'version': 1}}}.get(method, {'ok': True, 'items': []})
        body = answer if isinstance(answer, bytes) else json.dumps(answer if status != 200 else {'message': answer}).encode()
        with me.lock:
            me.busy -= 1
        self.send_response(status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = handle_one


def number(low, high, kind=int):
    def read(text):
        value = kind(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f'from {low} to {high}')
        return value
    return read


def main(argv=None):
    parser = argparse.ArgumentParser(description='A made-up morning with up to 200 phones, against a test copy only.')
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument('--practise', action='store_true', help='against a small made-up server on this computer')
    where.add_argument('--base', help='the test copy: https://host, or a loopback address')
    parser.add_argument('--i-may-load', metavar='HOST', help='the same host name again: the owner gave the date and his yes')
    parser.add_argument('--site', default='', help='the site name to send as Host (only with a loopback address)')
    parser.add_argument('--keys', help='the keys file of custom_hr.load_test.make_accounts')
    parser.add_argument('--phones', type=number(1, 200), default=200)
    parser.add_argument('--parallel', type=number(1, 200), default=20, help='never more calls at once (default 20)')
    parser.add_argument('--ramp', type=number(0, 7200, float), default=900, help='seconds until the last phone starts (900)')
    parser.add_argument('--pause', type=number(0, 600, float), default=3, help='seconds between two steps of a phone (3)')
    parser.add_argument('--quiet', type=number(0, 7200, float), default=300, help='seconds of quiet reading at the end (300)')
    parser.add_argument('--quiet-gap', type=number(1, 3600, float), default=60, help='seconds between two quiet reads (60)')
    parser.add_argument('--map-every', type=number(1, 200), default=10, help='one phone in so many fetches the map file (10)')
    parser.add_argument('--photo', help='a made-up face (jpg, png, webp), never a real person')
    parser.add_argument('--stop-errors', type=number(0, 50, float), default=5, help='stop above this percent of errors (5)')
    parser.add_argument('--stop-slow', type=number(.1, 60, float), default=10, help='stop when 5 %% take longer, seconds (10)')
    parser.add_argument('--clean-up', action='store_true', help='only take the made-up alerts addresses away again')
    args = parser.parse_args(argv)
    if args.practise:
        server = Practice()
        base = server.base
        users = [{'user': f'fake-load-supervisor{i:02d}{DOMAIN}', 'api_key': f'fake-load-supervisor{i:02d}{DOMAIN}',
                  'api_secret': 'none'} for i in range(1, args.phones + 1)]
    else:
        base = args.base
        if refused := allowed(base, args.i_may_load):
            parser.error(refused)
        if args.site and allowed(base):
            parser.error('--site goes with a loopback address only.')
        if not args.keys:
            parser.error('--keys is needed.')
        users = json.loads(Path(args.keys).read_text(encoding='utf-8'))['users'][:args.phones]
        if len(users) < args.phones:
            parser.error(f'the keys file has {len(users)} accounts; ask for as many with --phones, or make more.')
    if any(not str(u.get('user')).lower().endswith(DOMAIN) for u in users):
        parser.error('only accounts of the made-up domain are used; the keys file has another one.')
    run = Run(base, args, photo(args.photo) if args.photo else picture(), args.site)
    # One single call first: the server must know the first made-up account, which production never does.
    status, code, start = run.call(users[0], 'first look', START, get=True)
    if status != 200 or start.get('user') != users[0]['user']:
        print(f'refused: this server does not answer as the made-up account ({code}). Nothing else was sent.')
        return 2
    run.rows.clear()
    run.window.clear()
    began = time.perf_counter()
    if args.clean_up:
        try:
            for user in users:
                run.call(user, 'alerts off', ALERTS_OFF, {'token': address(user)})
        except Stopped:
            print(f'STOPPED EARLY: {run.why}. Run it again later.')
        run.report(time.perf_counter() - began)
        return 2 if run.why else 0
    threads = [threading.Thread(target=run.phone, args=(i, u), daemon=True) for i, u in enumerate(users)]
    for thread in threads:
        thread.start()
    try:
        while any(thread.is_alive() for thread in threads):
            time.sleep(.2)
    except KeyboardInterrupt:
        run.halt('stopped by hand')
        for thread in threads:
            thread.join(SAVE_S)
    seconds = time.perf_counter() - began
    print(f'{args.phones} made-up phones, at most {args.parallel} calls at once, {seconds:.0f} s'
          + (' (PRACTICE: numbers of this computer, not of the ERP)' if args.practise else ''))
    run.report(seconds)
    if args.practise:
        print(f'practice server: {server.records} saves kept, at most {server.most} calls at once')
        server.shutdown()
    if run.why:
        print(f'STOPPED EARLY: {run.why}. Run again with --clean-up when the server is well.')
        return 2
    return 3 if run.doubles or run.failed_phones else 0


if __name__ == '__main__':
    sys.exit(main())
