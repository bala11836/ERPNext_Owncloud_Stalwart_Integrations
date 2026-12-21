#!/usr/bin/env python3
"""Run the phone alert watch (P351) in the site's ERP backend container, from the host timer.

  alert_watch_host.py PROJECT SITE

Installed as /opt/cloud-alerts/alert_watch_host.py and run by `deployment/alert-watch.service.example` through
`send_alert.py run` (key `alert-watch-run`) under `timeout 90`. PROJECT is the ERP stack's compose project (the
`com.docker.compose.project` label of its containers): the container asked is that stack's own `backend` service,
never a one-off run or another stack's backend; more than one match is an error. A backend that started, or is not
healthy, less than SETTLE seconds ago (after a reboot, a restart or a deploy) is not judged yet: one line
`starting`, exit 0 (if it stays so, the check's last-run stamp grows old and the P299 watchdog says so). It prints
only the check's word (`ok`, `stuck`, `off`, `paused`), `starting`, or one fixed ERROR line: bench's own output can
name the site, so it never reaches the journal, the inbox or a mail.

Standard library only, Python 3.9 or newer.
"""
import datetime
import os
import re
import subprocess
import sys

SETTLE = 600   # ponytail: seconds a backend must be up before it is judged; a setting if a host needs another
GONE = 900     # a backend missing this long (not a compose recreate) is an error, not `starting`
# Time budget under the unit's `timeout 90`: ps 8 + inspect 8 + exec 70 (bench itself ends at 65, in the container).
INNER = 65
STATE = os.environ.get('STATE_DIRECTORY', '/var/lib/alert-watch')   # systemd's StateDirectory=alert-watch
METHOD = 'erpnext_drive_integrations.mobile_push.alert_watch.check'
WORDS = {'ok', 'stuck', 'off', 'paused'}
PROJECT = re.compile(r'[a-z0-9][a-z0-9_-]*')   # compose project names
SITE = re.compile(r'[A-Za-z0-9][A-Za-z0-9.-]*')
STARTED = re.compile(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)')


def docker(*args, timeout=8):   # a busy host (a build) can take seconds to answer
    return subprocess.run(['docker', *args], capture_output=True, text=True, timeout=timeout)


def uptime():
    with open('/proc/uptime', encoding='ascii') as f:
        return float(f.read().split()[0])


def gone_since(now, state=None, found=False):
    """When the backend was first seen missing (kept in the state directory across runs and reboots); cleared once it
    is back. A file that cannot be written counts as missing just now."""
    path = os.path.join(state or STATE, 'backend-missing-since')
    if found:
        try:
            os.remove(path)
        except OSError:
            pass
        return None
    try:
        with open(path, encoding='ascii') as f:
            return datetime.datetime.fromisoformat(f.read().strip())
    except (OSError, ValueError):
        try:
            with open(path, 'w', encoding='ascii') as f:
                f.write(now.isoformat())
        except OSError:
            pass
        return now


def main(argv, run=docker, host_uptime=uptime, now=None, state=None):
    try:
        return _main(argv, run, host_uptime, now, state)
    except subprocess.TimeoutExpired:
        print('ERROR docker did not answer in time')
        return 1


def _main(argv, run, host_uptime, now, state):
    if len(argv) != 2 or not PROJECT.fullmatch(argv[0]) or not SITE.fullmatch(argv[1]):
        print('ERROR usage: alert_watch_host.py PROJECT SITE')
        return 2
    project, site = argv
    now = now or datetime.datetime.now(datetime.timezone.utc)
    names = run('ps', '--filter', f'label=com.docker.compose.project={project}', '--filter',
                'label=com.docker.compose.service=backend', '--filter', 'label=com.docker.compose.oneoff=False',
                '--format', '{{.Names}}').stdout.split()
    if len(names) > 1:
        print('ERROR more than one ERP backend container in the stack')
        return 1
    if not names:   # booting, or a compose recreate between the old container and the new one
        since = gone_since(now, state)
        if host_uptime() < 2 * SETTLE or (now - since).total_seconds() < GONE:
            print('starting')
            return 0
        print('ERROR no running ERP backend container in the stack')
        return 1
    gone_since(now, state, found=True)
    state = run('inspect', '-f', '{{.State.StartedAt}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}',
                names[0]).stdout.strip()
    started, _, health = state.partition('|')
    match = STARTED.match(started)
    if not match:
        print('ERROR the ERP backend container state could not be read')
        return 1
    since = datetime.datetime.strptime(match.group(1), '%Y-%m-%dT%H:%M:%S').replace(tzinfo=datetime.timezone.utc)
    if health not in ('', 'healthy') or (now - since).total_seconds() < SETTLE:
        print('starting')
        return 0
    result = run('exec', names[0], 'timeout', str(INNER), 'bench', '--site', site, 'execute', METHOD, timeout=INNER + 5)
    lines = result.stdout.strip().splitlines()
    word = re.sub('[^a-z]', '', lines[-1]) if lines else ''
    if result.returncode == 0 and word in WORDS:
        print(word)
        return 0
    print(f'ERROR the phone alert watch could not run (exit {result.returncode})')
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
