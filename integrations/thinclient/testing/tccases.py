#!/usr/bin/env python3
"""The cases of the thin-client test harness (P303) and their runner: the quick check, the full round, single cases.

  tccases.py [--config FILE] quick VERSION_DIR [--base REF --head REF] [--cases a,b]
  tccases.py [--config FILE] full VERSION_DIR [--skip a,b]
  tccases.py [--config FILE] run VERSION_DIR CASE [CASE ...]
  tccases.py list

Every case runs on its own virtual PC in a virtual-PC place (TC_PLACES at a time, shared by every run on the
machine; never the build lock, see tclib.LockPool), after a resource check: a case that cannot start is "not run".
Steps wait for lines on the PC's serial console with deadlines; the screen reading is a second opinion ("needs a
look"). Results: one line per check in TC_RESULTS/VERSION.txt (time, case, PASS / FAIL / needs a look / not run,
detail). Menu texts and console lines are read from the module's own files (TC_SOURCE, default this checkout).

Build once (P303): the version folder is the TEST folder of a production-keyed build (tc-round.sh build): its stick
carries the test add-on, which tcpc lays on again before every power-on. At the end of a run the release folder the
test folder came from is compared with the tested set (release-unchanged): a test never writes the release files.
Written with AI assistance (Claude Code).
"""
import argparse
import concurrent.futures
import contextlib
import os
import re
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tclib  # noqa: E402
from tclib import FAIL, LOOK, NOT_RUN, PASS  # noqa: E402
import tcpc  # noqa: E402

MODULE = os.path.dirname(HERE)

# Console lines the harness waits for, with the file of the module that writes them (checked by the unit tests, so a
# changed text in the code fails the pull request instead of a round) (design 4.3, fix 5).
MARKERS = {
    'verified': (r'Image check, slot [AB]: verified ', 'rootfs/usr/lib/live/boot/0031-thinclient-verify',
                 'Image check, slot'),
    'verified_word': (None, 'rootfs/usr/local/lib/thinclient/tc-verify-slot', 'say "verified $want"'),
    'first_start': (r'not enrolled: the first-start page is shown', 'rootfs/usr/local/sbin/thinclient-enrol',
                    'not enrolled: the first-start page is shown'),
    # our menu runs as thinclient-install.service (the generator's own kernel line is below the console's log level)
    'menu_opens': (r'Started thinclient-install\.service', 'rootfs/etc/systemd/system/thinclient-install.service',
                   'Description=Thin client: install on this PC, or remove from it'),
    'disk_menu_written': (r'start menu: written for the PC', 'rootfs/usr/local/sbin/thinclient-stick',
                          "print('start menu: written for ' + (\"the PC's own disk"),
    'slot_good': (r'Finished thinclient-stick-good\.service', 'rootfs/etc/systemd/system/thinclient-stick-good.service',
                  'Description=Mark this stick slot good'),
    'journal_kept': (r'Finished thinclient-journal\.service', 'rootfs/etc/systemd/system/thinclient-journal.service',
                     'Description=Thin client: keep the log across restarts'),
    'kiosk': (r'Started thinclient-kiosk\.service', 'rootfs/etc/systemd/system/thinclient-kiosk.service',
              'Description=Thin client kiosk'),
    'shell': (re.escape(tcpc.SHELL_MARK), 'test_addon.py', 'Description=Test shell on the second serial port'),
    # the test add-on's own line (a test start, not a release); without it the production-keyed image refuses the
    # test-signed list: the key line, then the stick's stop line
    'addon': (r'TEST start: test add-on loaded', 'test_addon.py', 'TEST start: test add-on loaded'),
    'refused_key': (r"refused the signed list's signature is not one of our keys",
                    'rootfs/usr/local/lib/thinclient/tc-verify-slot',
                    "refused the signed list's signature is not one of our keys"),
    'neither': (r'Neither version on this stick passed its check', 'rootfs/usr/lib/live/boot/0031-thinclient-verify',
                'Neither version on this stick passed its check.'),
}
# Screen texts that are not module constants, with the file that shows them (same unit-test check).
SCREEN = {
    'first_start': ('Set up this Universal Client', 'rootfs/usr/local/sbin/thinclient-enrol'),
    'ms_look': ('look for it', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    'ms_found': ('Found', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    'ms_done': ('Remove the new stick', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    'disk_number': ('number of the disk', 'rootfs/usr/local/sbin/thinclient-install'),
    'has_windows': ('has Windows', 'rootfs/usr/local/sbin/thinclient-install'),
    'data_words': ("the thin client's data", 'rootfs/usr/local/sbin/thinclient-install'),
    'take_out': ('Take the stick out', 'rootfs/usr/local/sbin/thinclient-install'),
    'stopped': ('Stopped. Nothing was changed', 'rootfs/usr/local/sbin/thinclient-erase-install'),
    'updating': ('Updating the installed thin client', 'rootfs/usr/local/sbin/thinclient-menu'),
    # both Done texts: "... starts at the next restart" and (an installed version from before the staged update)
    # "... starts after the PC has restarted twice"
    'update_done': ('The new version starts', 'rootfs/usr/local/sbin/thinclient-menu'),
    'reset_word': ('(capital letters) to go ahead', 'rootfs/usr/local/sbin/thinclient-reset'),
    'reset_done': ('Done. The PC restarts now', 'rootfs/usr/local/sbin/thinclient-reset'),
}
# The erase and install prompts (most advanced first): what to type, or a state word.
PROMPTS = [('takeout', r'take the stick out', None), ('notdone', r'not done', None), ('done', r'^done\.', None),
           ('erase', r'type erase', 'ERASE'), ('install', r'type install', 'INSTALL'),
           ('mode', r'type 1 or 2', '1'), ('disk', r'number of the disk', '1')]


def marker(name):
    return MARKERS[name][0]


def menu_texts(source=MODULE):
    """The menu's lines and the loader's one line, read from thinclient-menu and tcsdboot.py (never copied)."""
    m = tclib.py_constants(os.path.join(source, 'rootfs/usr/local/sbin/thinclient-menu'))
    s = tclib.py_constants(os.path.join(source, 'rootfs/usr/local/lib/thinclient/tcsdboot.py'))
    t = {k: m[k] for k in ('THIN', 'THIN_STICK', 'THIN_INSTALLED', 'CHECK', 'INSTALL_LINE', 'ERASE', 'UPDATE',
                           'RESET_HERE', 'RESET_INSTALLED', 'REMOVE_TC', 'MAKESTICK', 'STICK_IN')}
    t['HEAD_STICK'], t['HEAD_DISK'] = s['HEADING_STICK'], s['HEADING_DISK']
    t['PLUGGED'] = t['STICK_IN'].split('.')[0]          # "A thin-client stick is plugged in"
    t['F12'] = 'usually F12' if 'usually F12' in t['STICK_IN'] else t['STICK_IN'].split('(')[-1].rstrip(').')
    t['WINDOWS'] = 'Windows'
    return t


def menu_case(name, t):
    """firmware, start from, PC disk, extra stick, + lines, - lines (the owner's table of 18 December 2026)."""
    H_S, H_D = t['HEAD_STICK'], t['HEAD_DISK']
    W = t['WINDOWS']
    specs = {
        'disk-nostick': ('uefi', 'disk', 'tc-new', '-', [H_D, t['THIN'], t['RESET_HERE'], t['MAKESTICK']],
                         [H_S, W, t['INSTALL_LINE'], t['UPDATE'], t['PLUGGED']]),
        'disk-stickin': ('uefi', 'disk', 'tc-new', 'newstick', [H_D, t['PLUGGED'], t['F12'], t['MAKESTICK']],
                         [H_S, t['UPDATE']]),
        'stick-blank': ('uefi', 'stick', 'blank', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['INSTALL_LINE'],
                                                        t['MAKESTICK']], [t['THIN_INSTALLED'], W, t['UPDATE']]),
        'stick-windows': ('uefi', 'stick', 'win', '-', [H_S, t['THIN_STICK'], W, t['CHECK'], t['INSTALL_LINE'],
                                                        t['MAKESTICK']], [t['THIN_INSTALLED'], t['UPDATE']]),
        # an older install that never started with the staged unit: the Update line shows (P296 follow-up, owner,
        # 20 December 2026: such a version gets the stick's version with a one-time start of its own; earlier, from
        # 19 December 2026, the line showed only when the installed thin client noted staged_ok at a good start)
        'stick-tc-newer': ('uefi', 'stick', 'tc-old', '-', [H_S, t['THIN_STICK'], t['THIN_INSTALLED'], t['CHECK'],
                                                            t['UPDATE'], t['RESET_INSTALLED'], t['REMOVE_TC'],
                                                            t['MAKESTICK']],
                           [t['INSTALL_LINE']]),
        'stick-tc-same': ('uefi', 'stick', 'tc-new', '-', [H_S, t['THIN_STICK'], t['THIN_INSTALLED'], t['CHECK'],
                                                           t['RESET_INSTALLED'], t['REMOVE_TC'], t['MAKESTICK']],
                          [t['UPDATE']]),
        'bios-stick-blank': ('bios', 'stick', 'blank', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['INSTALL_LINE'],
                                                             t['MAKESTICK']], [t['THIN_INSTALLED'], t['UPDATE']]),
        'bios-stick-mbrwin': ('bios', 'stick', 'mbrwin', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['MAKESTICK']],
                              [t['INSTALL_LINE'], t['UPDATE']]),
        'bios-disk': ('bios', 'disk', 'tc-new', '-', [H_D, t['THIN'], t['RESET_HERE'], t['MAKESTICK']],
                      [H_S, t['INSTALL_LINE'], t['PLUGGED']]),
    }
    fw, boot, disk, extra, plus, minus = specs[name]
    # "Erase this PC and install the thin client only": on a stick start when the PC's disk has something on it and no
    # thin client is installed there (owner, 20 December 2026: "just remove 2nd lane from bottom")
    if boot == 'stick' and disk != 'blank' and not disk.startswith('tc-'):
        plus = plus + [t['ERASE']]
    else:
        minus = minus + [t['ERASE']]
    return fw, boot, disk, extra, plus, minus


MENU_CASES = ['disk-nostick', 'disk-stickin', 'stick-blank', 'stick-windows', 'stick-tc-newer', 'stick-tc-same',
              'bios-stick-blank', 'bios-stick-mbrwin', 'bios-disk']


# ---------------------------------------------------------------------------------------------------- one run
class Run:
    def __init__(self, cfg, version_dir):
        self.cfg = cfg
        self.version_dir = os.path.abspath(version_dir)
        if not os.path.isfile(os.path.join(self.version_dir, 'stick.img')):
            raise SystemExit(f'STOP: no stick.img in {self.version_dir}')
        self.version = os.path.basename(self.version_dir.rstrip('/'))
        # build once: the test add-on in the version folder (tc-round.sh build); without it (a folder built before
        # P303 part B) the stick is used as it is
        self.addon = os.path.isfile(os.path.join(self.version_dir, tcpc.ADDON_FILE))
        self.results = os.path.join(cfg['TC_RESULTS'], f'{self.version}.txt')
        stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
        self.id = f'{self.version}-{stamp}'
        self.work = os.path.join(cfg['TC_WORK'], 'runs', self.id)
        os.makedirs(self.work, mode=0o700, exist_ok=True)
        self.source = cfg.get('TC_SOURCE') or MODULE
        self.texts = menu_texts(self.source)
        self.pool = tclib.LockPool(cfg['TC_LOCK_DIR'], cfg['TC_PLACES'])
        self.box = tcpc.Box(f"{cfg['TC_CONTAINER_PREFIX']}-{stamp.lower()}-{os.getpid()}", cfg['TC_QEMU_IMAGE'],
                            self.work, self.version_dir, cfg.get('TC_OLD_VERSION_DIR', ''),
                            cfg.get('TC_OLD_P296_VERSION_DIR', ''))
        self.prime_lock = threading.Lock()
        self.print_lock = threading.Lock()
        self.timings = []

    def say(self, case, msg):
        with self.print_lock:
            line = f'[{time.strftime("%H:%M:%S")}] {case}: {msg}'
            print(line, flush=True)
            with open(os.path.join(self.work, 'run.log'), 'a') as f:
                f.write(line + '\n')

    def result(self, case, status, detail=''):
        line = tclib.append_result(self.results, case, status, detail)
        self.say(case, line.split('\t', 2)[2].rstrip())

    # ---------------------------------------------------------------- the place, resources, memory
    @contextlib.contextmanager
    def place(self, case, need_mb):
        cfg = self.cfg
        problems = tclib.resource_problems(0, cfg['TC_WORK'], int(cfg['TC_DISK_LIMIT']))
        if problems:
            raise tclib.NotRun('; '.join(problems))
        idx, fd = self.pool.acquire(int(cfg['TC_PLACE_WAIT']))
        holder = None
        try:
            self.say(case, f'virtual-PC place {idx}')
            if need_mb and tclib.mem_available_mb() < need_mb and cfg['TC_MEMORY_HOLD'] == 'auto':
                holder = subprocess.Popen(
                    [sys.executable, os.path.join(HERE, 'tclib.py'), 'memhold', cfg['TC_BUILD_LOCK'],
                     cfg['TC_LOCK_DIR'], cfg['TC_PLACES']], start_new_session=True,
                    stdout=open(os.path.join(self.work, 'memhold.log'), 'a'), stderr=subprocess.STDOUT)
            if need_mb:
                got = tclib.wait_for(lambda: tclib.mem_available_mb() >= need_mb, int(cfg['TC_MEM_WAIT']), 3)
                if not got:
                    raise tclib.NotRun(f'memory: {tclib.mem_available_mb()} MB available, {need_mb} MB needed '
                                       f'after {cfg["TC_MEM_WAIT"]} s')
            problems = tclib.resource_problems(need_mb, cfg['TC_WORK'], int(cfg['TC_DISK_LIMIT']))
            if problems:
                raise tclib.NotRun('; '.join(problems))
            yield idx
        finally:
            self.pool.release(fd)   # the memory holder ends by itself once no place is busy

    def pc(self, case, name, fw, boot, disk, extra='-', memory_mb=None):
        pc = tcpc.PC(self.box, name, fw, boot, disk, extra, memory_mb or int(self.cfg['TC_PC_MEMORY_MB']))
        pc.factor = float(self.cfg['TC_DEADLINE_FACTOR'])
        pc.note = lambda msg: self.say(case, msg)
        if fw == 'bios':   # SeaBIOS reads the kernel and the start-up image through the slow BIOS disk calls
            pc.factor *= 2
        return Pc(self, case, pc)

    def disk(self, name, kind, grubenv=None):
        """A throwaway disk; "tc-new" is the stick layout on the PC's disk after its first start (primed once)."""
        if kind == 'tc-new':
            with self.prime_lock:
                if not os.path.exists(os.path.join(self.work, 'disks', 'base-tc-new.qcow2')):
                    self.box.disk('base-tc-new', 'tcdisk-new')
                    p = tcpc.PC(self.box, 'prime', 'uefi', 'disk', 'base-tc-new', '-',
                                int(self.cfg['TC_PC_MEMORY_MB']))
                    p.note = lambda msg: self.say('prime', msg)
                    p.start()
                    try:
                        if not p.wait(marker('disk_menu_written'), 420):
                            raise RuntimeError("the primed disk did not write its own menu in 420 s")
                        p.wait(marker('shell'), 120)
                        with contextlib.suppress(RuntimeError):
                            p.sh('sync', 30)
                    finally:
                        p.off()
            kind = 'overlay:base-tc-new'
        elif kind == 'tc-staged':
            # an older install that already had a good start with the staged unit (staged_ok=1): only then does a newer
            # stick's menu offer "Update the installed thin client from this stick" (P296, 19 December 2026)
            self.box.disk(name, 'tc-p296')
            p = tcpc.PC(self.box, f'{name}-prime', 'uefi', 'disk', name, '-', int(self.cfg['TC_PC_MEMORY_MB']))
            p.factor = float(self.cfg['TC_DEADLINE_FACTOR'])
            p.note = lambda msg: self.say(f'{name}-prime', msg)
            p.start()
            try:
                if not p.wait(marker('slot_good'), 420):
                    raise RuntimeError('the older install did not mark its slot good in 420 s')
            finally:
                p.off()
            subprocess.run(['rm', '-f', os.path.join(self.work, 'run', f'{name}-prime-vars.fd')])
            return 'primed'
        return self.box.disk(name, kind, grubenv)

    # ---------------------------------------------------------------- running cases
    def run_case(self, name):
        fn, need = CASES[name]
        t0 = time.monotonic()
        status = None
        try:
            if fn is None:
                raise tclib.NotRun('unknown case')
            if need == 'external':
                fn(self)
            elif need == 'big':   # a PC with 8 GB (the desks PC): its memory plus the margin, the holder grows it
                with self.place(name, int(self.cfg.get('TC_DESKWIN_MEMORY_MB', 8192)) +
                                int(self.cfg['TC_MEM_MARGIN_MB'])):
                    fn(self, name)
            else:
                with self.place(name, need):
                    fn(self, name) if fn.__code__.co_argcount > 1 else fn(self)
            status = 'done'
        except tclib.NotRun as exc:
            self.result(name, NOT_RUN, str(exc))
            status = NOT_RUN
        except Exception as exc:   # the harness itself: a person looks, it is not the product failing
            self.result(name, LOOK, f'harness error: {exc}')
            with open(os.path.join(self.work, f'{name}.trace'), 'w') as f:
                f.write(traceback.format_exc())
            status = 'error'
        self.drop_disks(name)
        secs = round(time.monotonic() - t0)
        self.timings.append((name, secs, status))
        self.say(name, f'took {secs} s')

    def drop_disks(self, name):
        """A case's own throwaway disks go as soon as it ends (not at the end of the round): a written stick or an
        install takes gigabytes, and the round must stay under the machine's disk limit. The primed disk the other
        cases are made over (base-tc-new) stays. TC_KEEP_DISKS=1 keeps them all."""
        if self.cfg.get('TC_KEEP_DISKS') == '1':
            return []
        disks = os.path.join(self.work, 'disks')
        gone = []
        for f in sorted(os.listdir(disks)) if os.path.isdir(disks) else []:
            if f.startswith(f'{name}-') or f == f'stick-{name}.qcow2' or f.startswith(f'stick-{name}-'):
                with contextlib.suppress(OSError):
                    os.unlink(os.path.join(disks, f))
                    gone.append(f)
        return gone

    def run_cases(self, names, parallel=None):
        parallel = parallel or int(self.cfg['TC_PLACES'])
        self.box.up()
        t0 = time.monotonic()
        try:
            self.say('run', f'{self.version}: {", ".join(names)} ({parallel} at a time); work {self.work}')
            pc_cases = [n for n in names if CASES.get(n, (None, 0))[1] != 'external']
            ext_cases = [n for n in names if n not in pc_cases]
            with concurrent.futures.ThreadPoolExecutor(parallel) as ex:
                list(ex.map(self.run_case, pc_cases))
            for n in ext_cases:
                self.run_case(n)
        finally:
            self.box.down()
            if self.cfg.get('TC_KEEP_DISKS') != '1':
                subprocess.run(['rm', '-rf', os.path.join(self.work, 'disks')])
        self.release_unchanged()
        total = round(time.monotonic() - t0)
        self.say('run', 'times: ' + ', '.join(f'{n} {s} s' for n, s, _ in self.timings) + f'; total {total} s')
        return total


    def release_unchanged(self):
        """Build once: the release folder this test folder was made from still holds exactly the tested set
        (release_scan.py compare). Only for a folder made by tc-round.sh build (release-dir, tested.sha256)."""
        rel = os.path.join(self.version_dir, 'release-dir')
        sums = os.path.join(self.version_dir, 'tested.sha256')
        if not (os.path.isfile(rel) and os.path.isfile(sums)):
            return None
        with open(rel) as fh:
            folder = fh.read().strip()
        p = subprocess.run([sys.executable, '-I', os.path.join(MODULE, 'release_scan.py'), 'compare', folder, sums],
                           capture_output=True, text=True)
        out = tclib.one_line(p.stdout + p.stderr)[:300]
        self.result('release-unchanged', PASS if p.returncode == 0 else FAIL,
                    f'{folder}: ' + (out or f'exit {p.returncode}'))
        return p.returncode == 0


class Pc:
    """A case's virtual PC: tcpc.PC with the case's name on every line, and its disk made through the run."""

    def __init__(self, run, case, pc):
        self.run, self.case, self.pc = run, case, pc

    OWN = ('run', 'case', 'pc', 'kind', 'extra_kind')

    def __getattr__(self, k):
        return getattr(self.pc, k)

    def __setattr__(self, k, v):
        # a setting meant for the PC (addon, heads, cpus, memory_mb, factor) goes to the PC: set on this wrapper it
        # was never seen by start() (addon-off powered on with the add-on on)
        if k in self.OWN:
            object.__setattr__(self, k, v)
        else:
            setattr(self.pc, k, v)

    def say(self, msg):
        self.run.say(self.case, msg)

    def make_disks(self, grubenv=None):
        if self.pc.disk != '-':
            self.run.disk(self.pc.disk, self.kind, grubenv)
        if self.pc.extra != '-':
            self.run.disk(self.pc.extra, self.extra_kind)


def _pc(run, case, fw, boot, disk_kind, extra_kind='-', grubenv=None):
    p = run.pc(case, case, fw, boot, f'{case}-disk' if disk_kind != '-' else '-',
               f'{case}-extra' if extra_kind != '-' else '-')
    p.kind, p.extra_kind = disk_kind, extra_kind
    p.make_disks(grubenv)
    return p


def open_menu(p, one_line=0):
    """Before power-on: the firmware variables that open our menu (UEFI); BIOS: Space from SeaBIOS's start line."""
    if p.fw == 'uefi':
        p.set_fw_vars(tclib.menu_vars(one_line))
    p.start()
    if p.fw == 'bios':
        got = p.press_from_marker('spc', until=r'Image check|' + marker('menu_opens') + '|' + marker('kiosk'))
        p.say(f'Space from the firmware line: {got}')


MENU_LINE_KEYS = ('THIN', 'THIN_STICK', 'THIN_INSTALLED', 'CHECK', 'INSTALL_LINE', 'ERASE', 'UPDATE', 'RESET_HERE',
                  'RESET_INSTALLED', 'REMOVE_TC', 'MAKESTICK', 'WINDOWS')


def line_number(text, want, known):
    """The line number of want in our menu (a digit picks that line), from a screen reading: each copy of the reading
    (as shown, and two-level) after its "Started from" line; a read line counts only when it is near one of the known
    menu lines (OCR noise such as a stray "Kk)" is dropped)."""
    import difflib
    pieces = re.split(r'(?im)^\s*started from:.*$', text)
    readings = []
    for piece in (pieces[1:] or [text]):
        items = []
        for line in piece.splitlines():
            f = tclib.fold(line)
            if not f:
                continue
            best = max(known, key=lambda k: difflib.SequenceMatcher(None, f, tclib.fold(k)).ratio())
            if difflib.SequenceMatcher(None, f, tclib.fold(best)).ratio() >= 0.75:
                items.append(best)
        if want in items:
            readings.append(items)
    # the fullest reading counts: a copy that dropped a line (a half-read "Thin client (fron this si") would put the
    # wanted line one higher, and the digit would pick its neighbour ("Check this PC" in place of "Update ...")
    return max(readings, key=len).index(want) + 1 if readings else None


def answer_prompts(p, label, deadline, answers=None, every=5.0):
    """Answer the install and erase prompts as they appear (screen reading), until the stick-out, Done or Not done
    screen or the deadline. answers: {prompt: text} overrides (eraseabort). Returns the last state seen."""
    seen, last, end = {}, 'none', time.monotonic() + deadline
    i = 0
    while time.monotonic() < end:
        i += 1
        t = p.read_screen(f'{label}{i}').lower()
        for name, pat, word in PROMPTS:
            n = len(re.findall(pat, t, re.M))
            if n > seen.get(name, 0):
                seen[name] = n
                last = name
                word = (answers or {}).get((name, n), word)
                if word:
                    p.say(f'prompt {name}: typed {word}')
                    p.type(word)
                break
        if last in ('takeout', 'done', 'notdone'):
            # "Take the stick out" follows both "Done." and "Not done (see above).": the same screen says which
            if last == 'takeout':
                last = ('notdone' if re.search(r'not done', t) else
                        'done' if re.search(r'^\W*(\[thin client\]\s*)?done\.', t, re.M) else 'takeout')
            return last
        time.sleep(every)
    return last


# ---------------------------------------------------------------------------------------------------- the cases
def q1_stick_start(run, case='q1-stick-start'):
    """Q1: the stick on a blank UEFI PC: "verified VERSION" on the console, the first-start page on the screen."""
    p = _pc(run, case, 'uefi', 'stick', 'blank')
    p.start()
    try:
        v = p.wait(marker('verified') + re.escape(run.version), 240)
        fs = v and p.wait(marker('first_start'), 180)
        k = fs and p.wait(marker('kiosk'), 120)
        nomenu = not p.console.find(marker('menu_opens'), p.mark)
        add = p.console.find(marker('addon'), p.mark) if run.addon else True
        screen = bool(k) and p.wait_screen(SCREEN['first_start'][0], 120, 'first-start')
        detail = (f"console: {'verified ' + run.version if v else 'no verified line in 240 s'}; "
                  f"{('test add-on loaded' if add else 'NO test add-on line') if run.addon else 'no add-on in this version'}; "
                  f"{'first-start page started' if fs else 'no first-start line'}; "
                  f"{'kiosk started' if k else 'no kiosk'}; {'no menu' if nomenu else 'menu opened'}; "
                  f"screen: {'first-start page read' if screen else 'first-start page not read'} "
                  f"(shots/{case}-first-start.png)")
        run.result(case, tclib.judge(bool(v and fs and k and nomenu and add), screen), detail)
    finally:
        p.off()


def addon_off(run, case='addon-off'):
    """Build once, the other side: the same test stick with the add-on taken off (the release files and the
    test-signed list only). The production-keyed image must refuse the test key's list and start nothing: the key
    line, the stick's stop line, no test shell."""
    if not run.addon:
        raise tclib.NotRun('no test add-on in this version folder (built before build once)')
    p = _pc(run, case, 'uefi', 'stick', 'blank')
    p.addon = 'off'
    p.start()
    try:
        refused = p.wait(marker('refused_key'), 240)
        stop = refused and p.wait(marker('neither'), 120)
        time.sleep(20 * p.factor)   # a test shell would be up by now if anything had started
        shell = p.console.find(marker('shell'), p.mark)
        add = p.console.find(marker('addon'), p.mark)
        run.result(case, PASS if refused and stop and not shell and not add else FAIL,
                   f"add-on {p.addon_report or '?'}; console: "
                   f"{'refused the test-signed list' if refused else 'no refusal line in 240 s'}; "
                   f"{'stopped' if stop else 'no stop line'}; {'TEST SHELL STARTED' if shell else 'no test shell'}"
                   f"{'; ADD-ON LOADED' if add else ''}")
    finally:
        p.off()


def menu(run, case):
    """A start-up menu case: UEFI opened by firmware variables written while the PC is off (the loader's one line
    for 3 s, then our menu); BIOS by Space from SeaBIOS's start line. Console decides, the screen is checked."""
    name = case[len('menu-'):] if case.startswith('menu-') else case
    t = run.texts
    fw, boot, disk, extra, plus, minus = menu_case(name, t)
    p = _pc(run, case, fw, boot, disk, 'newstick' if extra == 'newstick' else '-')
    head = t['HEAD_STICK'] if boot == 'stick' else t['HEAD_DISK']
    open_menu(p, one_line=3)
    try:
        if fw == 'uefi':
            one = p.wait(re.escape(head), 120)
            run.result(f'{case} one line', PASS if one else FAIL,
                       head if one else f"console lacks '{head}' in 120 s")
        opened = p.wait(marker('menu_opens'), 180)
        screen_ok, report = False, []
        if opened and p.wait_screen(head, 120, 'menu'):
            screen_ok, report = p.screen_check('menu', plus, minus, shoot=False)
        how = 'firmware variables (no key)' if fw == 'uefi' else 'Space from the firmware line'
        detail = (f"console: {'our menu opened' if opened else 'our menu did not open in 180 s'} ({how}); "
                  f"screen: {'all lines as agreed' if screen_ok else '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'menu not read'} "
                  f"(shots/{case}-menu.png)")
        run.result(case, tclib.judge(bool(opened), screen_ok), detail)
    finally:
        p.off()


def q2_menu_uefi(run, case='q2-menu-uefi'):
    """Q2: the loader's one line, then our menu, UEFI, from the stick on a blank PC."""
    _menu_as(run, case, 'stick-blank')


def _menu_as(run, case, name):
    t = run.texts
    fw, boot, disk, extra, plus, minus = menu_case(name, t)
    p = _pc(run, case, fw, boot, disk)
    head = t['HEAD_STICK'] if boot == 'stick' else t['HEAD_DISK']
    open_menu(p, one_line=3)
    try:
        one = p.wait(re.escape(head), 120)
        opened = p.wait(marker('menu_opens'), 180)
        screen_ok, report = False, []
        if opened and p.wait_screen(head, 120, 'menu'):
            screen_ok, report = p.screen_check('menu', plus, minus, shoot=False)
        detail = (f"console: one line {'shown' if one else 'not seen'}, our menu {'opened' if opened else 'not opened'}"
                  f" (firmware variables, no key); screen: "
                  f"{'all lines as agreed' if screen_ok else '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'menu not read'}"
                  f" (shots/{case}-menu.png)")
        run.result(case, tclib.judge(bool(one and opened), screen_ok), detail)
    finally:
        p.off()


def nokey(run, case):
    """No key, no variables: what started runs, no menu (stick on a blank PC, or the installed disk)."""
    disk = 'tc-new' if case.endswith('disk') else 'blank'
    p = _pc(run, case, 'uefi', 'disk' if disk == 'tc-new' else 'stick', disk)
    p.start()
    try:
        v = p.wait(marker('verified'), 240)
        k = v and p.wait(marker('kiosk'), 180)
        opened = p.console.find(marker('menu_opens'), p.mark)
        screen = bool(k) and p.wait_screen(SCREEN['first_start'][0], 120, 'started')
        screen_ok = screen and p.screen_check('started', [], [run.texts['HEAD_STICK'], run.texts['MAKESTICK'],
                                                              run.texts['CHECK']], shoot=False)[0]
        run.result(case, tclib.judge(bool(v and k and not opened), screen_ok),
                   f"console: {'verified' if v else 'not verified'}, {'menu opened' if opened else 'no menu'}, "
                   f"{'kiosk started' if k else 'no kiosk'}; screen: "
                   f"{'first-start page, no menu lines' if screen_ok else 'not as expected'} (shots/{case}-started.png)")
    finally:
        p.off()


def q3_nokey_disk(run, case='q3-nokey-disk'):
    nokey(run, case)


def early(run, case):
    """"Make a new stick" with a second (old) stick plugged in at power-on: offered and written."""
    fw = case.rsplit('-', 1)[1]
    boot = case.split('-')[1]
    p = _pc(run, case, fw, boot, 'blank' if boot == 'stick' else 'tc-new', 'oldstick')
    open_menu(p)
    try:
        if not p.wait(marker('menu_opens'), 180) or not p.wait_screen(run.texts['MAKESTICK'], 120, 'menu'):
            run.result(case, FAIL, f'our menu did not open (shots/{case}-menu.png)')
            return
        p.keys(*os.environ.get('MAKE_KEYS', 'end ret').split())
        if p.wait_screen(SCREEN['ms_look'][0], 120, 'start'):
            p.keys('ret')
        if not p.wait_screen(SCREEN['ms_found'][0], 180, 'found'):
            run.result(case, FAIL, f'stick not offered (shots/{case}-found.png)')
            return
        p.type(os.environ.get('MAKE_WORD', 'YES'))
        done = p.wait_screen(SCREEN['ms_done'][0], 1200, 'written')
    finally:
        p.off()
    labels = p.labels(p.extra)
    ok = 'TC_INSTALL' in labels
    run.result(case, tclib.judge(ok, done), f"stick now: {' '.join(labels)}; screen: "
               f"{'done screen read' if done else 'done screen not read'}")


def journal(run, case):
    """The kept journal: two starts, the earlier one readable from TC_DATA."""
    disk = 'tc-new' if case == 'journal-disk' else 'blank'
    p = _pc(run, case, 'uefi', 'disk' if disk == 'tc-new' else 'stick', disk)
    p.start()
    try:
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, 'the PC did not start in 300 s')
            return
        if not p.wait(marker('journal_kept'), 180):
            run.result(case, FAIL, 'the kept journal was not set up in 180 s')
            return
        first = p.sh('findmnt -no SOURCE,SIZE /var/log/journal; journalctl -D /var/log/journal --list-boots '
                     '--no-pager | tail -3', 60)
        p.say('1st: ' + tclib.one_line(first))
        with contextlib.suppress(Exception):
            p.sh('logger -t tcharness "marker before restart"; journalctl --sync; systemctl reboot', 20)
        p.remark()
        if not (p.wait(marker('shell'), 420) and p.wait(marker('journal_kept'), 180)):
            run.result(case, FAIL, 'no second start with the kept journal in 600 s')
            return
        out = p.sh('journalctl -D /var/log/journal --list-boots --no-pager | wc -l; journalctl -D /var/log/journal '
                   '-b -1 -t tcharness --no-pager | tail -1', 60)
        lines = out.splitlines()
        boots = int(re.sub(r'\D', '', lines[0]) or 0) if lines else 0
        ok = boots >= 2 and 'marker before restart' in out
        run.result(case, PASS if ok else FAIL, f'starts kept: {boots}; earlier start '
                   f"{'readable' if ok else 'not readable'}")
    finally:
        p.off()


def _pick(p, want, expect, label):
    """Pick a menu line by its number (read from the screen); check its screen came up, else again (3 times)."""
    for attempt in (1, 2, 3):
        n = line_number(p.read_screen(f'{label}-pick{attempt}'), want,
                        [p.run.texts[k] for k in MENU_LINE_KEYS] + ['Linux'])
        keys = [str(n), 'ret'] if n and n < 10 else ['end', 'up', 'ret']
        p.keys(*keys)
        if p.wait_screen(expect, 30, f'{label}-picked{attempt}'):
            return True
    return False


def update(run, case='update', disk_kind='tc-staged'):
    """Update the installed thin client from the stick (an older install primed with a good start, so the line is
    offered), then the same PC from its own disk runs the new version."""
    p = _pc(run, case, 'uefi', 'stick', disk_kind)
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['UPDATE'], 120, 'menu')):
            run.result(case, FAIL, f'no Update line (shots/{case}-menu.png)')
            return
        _pick(p, run.texts['UPDATE'], SCREEN['updating'][0], 'menu')
        if not p.wait_screen(SCREEN['update_done'][0], 1800, 'done'):
            run.result(case, FAIL, f'no Done screen in 30 min (shots/{case}-done.png)')
            return
        p.remark()
        p.keys('ret')
        p.wait(r'BdsDxe: loading', 120)
    finally:
        p.off()
    p.del_fw_vars()
    p.pc.boot = 'disk'
    p.start()
    try:
        if not p.wait(marker('shell'), 900, count=1):
            run.result(case, FAIL, 'the installed thin client did not start in 15 min')
            return
        def version():
            v = p.sh('cat /run/live/medium/version 2>/dev/null || cat /usr/lib/thinclient/version', 30).splitlines()
            return v[-1].strip() if v else ''
        got, first = version(), ''
        if got != run.version:
            # by design the installed (older) version starts first, seals its vault for the staged update and
            # restarts into it: the PC restarts twice (thinclient-menu, update_installed)
            # The boot line for the new slot is written during that first start, after the add-on was laid on: caught
            # at its restart, the PC is powered off and on, so the add-on is laid on that line too (the test-signed
            # list is refused by the production key without it, as a release must)
            first = f'first start {got}, then '
            if p.wait(r'reboot: Restarting system', 900):
                p.off()
                p.start()
                if p.wait(r'Image check, slot \w: verified ' + re.escape(run.version), 600) and \
                        p.wait(marker('shell'), 300):
                    got = version()
                else:
                    got = f'no start into the new version in 10 min ({p.addon_report})'
            else:
                got = 'no restart into the new version in 15 min'
        run.result(case, PASS if got == run.version else FAIL, f"installed version now: {first}'{got}'")
    finally:
        p.off()


def installfull(run, case='install-full'):
    """Install the thin client next to (stand-in) Windows on a UEFI PC, to the end."""
    p = _pc(run, case, 'uefi', 'stick', 'win')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, 'no Install line')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        last = answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    labels = p.labels()
    run.result(case, PASS if last == 'done' and 'TC_DATA' in labels else FAIL,
               f"last screen: {last}; disk now: {' '.join(labels)}")


DESKWIN_SHELL = ('cat /proc/cmdline; echo "addon=$(cat /run/thinclient-test-addon 2>/dev/null)"; '
                 'echo "kvm=$([ -e /dev/kvm ] && echo yes || echo no)"; echo "mem_mb=$(free -m | awk \'/^Mem:/{print $2}\')"; '
                 'echo "cpus=$(nproc)"; '   # the mode as thinclient-host-mode.service decided it at this start
                 'echo "mode=$(cat /run/thinclient/host/mode.json 2>/dev/null | tr -d \'\\n\')"; '
                 'thinclient-host is-host && echo host=yes || echo host=no; thinclient-host report 2>&1 | head -30')
# What the PC sees now, after the start settled, against what thinclient-host-mode.service saw early in the start: the
# disk named by tc_data=, the cores and the connected monitors (a "native" mode is explained by which of them differs)
DESKWIN_DIAG = ('echo "--- now"; ls -l /dev/disk/by-uuid/ 2>&1 | tail -n +2; '
                'python3 -c "import sys; sys.path.insert(0, \'/usr/local/lib/thinclient\'); import tchost; '
                'line = tchost.cmdline(); found = tchost.outputs(); '
                'print(\'desktop_disk_now=\' + tchost.desktop_disk(line)); '
                'print(\'cores_now=%d threads_now=%d\' % (tchost.cpu_cores(), tchost.threads())); '
                'print(\'outputs_now=\' + repr([(o.get(\'name\'), o.get(\'connected\')) for o in found]))" 2>&1; '
                'journalctl -b --no-pager -o short-monotonic -u thinclient-host-mode.service 2>&1 | tail -8; '
                'journalctl -b --no-pager -o short-monotonic -u systemd-udev-settle.service -u systemd-udev-trigger.service '
                '2>&1 | tail -4')

# The desks start only once the PC itself is set up (its own enrolment and approval; tchost.host_ready). A virtual PC
# has no company server, so the case stands in for that, in memory only: the enrolment and approval flags go and the
# "joined at this start" file is written. Then the host screen takes monitor 1 and the desks start from the checked
# copy of the system in memory (next to Windows).
DESKWIN_SETUP = ('rm -f /run/thinclient/enrol-needed /run/thinclient/approval-needed; '
                 'echo stand-in > /run/thinclient/tailnet-ip; echo stand-in done')
DESKWIN_STATE = ('thinclient-host report 2>&1 | grep -E "^(desk [0-9]|this PC set up)"; '
                 'systemctl is-active thinclient-desk@1.service thinclient-desk@2.service thinclient-host-screen.service '
                 '2>&1 | tr "\\n" " "; echo; echo "qemu=$(pgrep -c -f qemu-system || true)"; '
                 # next to Windows: the desks' system in memory, as the host's own mount namespace sees it
                 'echo "system: $(findmnt -n -o FSTYPE,SIZE /run/thinclient/host/system 2>/dev/null || echo not mounted)'
                 ' $(ls /run/thinclient/host/system 2>/dev/null | tr "\\n" " ")"')
DESKWIN_UP_S = 480
# When the desks do not come up: can this virtual PC run a VM of its own at all (a third level of virtualisation)? The
# desks' own kernel, started for 45 s with KVM and then without it (software only), prints its first lines on a serial
# file: lines with KVM show the desks could start here; none with KVM and some without show the third level is the
# limit, not the thin client.
DESKWIN_NESTED = ('for a in kvm tcg; do rm -f /tmp/tcn-$a.log; timeout 45 qemu-system-x86_64 -machine q35,accel=$a '
                  '$([ $a = kvm ] && echo -cpu host) -m 512 -nodefaults -no-user-config -display none '
                  '-serial file:/tmp/tcn-$a.log -kernel /run/thinclient/host/system/vmlinuz '
                  '-append "console=ttyS0 earlyprintk=serial,ttyS0 panic=1" -no-reboot >/dev/null 2>&1; '
                  'echo "--- third level, $a: $(wc -c < /tmp/tcn-$a.log 2>/dev/null || echo 0) bytes in 45 s"; '
                  'head -c 400 /tmp/tcn-$a.log 2>/dev/null; echo; done')


def desks_up(p, case):
    """After the stand-in for the PC's own set-up: wait until both desks say "running" (their first page is up), at
    most DESKWIN_UP_S. Returns (up, last state text)."""
    p.sh(DESKWIN_SETUP, 30)
    end, state = time.monotonic() + DESKWIN_UP_S * p.factor, ''
    while time.monotonic() < end:
        time.sleep(15)
        state = p.sh(DESKWIN_STATE, 60)
        if re.search(r'^desk 1: running', state, re.M) and re.search(r'^desk 2: running', state, re.M):
            return True, state
        if re.search(r'^desk 1: failed', state, re.M) and re.search(r'^desk 2: failed', state, re.M):
            return False, state   # the host gave up on both (its unit's start limit): no use waiting
    return False, state


def _host_check(run, p, case):
    """On a started PC: what it decided about desks (DESKWIN_SHELL, DESKWIN_DIAG); on a host, the stand-in for the
    PC's own set-up, the desks' state and both monitors' shots. Returns (out, up, state); up is None on no host."""
    out = p.sh(DESKWIN_SHELL, 120)
    with contextlib.suppress(RuntimeError):
        out += '\n' + p.sh(DESKWIN_DIAG, 120)
    up, state = None, ''
    if re.search(r'^host=yes', out, re.M):
        t0 = time.monotonic()
        up, state = desks_up(p, case)
        p.shot('desks')                       # the first monitor: desk 1
        with contextlib.suppress(Exception):
            p.shot('desks-2', head=1)         # the second monitor: desk 2
        state += f'\nwaited {round(time.monotonic() - t0)} s'
        out += '\n--- desks after the stand-in for the PC\'s own set-up\n' + state
        if not up:   # what each desk's own console said (a virtual PC's test image keeps it in a file)
            with contextlib.suppress(RuntimeError):
                out += '\n' + p.sh('for n in 1 2; do echo "--- desk $n console"; '
                                   'ls -l /run/thinclient/host/desk$n-console.log 2>&1; '
                                   'tail -c 3000 /run/thinclient/host/desk$n-console.log 2>&1; done; '
                                   'echo "--- desk processes"; for q in $(pgrep -f thinclient-desk-); do '
                                   'ps -o pid,etime,time,pcpu,rss,comm -p $q | tail -1; done; '
                                   'echo "--- kvm"; dmesg 2>/dev/null | grep -i -E "kvm|svm|vmx|nested" | tail -8; '
                                   'journalctl -b --no-pager -u "thinclient-desk@*" 2>&1 | tail -12', 90)
                out += '\n' + p.sh(DESKWIN_NESTED, 200)
    return out, up, state


def _desks_results(run, case, out, up, state):
    """The "CASE desks" and "CASE desks up" result lines from _host_check's output."""
    host = re.search(r'^host=yes', out, re.M)
    why = re.search(r'"reason":\s*"([^"]*)"', out)
    facts = ' '.join(re.findall(r'^(kvm=\S+|mem_mb=\S+|cpus=\S+)', out, re.M))
    run.result(f'{case} desks', PASS if host else FAIL,
               f"{'host: desks run' if host else 'native, no desks'}"
               f"{': ' + why.group(1) if why else ''} ({facts})")
    if up is not None:
        lines = '; '.join(ln.strip() for ln in state.splitlines() if ln.strip())
        # The virtual PC is itself a VM in the build VM, so a desk is a third level of virtualisation. When a VM with
        # KVM prints nothing there while the same kernel without KVM starts, the desks' first page cannot be reached
        # on this machine (measured 20 December 2026; without KVM a desk took about 20 minutes to its service manager,
        # which then gave up): not run here, checked on a real PC.
        third = (not up and re.search(r'third level, kvm: 0 bytes', out)
                 and re.search(r'third level, tcg: [1-9][0-9]* bytes', out))
        run.result(f'{case} desks up', PASS if up else NOT_RUN if third else FAIL,
                   f"{'both desks running' if up else 'desks not running'} after the stand-in for the PC's own "
                   + ("set-up; this virtual PC cannot run a VM with KVM itself (a third level of virtualisation: "
                      "with KVM no output in 45 s, without KVM it starts), so the desks' first page is checked on a "
                      "real PC; " if third else 'set-up: ')
                   + f"{lines[:300]} (shots/{case}-desks.png, shots/{case}-desks-2.png; {case}.txt)")


def desk_windows(run, case='desk-windows'):
    """Desks on a PC with Windows and the thin client (UEFI, Secure Boot, TPM, 8 GB, 4 processors, graphics with two
    outputs): install next to (stand-in) Windows, then start the installed thin client from the PC's own disk
    (systemd-boot; its entries and slots on TC_DATA, the XBOOTLDR partition, where the add-on is laid on too). Checks
    the start (the desktop route, systemd-boot, the add-on), then what the PC decides about desks (thinclient-host:
    host or native, and why). The desks themselves start only on a host."""
    mem = int(run.cfg.get('TC_DESKWIN_MEMORY_MB', 8192))
    p = run.pc(case, case, 'uefi', 'stick', f'{case}-disk', memory_mb=mem)
    p.pc.cpus, p.pc.heads, p.kind, p.extra_kind = 4, 2, 'win', '-'
    p.make_disks()
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, f'no Install line (shots/{case}-menu.png)')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        last = answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    labels = p.labels()
    if last != 'done' or 'TC_DATA' not in labels:
        run.result(case, FAIL, f"install next to Windows: last screen {last}; disk now: {' '.join(labels)}")
        return
    p.del_fw_vars()
    p.pc.boot = 'disk'
    p.start()
    try:
        if not p.wait(marker('shell'), 900, count=1):
            run.result(case, FAIL, f"installed next to Windows ({' '.join(labels)}), but it did not start in 15 min "
                                   f"(add-on: {p.addon_report or '?'})")
            return
        out, up, state = _host_check(run, p, case)
    finally:
        p.off()
    with open(os.path.join(run.work, f'{case}.txt'), 'w') as f:
        f.write(out + '\n')
    started = ('tc_route=desktop' in out and 'tc_loader=sdboot' in out and 'addon=test add-on' in out)
    run.result(case, PASS if started else FAIL,
               f"next to Windows ({' '.join(labels)}): " + ('started from TC_DATA through systemd-boot with the add-on'
                                                             if started else 'start not as expected')
               + f'; {case}.txt')
    _desks_results(run, case, out, up, state)


def hpc_pc(run, case='hpc'):
    """P295's multi-desk PC, built in (TC_HPC_CMD not set): a full-size PC with only the thin client (UEFI, 8 GB
    (TC_DESKWIN_MEMORY_MB), 4 processors, graphics with two outputs), started from its own disk with this version
    installed (the primed disk). Checks that it starts with the add-on, then what it decides about desks (host or
    native, and why) and, on a host, whether both desks come up (as desk-windows: a third level of virtualisation is
    "not run" here, checked on a real PC)."""
    mem = int(run.cfg.get('TC_DESKWIN_MEMORY_MB', 8192))
    p = run.pc(case, case, 'uefi', 'disk', f'{case}-disk', memory_mb=mem)
    p.pc.cpus, p.pc.heads, p.kind, p.extra_kind = 4, 2, 'tc-new', '-'
    p.make_disks()
    p.start()
    out = ''
    try:
        if not p.wait(marker('shell'), 900, count=1):
            run.result(case, FAIL, f"the full-size PC did not start from its own disk in 15 min "
                                   f"(add-on: {p.addon_report or '?'})")
            return
        out, up, state = _host_check(run, p, case)
    finally:
        p.off()
        with open(os.path.join(run.work, f'{case}.txt'), 'w') as f:
            f.write(out + '\n')
    started = 'addon=test add-on' in out
    run.result(case, PASS if started else FAIL,
               ('started from its own disk with the add-on' if started else 'start not as expected') + f'; {case}.txt')
    _desks_results(run, case, out, up, state)


def reset_old(run, case='reset-old'):
    """"Reset the installed thin client" from the stick, on a PC with an older install (TC_OLD_P296_VERSION_DIR, primed
    with a good start): RESET typed, the Done screen, then the PC from its own disk does the reset at its start (its
    log says the company was removed, the reset mark is gone). An older version that does not know the mark gets this
    stick's version first (the Done text then says the PC restarts twice): its restarts are followed here."""
    p = _pc(run, case, 'uefi', 'stick', 'tc-staged')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['RESET_INSTALLED'], 120, 'menu')):
            run.result(case, FAIL, f'no Reset line (shots/{case}-menu.png)')
            return
        _pick(p, run.texts['RESET_INSTALLED'], SCREEN['reset_word'][0], 'menu')
        if not p.wait_screen(SCREEN['reset_word'][0], 60, 'ask'):
            run.result(case, FAIL, f'no RESET question (shots/{case}-ask.png)')
            return
        p.type('RESET')
        if not p.wait_screen(SCREEN['reset_done'][0], 900, 'done'):
            run.result(case, FAIL, f'no Done screen in 15 min (shots/{case}-done.png)')
            return
        done = tclib.one_line(p.read_screen('done-text'))
        twice = 'restarted twice' in done.lower()
    finally:
        p.off()
    p.del_fw_vars()
    p.pc.boot = 'disk'
    p.start()
    try:
        removed = p.wait(r'reset: the company was removed', 900)
        if not removed and twice and p.wait(r'reboot: Restarting system', 60):
            p.off()   # the new version's line, written at that start, gets the add-on (as in the update case)
            p.start()
            removed = p.wait(r'reset: the company was removed', 900)
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, f"the PC did not start after the reset; console: "
                                   f"{'company removed' if removed else 'no reset line'}")
            return
        out = p.sh('cat /run/live/medium/version 2>/dev/null || cat /usr/lib/thinclient/version; '
                   'journalctl -b --no-pager | grep -m2 "reset: "; d=$(mktemp -d); '
                   'mount -o ro "$(python3 -c \'import sys; sys.path.insert(0, "/usr/local/lib/thinclient"); '
                   'import tcown; print(tcown.own_partition("TC_DATA"))\')" "$d" 2>/dev/null && '
                   '{ ls "$d" | grep -E "^reset-" | sed "s/^/TC_DATA: /"; umount "$d"; }', 60)
    finally:
        p.off()
    mark_gone = 'TC_DATA: reset-requested' not in out
    ok = bool(removed) and mark_gone
    run.result(case, PASS if ok else FAIL,
               f"Done screen: {'restarts twice' if twice else 'this start'}; console: "
               f"{'company removed' if removed else 'no reset line'}; reset mark {'gone' if mark_gone else 'STILL THERE'}; "
               f"{tclib.one_line(out)[:200]} (shots/{case}-done.png)")


def bootscreen_windows(run, case='bootscreen-windows'):
    """The 5-second screen next to another system (owner's texts, 20 December 2026): install next to (stand-in) Windows,
    then from the PC's own disk with no firmware variables: systemd-boot's screen shows "Thin client" and "Windows";
    no key starts the thin client without our menu; Down and Enter start Windows (the stand-in's loader: no thin-client
    kernel starts); Enter on "Thin client" starts the thin client without our menu."""
    p = _pc(run, case, 'uefi', 'stick', 'win')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, f'no Install line (shots/{case}-menu.png)')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        last = answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    labels = p.labels()
    if last != 'done' or 'TC_DATA' not in labels:
        run.result(case, FAIL, f"install next to Windows: last screen {last}; disk now: {' '.join(labels)}")
        return
    p.del_fw_vars()
    p.pc.boot = 'disk'
    thin, win = run.texts['THIN'], run.texts['WINDOWS']

    # 0. the first start after the install: the other system's line and the wait are written by the running thin
    # client (thinclient-stick sd_sync), so this start may show no screen; recorded, then the PC starts again
    p.start()
    try:
        first = p.wait(re.escape(win), 120)
        run.result(f'{case} first start', PASS if first else LOOK,
                   'the 5-second screen at the first start after the install' if first else
                   'no 5-second screen at the first start after the install (the Windows line is written by the '
                   'running thin client); the later starts are checked below')
        if not first:
            p.wait(marker('kiosk'), 300)
            time.sleep(20 * p.factor)   # its menu files written
    finally:
        p.off()
    # 1. no key: the screen (read while its 5 s run; systemd-boot draws its entries on the serial console too), then
    # the thin client without our menu
    p.start()
    try:
        seen = p.wait(re.escape(win), 120)
        ok, report = p.screen_check('screen', [thin, win], [run.texts['HEAD_DISK'], run.texts['RESET_HERE']])
        why = '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'Thin client and Windows read'
        run.result(f'{case} screen', tclib.judge(bool(seen), ok),
                   f"console: {'Windows line seen' if seen else 'no Windows line in 120 s'}; screen: {why} "
                   f"(shots/{case}-screen.png)")
        k = p.wait(marker('kiosk'), 300)
        menu_opened = p.console.find(marker('menu_opens'), p.mark)
        run.result(f'{case} no key', PASS if k and not menu_opened else FAIL,
                   f"{'kiosk started' if k else 'no kiosk in 300 s'}; {'OUR MENU OPENED' if menu_opened else 'no menu'}")
    finally:
        p.off()
    # 2. Down and Enter: Windows
    p.start()
    try:
        if p.wait(re.escape(win), 120):
            p.keys('down', 'ret')
            time.sleep(1)
            p.shot('windows-picked')
            linux = p.wait(marker('verified') + '|' + r'Linux version', 90)
            p.shot('windows-after')
            run.result(f'{case} Windows', PASS if not linux else FAIL,
                       ('no thin-client start in 90 s after Down and Enter (the stand-in Windows loader is a '
                        'placeholder file: the firmware cannot start it)' if not linux else
                        'the thin client started after Down and Enter') + f' (shots/{case}-windows-after.png)')
        else:
            run.result(f'{case} Windows', FAIL, 'no Windows line on the console in 120 s')
    finally:
        p.off()
    # 3. Enter on "Thin client"
    p.start()
    try:
        if p.wait(re.escape(win), 120):
            p.keys('ret')
            k = p.wait(marker('kiosk'), 300)
            menu_opened = p.console.find(marker('menu_opens'), p.mark)
            run.result(f'{case} Enter', PASS if k and not menu_opened else FAIL,
                       f"{'kiosk started' if k else 'no kiosk in 300 s'}; "
                       f"{'OUR MENU OPENED' if menu_opened else 'no menu'}")
        else:
            run.result(f'{case} Enter', FAIL, 'no Windows line on the console in 120 s')
    finally:
        p.off()


SNAKEOIL = ('ssl-cert-snake' 'oil')   # ssl-cert's placeholder TLS key and certificate


def no_snakeoil(run, case='no-snakeoil'):
    """No placeholder TLS key in the image: the running system (stick on a blank PC) has neither ssl-cert's
    placeholder key nor its certificate. Only names are listed, never a file's content."""
    p = _pc(run, case, 'uefi', 'stick', 'blank')
    p.start()
    try:
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, 'the PC did not start in 300 s')
            return
        out = p.sh(f'find /etc/ssl -name "{SNAKEOIL}*" 2>/dev/null | sed "s/^/found: /"; echo "end of list"', 60)
    finally:
        p.off()
    found = [ln for ln in out.splitlines() if ln.startswith('found: ')]
    listed = 'end of list' in out
    run.result(case, PASS if listed and not found else FAIL,
               ('none under /etc/ssl' if not found else ', '.join(found)) if listed else 'no answer from the test shell')

def biosinstall(run, case='bios-install-title'):
    p = _pc(run, case, 'bios', 'stick', 'blank')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, 'no Install line')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        up = p.wait_screen('Install the thin client', 120, 'screen')
        ok = up and p.screen_check('screen', ['Install the thin client'], [run.texts['ERASE']], shoot=False)[0]
        run.result(case, PASS if ok else FAIL, f'shots/{case}-screen.png')
    finally:
        p.off()


def eraseheading(run, case='erase-uefi-heading'):
    """A real erase from the stick on a used UEFI disk, then the same PC from its own disk: the loader's one line
    reads "Started from: this PC (installed thin client)" at that first start."""
    p = _pc(run, case, 'uefi', 'stick', 'win')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['ERASE'], 120, 'menu')):
            run.result(case, FAIL, 'no Erase line')
            return
        _pick(p, run.texts['ERASE'], SCREEN['disk_number'][0], 'menu')
        answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    p.del_fw_vars()
    p.set_fw_vars({'LoaderConfigTimeoutOneShot': '3'})   # the one line only; our menu stays closed
    p.pc.boot = 'disk'
    p.start()
    try:
        head = run.texts['HEAD_DISK']
        one = p.wait(r'Started from: ', 180)
        run.result(case, PASS if one and head in one else FAIL, f"first start shows: {(one or 'nothing').strip()}")
    finally:
        p.off()


def eraseabort(run, case='erase-abort'):
    """The second ERASE answered wrongly: "Stopped. Nothing was changed." and the disk keeps what it had."""
    p = _pc(run, case, 'bios', 'stick', 'mbrwin')
    before = p.labels()
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['ERASE'], 120, 'menu')):
            run.result(case, FAIL, 'no Erase line')
            return
        _pick(p, run.texts['ERASE'], SCREEN['disk_number'][0], 'menu')
        answer_prompts(p, 'step', 600, answers={('erase', 2): 'ERASD'})
        stopped = p.wait_screen(SCREEN['stopped'][0], 120, 'stopped')
    finally:
        p.off()
    after = p.labels()
    ok = stopped and before == after
    run.result(case, PASS if ok else FAIL, f"'Stopped' seen: {'yes' if stopped else 'no'}; disk before "
               f"{' '.join(before)} after {' '.join(after)}")


def install_texts(run, case='install-texts'):
    p = _pc(run, case, 'uefi', 'stick', 'win')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, 'no Install line')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        ok, rep = p.screen_check('disks', [SCREEN['has_windows'][0]], ['TC_DATA', '/dev/'])
        run.result('texts install disk list', PASS if ok else FAIL, '; '.join(rep))
        p.type('1')
        if p.wait_screen(SCREEN['data_words'][0], 240, 'plan'):
            ok, rep = p.screen_check('plan', [SCREEN['data_words'][0]], ['TC_DATA', 'TC_INSTALL'], shoot=False)
            run.result('texts install plan', PASS if ok else FAIL, '; '.join(rep))
        else:
            run.result('texts install plan', FAIL, f'plan screen not seen (shots/{case}-plan.png)')
    finally:
        p.off()   # nothing confirmed: nothing written


def erase_bios(run, case='erase-bios'):
    p = _pc(run, case, 'bios', 'stick', 'mbrwin')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['ERASE'], 120, 'menu')):
            run.result(case, FAIL, 'no Erase line')
            return
        _pick(p, run.texts['ERASE'], SCREEN['disk_number'][0], 'menu')
        last = answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    labels = p.labels()
    run.result(case, PASS if 'TC_A' in labels else FAIL, f"last screen: {last}; disk now: {' '.join(labels)}")


GRUBENVS = {'grub-nokey': 'slot=A', 'grub-space': 'slot=A', 'grub-enter': 'slot=A menu_wait=30',
            'grub-other': 'slot=A menu_wait=20 menu_default=other'}


def grub(run, case):
    """An office desktop that still starts through GRUB; its wait and default from grubenv (written while off)."""
    p = _pc(run, case, 'uefi', 'disk', 'desktop-grub', grubenv=GRUBENVS[case])
    t = run.texts
    p.start()
    try:
        if case == 'grub-nokey':
            sh = p.wait(marker('shell'), 300)
            cl = p.sh('cat /proc/cmdline', 30) if sh else ''
            no = not p.console.find(marker('menu_opens'), p.mark)
            ok = 'tc_route=desktop' in cl and 'tc_menu=1' not in cl and bool(no)
            screen = p.screen_check('started', [], [t['HEAD_STICK'], t['MAKESTICK']])[0] if sh else False
            run.result(case, tclib.judge(ok, screen), f'command line: {tclib.one_line(cl)[:160]}')
        elif case == 'grub-enter':
            # a shown wait (menu_wait=30): GRUB's lines are "Thin client" and "Windows"; Enter on "Thin client" starts
            # the thin client without our menu (the 5-second screen, owner's texts of 20 December 2026; replaces
            # P296's "Enter on a shown line opens our menu" for any wait)
            shown = p.wait_screen(t['THIN'], 90, 'grub')
            p.keys('ret')
            k = p.wait(marker('kiosk'), 300)
            menu_opened = p.console.find(marker('menu_opens'), p.mark)
            run.result(case, PASS if shown and k and not menu_opened else FAIL,
                       f"{'Thin client line read' if shown else 'no Thin client line in 90 s'}; "
                       f"{'kiosk started' if k else 'no kiosk in 300 s'}; "
                       f"{'OUR MENU OPENED' if menu_opened else 'no menu'} (shots/{case}-grub.png)")
        elif case == 'grub-space':
            p.say(f"Space from the firmware line: {p.press_from_marker('spc', until=marker('menu_opens'))}")
            opened = p.wait(marker('menu_opens'), 240)
            ok = bool(opened) and p.wait_screen(t['HEAD_DISK'], 120, 'menu') and \
                p.screen_check('menu', [t['HEAD_DISK'], t['THIN'], 'Windows', t['RESET_HERE'], t['MAKESTICK']],
                               [t['HEAD_STICK'], t['ERASE']], shoot=False)[0]
            run.result(case, tclib.judge(bool(opened), ok), f'shots/{case}-menu.png')
        else:   # grub-other: GRUB's highlighted (default) line must be Windows
            hl = ''
            for i in range(1, 30):
                txt = tclib.one_line(p.read_screen(f'grub{i}'))
                if re.search(r'Windows|Thin|Started', txt):
                    hl = txt
                    break
                time.sleep(1)
            seen = re.search(r'.{0,40}Windows.{0,20}', hl)
            run.result(case, PASS if seen else FAIL, f"highlighted: '{(seen.group(0) if seen else hl)[:120]}'")
    finally:
        p.off()


def owndev(run, case):
    """The own-device step: at a normal start it uses the loader's partition ID (result=own)."""
    fw, boot, disk, want = {'own-uefi-stick': ('uefi', 'stick', 'blank', 'sdboot'),
                            'own-uefi-disk': ('uefi', 'disk', 'tc-new', 'sdboot'),
                            'own-bios-stick': ('bios', 'stick', 'blank', 'grub')}[case]
    p = _pc(run, case, fw, boot, disk)
    p.start()
    try:
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, 'the PC did not start in 300 s')
            return
        o = p.sh('cat /run/thinclient-own-device 2>&1', 30)
        ok = re.search(r'^result=own', o, re.M) and re.search(rf'^loader={want}', o, re.M)
        run.result(case, PASS if ok else FAIL, tclib.one_line(o))
    finally:
        p.off()


# ---------------------------------------------------------------------------------------------------- outside cases
def _external(run, case, key, lock_build=False, need_mb=0, wait_s=3600):
    """A case run by a command from the settings (private: it needs the test company, tunnels or a Windows PC).
    Exit 0 PASS, 4 not run, anything else FAIL; it may add its own lines to the results file."""
    cmd = run.cfg.get(key, '')
    if not cmd:
        raise tclib.NotRun(f'{key} is not set')
    problems = tclib.resource_problems(0, run.cfg['TC_WORK'], int(run.cfg['TC_DISK_LIMIT']))
    if problems:
        raise tclib.NotRun('; '.join(problems))
    env = dict(os.environ, TC_VERSION_DIR=run.version_dir, TC_VERSION=run.version, TC_RESULTS_FILE=run.results,
               TC_RUN_WORK=run.work)
    lockfd = None
    try:
        if lock_build:
            run.say(case, 'waiting for the build lock')
            got = tclib.wait_for(lambda: tclib.try_lock(run.cfg['TC_BUILD_LOCK']), wait_s, 10)
            if not got:
                raise tclib.NotRun(f'the build lock was not free in {wait_s} s')
            lockfd = got
            if need_mb and not tclib.wait_for(lambda: tclib.mem_available_mb() >= need_mb, wait_s, 30):
                raise tclib.NotRun(f'memory: {tclib.mem_available_mb()} MB available, {need_mb} MB needed')
        logf = os.path.join(run.work, f'{case}.log')
        with open(logf, 'w') as f:
            rc = subprocess.run(['bash', '-c', cmd], env=env, stdout=f, stderr=subprocess.STDOUT).returncode
        if rc == 4:
            raise tclib.NotRun(f'{key} says it cannot run (log {logf})')
        run.result(case, PASS if rc == 0 else FAIL, f'exit {rc}; log {logf}')
    finally:
        if lockfd is not None:
            os.close(lockfd)


def desk(run):
    """The desk cases: the private case script (TC_DESKCASE) in a chroot of the image (KVM). Under the build lock,
    as in December 2026 (its PCs take the build VM's grown memory)."""
    script = run.cfg.get('TC_DESKCASE', '')
    if not script or not os.path.isfile(script):
        raise tclib.NotRun('TC_DESKCASE is not set or missing')
    run.cfg.setdefault('TC_DESK_CMD', f'bash {os.path.join(HERE, "tc-round.sh")} desk-chroot')
    os.environ['TC_DESKCASE'] = script
    _external(run, 'desk-cases', 'TC_DESK_CMD', lock_build=True)


def hpc(run):
    """P295's multi-desk PC (8 GB): the configured command (TC_HPC_CMD, private) under the build lock (the memory grows
    under it); without one, the built-in full-size PC (hpc_pc) on a virtual-PC place of its size."""
    if not run.cfg.get('TC_HPC_CMD', ''):
        with run.place('hpc', int(run.cfg.get('TC_DESKWIN_MEMORY_MB', 8192)) + int(run.cfg['TC_MEM_MARGIN_MB'])):
            hpc_pc(run)
        return
    _external(run, 'hpc', 'TC_HPC_CMD', lock_build=True, need_mb=int(run.cfg['TC_BIG_PC_MEMORY_MB']),
              wait_s=int(run.cfg['TC_BIG_PC_WAIT']))


def windows(run):
    """The Windows 11 PC with BitLocker (install, BitLocker, remove): the configured command, under the build lock."""
    _external(run, 'windows', 'TC_WINDOWS_CMD', lock_build=True)


# name: (function, memory needed in MB or 'external')
def _need(run_cfg=None):
    return int((run_cfg or {}).get('TC_PC_MEMORY_MB', 2048)) + int((run_cfg or {}).get('TC_MEM_MARGIN_MB', 512))


NEED = _need()
CASES = {
    'q1-stick-start': (q1_stick_start, NEED),
    'q2-menu-uefi': (q2_menu_uefi, NEED),
    'q3-nokey-disk': (q3_nokey_disk, NEED),
    'addon-off': (addon_off, NEED),
    'nokey-stick': (nokey, NEED),
    'nokey-disk': (nokey, NEED),
    **{f'menu-{c}': (menu, NEED) for c in MENU_CASES},
    **{c: (early, NEED) for c in ('early-stick-uefi', 'early-stick-bios', 'early-disk-uefi', 'early-disk-bios')},
    'journal-disk': (journal, NEED),
    'journal-stick': (journal, NEED),
    'update': (update, NEED),
    'install-full': (installfull, NEED),
    'bios-install-title': (biosinstall, NEED),
    'erase-uefi-heading': (eraseheading, NEED),
    'erase-abort': (eraseabort, NEED),
    'install-texts': (install_texts, NEED),
    'erase-bios': (erase_bios, NEED),
    **{c: (grub, NEED) for c in GRUBENVS},
    **{c: (owndev, NEED) for c in ('own-uefi-stick', 'own-uefi-disk', 'own-bios-stick')},
    'desk-windows': (desk_windows, 'big'),
    'reset-old': (reset_old, NEED),
    'bootscreen-windows': (bootscreen_windows, NEED),
    'no-snakeoil': (no_snakeoil, NEED),
    'desk-cases': (desk, 'external'),
    'hpc': (hpc, 'external'),
    'windows': (windows, 'external'),
}
# The names the tier table uses (tiers.json "cases"), as groups of the cases above.
GROUPS = {
    'quick': ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk'],
    'menu': [f'menu-{c}' for c in MENU_CASES] + ['nokey-stick', 'nokey-disk'],
    'early': ['early-stick-uefi', 'early-stick-bios', 'early-disk-uefi', 'early-disk-bios'],
    'journal': ['journal-disk', 'journal-stick'],
    'update': ['update'],
    'installfull': ['install-full'],
    'biosinstall': ['bios-install-title'],
    'eraseheading': ['erase-uefi-heading'],
    'eraseabort': ['erase-abort'],
    'texts': ['install-texts', 'erase-bios'],
    'grub': list(GRUBENVS),
    'owndev': ['own-uefi-stick', 'own-uefi-disk', 'own-bios-stick'],
    'desk': ['desk-cases'],
    'deskwin': ['desk-windows'],
    'hpc': ['hpc'],
    'windows': ['windows'],
    'addonoff': ['addon-off'],
    'resetold': ['reset-old'],
    'bootscreen': ['bootscreen-windows'],
    'snakeoil': ['no-snakeoil'],
}
FULL_ORDER = ['menu', 'early', 'journal', 'update', 'resetold', 'bootscreen', 'snakeoil', 'installfull', 'biosinstall',
              'eraseheading', 'eraseabort', 'texts', 'grub', 'owndev', 'addonoff', 'desk', 'deskwin', 'hpc', 'windows']


def expand(names):
    out = []
    for n in names:
        for c in GROUPS.get(n, [n]):
            if c not in out:
                out.append(c)
    unknown = [c for c in out if c not in CASES]
    if unknown:
        raise SystemExit(f'unknown case: {", ".join(unknown)} (tccases.py list)')
    return out


def quick_cases(base=None, head='HEAD', extra=None):
    """The quick check's cases: Q1-Q3, and Q4: the cases the tier table adds for the files a change touches."""
    names = list(GROUPS['quick'])
    if base:
        import tiers
        d = tiers.decide(tiers.changed_files(base, head, cwd=os.path.join(MODULE, '..', '..')), tiers.load())
        print(f"tier: {d['tier']}; rows: {', '.join(d['rows']) or '-'}", flush=True)
        names += [c for c in d['cases'] if c not in ('q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk', 'full')]
        if d['tier'] in ('full', 'full+release', 'base+full'):
            print('the table asks for the full round: the quick check alone does not clear this change', flush=True)
    names += list(extra or [])
    return expand(names)


def main(argv=None):
    ap = argparse.ArgumentParser(description='thin-client test cases (P303)')
    ap.add_argument('--config')
    sub = ap.add_subparsers(dest='cmd', required=True)
    q = sub.add_parser('quick')
    q.add_argument('version_dir')
    q.add_argument('--base')
    q.add_argument('--head', default='HEAD')
    q.add_argument('--cases', default='')
    f = sub.add_parser('full')
    f.add_argument('version_dir')
    f.add_argument('--skip', default='')
    r = sub.add_parser('run')
    r.add_argument('version_dir')
    r.add_argument('cases', nargs='+')
    sub.add_parser('list')
    a = ap.parse_args(argv)
    if a.cmd == 'list':
        for g, cs in GROUPS.items():
            print(f'{g}: {" ".join(cs)}')
        return 0
    cfg = tclib.load_config(a.config)
    if not cfg.get('TC_QEMU_IMAGE'):
        raise SystemExit('STOP: TC_QEMU_IMAGE is not set (tc-round.sh image)')
    global NEED
    NEED = _need(cfg)
    for k, (fn, need) in list(CASES.items()):
        if need not in ('external', 'big'):
            CASES[k] = (fn, NEED)
    run = Run(cfg, a.version_dir)
    if a.cmd == 'quick':
        names = quick_cases(a.base, a.head, [c for c in a.cases.split(',') if c])
    elif a.cmd == 'full':
        skip = set(expand([c for c in a.skip.split(',') if c]))
        names = [c for c in expand(FULL_ORDER) if c not in skip]
    else:
        names = expand(a.cases)
    run.run_cases(names)
    with open(run.results, encoding='utf-8') as fh:
        counts = tclib.summarise(fh)
    print(f'results {run.results}: ' + ', '.join(f'{k} {v}' for k, v in counts.items()), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
