#!/usr/bin/env python3
"""Looks at a published update list of the Windows client (`updates.list`) and says whether a step of its chain was signed before the
owner's phone counted: the PCs refuse such a file and every later one (integrations/desktop-client/CONTRACT.md, section 11). Reads the
one file and changes nothing. It checks no signature; the PCs do. Prints numbers and times, no key and no name.

    python tools/check_update_list.py updates.list      exit 0: good, 1: a step was signed too early, 2: not such a file

Written with AI assistance (Claude)."""
import base64
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from erpnext_drive_integrations.desktop_updates import rules  # noqa: E402


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def look(data):
    """(how many steps, since when the last owner's phone counts or None, whether a step came too early)."""
    head, line, _list = data.split(b'\n')
    if head.decode() != rules.HEAD:
        raise ValueError(head)
    steps = [(json.loads(base64.b64decode(link['list'])), link['approval'], link.get('second'), link.get('stop'))
             for link in json.loads(line)['chain']]
    return (len(steps), *rules.chain_moment(steps, now()))


def main(args):
    try:
        steps, since, early = look(Path(args[0]).read_bytes())
    except (IndexError, OSError, ValueError, KeyError, TypeError) as error:
        print(f'not checked: {type(error).__name__}')
        return 2
    print(f'steps: {steps}; the owner\'s phone counts since: {since or "always"}; ' + ('TOO EARLY: the PCs refuse this file' if early else 'good'))
    return int(early)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
