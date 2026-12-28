"""Every word an administrator reads about a PC's fault, in one place (the events' words are in `events.json`).
NOT YET AGREED with the owner (28 December 2026). The person at the PC reads nothing new. Written with AI assistance (Claude)."""
from erpnext_drive_integrations.fault_logs import rules

MONTHS = ('January February March April May June July August September October November December').split()
PARTS = {'screen': 'The screen', 'desk': 'The Desk', 'editor': 'The editor', 'drive': 'Drive', 'mail': 'Mail', 'chat': 'Chat',
         'documents': 'Documents', 'browser': 'The browser', 'rights': 'Full rights', 'sign_in': 'The sign-in page', 'start': 'The start',
         'update': 'The update', 'network': 'The network', 'node': 'The private network', 'graphics': 'Graphics', 'program': 'The program',
         'unknown': 'A page'}
KINDS = {'screen_frozen': 'Screen froze', 'page_hung': '{part} stopped answering', 'page_crashed': '{part} closed by itself',
         'program_crashed': 'The program closed by itself', 'graphics_crashed': 'Graphics failed',
         'helper_crashed': 'A helper program ended by itself', 'out_of_memory': 'Memory ran out', 'start_failed': 'Did not start',
         'sign_in_failed': 'Sign-in did not work', 'update_failed': 'Update did not work', 'network_drops': 'Network dropped again and again',
         'box_waits': '{part} waited for an answer to a box'}
ON = {'thin': ('thin client', 'thin clients'), 'windows': ('Windows PC', 'Windows PCs')}
GUEST = 'Personal'           # the name of the browser that is not for work; it may become "Guest": change it here only
MODES = {'work': 'Work', 'personal': GUEST, 'none': 'Nobody signed in, or not known'}
SHOW, TITLE, EMPTY = 'Show log', 'Log', 'The log was deleted.'
ONLY = f'{GUEST}: only that it hung is reported.'
MEMORY = '{free} of {total} MB memory free'
AGAIN = '{count} more times'
BY_PC = 'Written by the PC'          # before a technical line
CAPPED, CAPPED_DETAIL = 'Too many reports from {pcs}', 'Last {when}, from {pc}. The rest waits on the PCs.'


def title(kind, part, client, pcs):
    return f"{KINDS[kind].format(part=PARTS[part])} on {pcs} {ON[client][0 if pcs == 1 else 1]}"


def _day(moment):
    return f'{moment.day} {MONTHS[moment.month - 1]}'


def detail(first, last, version, before):
    """"First 28 December 20:37, last 21:10. Version 39b87bb. Just before each time: a second document was opened." The day is named:
    "today" would be wrong tomorrow."""
    times = f'{_day(first)} {first:%H:%M}'
    if (first.date(), f'{first:%H:%M}') != (last.date(), f'{last:%H:%M}'):
        times = f'First {times}, last ' + (f'{last:%H:%M}' if first.date() == last.date() else f'{_day(last)} {last:%H:%M}')
    text = f'{times}. Version {version}.'
    if before:
        happened = ' and '.join(said(code, True) for code in before)
        text += f' Just before each time: {happened}.'
    return text


def capped(client, pc, now):
    return {'title': CAPPED.format(pcs=ON[client][1]), 'detail': CAPPED_DETAIL.format(when=f'{_day(now)} {now:%H:%M}', pc=pc), 'severity': 'warning'}


def said(code, inside=False):
    text = rules.EVENTS[code][0]
    return text[0].lower() + text[1:] if inside else text


def event(entry):
    return said(entry['e']) + (f" ({entry['n']})" if 'n' in entry else '')
