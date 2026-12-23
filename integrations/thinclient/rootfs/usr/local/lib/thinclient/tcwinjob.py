"""Windows jobs: on a PC where the thin client is installed next to Windows, a job that only Windows can do is done by
restarting once into Windows and back (owner, 21 December 2026: "if you ever have to do install or something in booted
os, can you automate the process like booting into windows, doing what is necessary and rebooting back into TC?", then
"yes" to adding it; 22 December 2026: "in this build. do it now").

How it goes:
  1. The thin client (thinclient-winjob, a timer) finds that the PC needs a job of a kind on the list below, and that
     the PC's Windows side can do that kind (it says so in WINDOWS_READY on TC_DATA, written by its scheduled task).
  2. At a safe moment (nobody signed in, no input for update.windows_job_idle_minutes, nothing being written, not a
     version on trial, not a host for desk VMs), it writes the job note (NOTE) on TC_DATA, sets the firmware's one-time
     start (BootNext) to Windows Boot Manager, and restarts.
  3. In Windows, the existing scheduled task ThinClientBootOrder (boot-guard.ps1, as SYSTEM at every Windows start)
     reads the note, does only that kind (its own fixed list; nothing from the note is run), writes the result back
     into the note, sets Windows' one-time start to the thin client and restarts, only when nobody is signed in to
     Windows.
  4. At its next start the thin client reads the result and writes it to WINDOWS_LOG on TC_DATA, which the support
     report carries.

The kinds (KINDS), those our code has today that need Windows:
  entry-name  the firmware boot entry that Windows manages (made by install-thinclient.ps1 with bcdedit) still has an
              old name; Linux leaves such entries alone (tcfwentry: Windows keeps its own copy of them), so until now it
              kept that name until install.cmd ran again. Windows renames it "Thin Client" (bcdedit /set ...
              description).
  boot-order  the thin client's entry is not first in the firmware's start order. Windows' task puts it first again
              (P305's guard, which every Windows start runs anyway): the job is "start Windows once so the guard runs".
              Every job's Windows run does this too, so entry-name, when both are needed, is the one started.

No loop, ever:
  - one job at a time; only kinds in KINDS, and only those the Windows side lists as ready;
  - a job is tried at most MAX_TRIES times (a try is one restart into Windows): a try fails when Windows wrote no
    result, wrote "failed", or did the job and the need is still there; after the last try the job is given up, its
    line goes to WINDOWS_LOG and the support report is sent at once (the alert);
  - a job given up blocks every job while its kind is still needed; it goes when it is no longer needed;
  - a new job starts only WINDOW_SECONDS after the last job began (its tries included), so at most MAX_TRIES restarts
    into Windows in that time;
  - a note that cannot be read stops every job until it is removed (it is reported; the admin removes it).

Nothing is shown on the screen by the thin client or by Windows' task: a person sees the PC restart, Windows' own
start screen and Windows' own restart, and the thin client again. Written with AI assistance (Claude Code).
"""
import calendar
import json
import re
import secrets
import time

NOTE = 'windows-job.json'               # on TC_DATA: the one job, written by the thin client, its result by Windows
WINDOWS_READY = 'windows-jobs-ready.json'   # on TC_DATA: the kinds the PC's Windows side can do (boot-guard.ps1)
WINDOWS_LOG = 'windows-job.log'         # on TC_DATA: one line per result, try and give-up (the support report)
FORMAT = 1
KINDS = ('entry-name', 'boot-order')    # the fixed list, in the order they are started
MAX_TRIES = 2
WINDOW_SECONDS = 7 * 24 * 3600
STATES = ('waiting', 'done', 'failed', 'gave-up')
ID = re.compile(r'^[0-9a-f]{16}$')
TIME = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
FIELDS = ('format', 'id', 'kind', 'created', 'tries', 'state', 'result', 'finished', 'reported')
RESULT_MAX = 300
LOG_KEEP = 200                          # lines kept in WINDOWS_LOG


class Refused(ValueError):
    """A note or a job that is not on the list, or not in the format."""


def stamp(now):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))


def seconds(text):
    return calendar.timegm(time.strptime(text, '%Y-%m-%dT%H:%M:%SZ'))


def new(kind, now, job_id=None):
    """A new job of kind: its first try, waiting for Windows. An unknown kind is refused."""
    if kind not in KINDS:
        raise Refused(f'kind {kind!r} is not on the list')
    return {'format': FORMAT, 'id': job_id or secrets.token_hex(8), 'kind': kind, 'created': stamp(now), 'tries': 1,
            'state': 'waiting', 'result': '', 'finished': '', 'reported': False}


def parse(text):
    """The note from its text, checked field by field; Refused when anything is not as written here (an unknown kind,
    an unknown state, a try count out of range, a field too many or missing)."""
    try:
        note = json.loads(text)
    except ValueError as exc:
        raise Refused(f'not JSON: {exc}') from None
    if not isinstance(note, dict):
        raise Refused('not an object')
    if set(note) != set(FIELDS):
        raise Refused('fields: ' + ', '.join(sorted(set(note) ^ set(FIELDS))))
    if note['format'] != FORMAT or isinstance(note['format'], bool):
        raise Refused(f"format {note['format']!r}")
    if not isinstance(note['id'], str) or not ID.match(note['id']):
        raise Refused('id')
    if note['kind'] not in KINDS:
        raise Refused(f"kind {note['kind']!r} is not on the list")
    if not isinstance(note['created'], str) or not TIME.match(note['created']):
        raise Refused('created')
    tries = note['tries']
    if isinstance(tries, bool) or not isinstance(tries, int) or not 1 <= tries <= MAX_TRIES:
        raise Refused(f'tries {tries!r}')
    if note['state'] not in STATES:
        raise Refused(f"state {note['state']!r}")
    for key in ('result', 'finished'):
        if not isinstance(note[key], str) or len(note[key]) > RESULT_MAX:
            raise Refused(key)
    if not isinstance(note['reported'], bool):
        raise Refused('reported')
    return dict(note)


def dump(note):
    """The note's text: the fields in their order, ASCII (Windows' PowerShell 5.1 reads it)."""
    parse(json.dumps(note))   # never write what would not be read back
    return json.dumps({key: note[key] for key in FIELDS}, ensure_ascii=True) + '\n'


def ready_kinds(text):
    """The kinds the Windows side said it can do (WINDOWS_READY), kept to KINDS; () when it is missing or damaged."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return ()
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('kinds'), list):
        return ()
    return tuple(kind for kind in KINDS if kind in data['kinds'])


class Plan:
    """What one look decides: the note to write (None: unchanged; DELETE: remove it), lines for WINDOWS_LOG, whether
    to alert (the support report at once), and the kind to start now ('' for none)."""
    DELETE = 'delete'

    def __init__(self):
        self.note, self.lines, self.alert, self.start = None, [], False, ''


def _line(note, what):
    return f"job {note['id']} ({note['kind']}), try {note['tries']} of {MAX_TRIES}: {what}"


def step(note, needed, ready, now, restarting=False):
    """One look, in this start. note: the parsed note, or None; needed: the kinds the PC needs now; ready: the kinds
    the Windows side can do; now: seconds since the epoch; restarting: a restart into Windows is under way in this
    start. Returns a Plan (see the module's note for the rules)."""
    plan = Plan()
    if restarting:
        return plan
    needed = [kind for kind in KINDS if kind in needed]
    current = dict(note) if note else None
    changed = False
    if current and current['state'] == 'waiting':
        # This start came after the restart for it, and Windows wrote nothing back.
        current.update(state='failed', result='no result from Windows (its task did not run, or it is older than this '
                                               'job)', finished=stamp(now), reported=False)
        changed = True
    if current and current['state'] in ('done', 'failed') and not current['reported']:
        plan.lines.append(_line(current, f"{current['state']}: {current['result'] or '(no detail)'}"))
        current['reported'] = True
        changed = True
        if current['state'] == 'failed' and current['tries'] >= MAX_TRIES:
            current['state'] = 'gave-up'
            plan.lines.append(_line(current, 'given up: no more restarts into Windows for it'))
            plan.alert = True
    if current and current['state'] == 'gave-up' and current['kind'] not in needed:
        plan.lines.append(_line(current, 'no longer needed: the given-up job is cleared'))
        plan.note = Plan.DELETE
        return plan
    wanted = [kind for kind in needed if kind in ready]
    if current and current['state'] == 'done' and current['kind'] in needed and current['tries'] >= MAX_TRIES:
        current['state'] = 'gave-up'   # done twice and still needed: no third restart
        plan.lines.append(_line(current, 'still needed after its last try: given up, no more restarts into Windows'))
        plan.alert = True
        changed = True
    if wanted and not (current and current['state'] == 'gave-up'):
        kind = wanted[0]
        recent = current and now - seconds(current['created']) < WINDOW_SECONDS
        if current and recent and current['kind'] == kind and current['tries'] < MAX_TRIES:
            current.update(tries=current['tries'] + 1, state='waiting', result='', finished='', reported=False)
            plan.start, changed = kind, True
        elif not recent:
            current = new(kind, now)
            plan.start, changed = kind, True
        # else: another job began less than WINDOW_SECONDS ago: this one waits for the window to pass
    if changed:
        plan.note = current
    return plan


def needed(efibootmgr_text, partuuids, tcfwentry):
    """The kinds this PC needs now, from `efibootmgr -v`: only for our own entry (the desktop's loader on this disk)
    that Windows manages; none when there is no such entry (a PC set up from Linux, a stick, the stick's layout)."""
    entries = tcfwentry.parse(efibootmgr_text)
    ours = [e for e in entries if e['path'].lower() == tcfwentry.DESKTOP_LOADER.lower() and e['uuid'] in partuuids
            and e['windows']]
    if not ours:
        return []
    out = []
    if any(e['label'] != tcfwentry.BOOT_NAME for e in ours):
        out.append('entry-name')
    order = tcfwentry.boot_order(efibootmgr_text)
    if order and order[0] not in {e['num'] for e in ours}:
        out.append('boot-order')
    return out


def windows_entry(efibootmgr_text, partuuids, tcfwentry, windows_loader):
    """The firmware entry of Windows Boot Manager on this disk (its number), or ''."""
    for entry in tcfwentry.parse(efibootmgr_text):
        if entry['uuid'] in partuuids and entry['path'].lower() == windows_loader.lower():
            return entry['num']
    return ''


def safe(presence, busy, idle_minutes, trial, mode):
    """True only at a safe moment: the job restarts are on (idle_minutes > 0), nobody is signed in (the profile
    service's presence, as for the power-off, P251), no input for idle_minutes, nothing being written (tcpower.busy,
    the build VM included), this start is not a version on trial (its tries are for itself), and the PC runs one desk
    ("native"; never a host for desk VMs). Anything in doubt: False."""
    if not isinstance(idle_minutes, int) or isinstance(idle_minutes, bool) or idle_minutes <= 0:
        return False
    if not isinstance(presence, dict) or presence.get('signed_in') is not False:
        return False
    idle = presence.get('idle_seconds')
    if isinstance(idle, bool) or not isinstance(idle, int) or idle < idle_minutes * 60:
        return False
    return not busy and trial is False and mode == 'native'
