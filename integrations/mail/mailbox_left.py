"""The mailbox of somebody who has left takes no mail and sends none (owner, 27 December 2026). A part of `mailbox_access.py`.

The business system names who has left (`openings`, the list `left`); here it is done on the mail server, and undone when the name is no longer there:

* **Receiving:** a small script refuses the address at the RCPT command, so the mail is never taken, and the *sending* server tells its own sender. We
  write no reply: no loop between two automatic systems, and nothing to a forged address. Mails already there stay, nothing is redirected.
* **What is said:** `Priya no longer works here.` The successor's address follows only for a colleague who is signed in, or when the sender's server is proved
  to be the sender's (SPF pass): whoever tries addresses under a false name does not collect a new one. First name only.
* **Sending and signing in:** the account loses the permissions, and with them every token, app password and API key of it (Stalwart takes them from the account's).
  Nobody else can send as an address that belongs to this account. The keys are not deleted: a "Left" by mistake loses nothing.
* **The name** gets " (left)" behind it, which our webmail and phone app show for the second mailbox.

Written with AI assistance (Claude).
"""
import re
import unicodedata

SCRIPT = 'p198-left'
STAGE = {'else': f"'{SCRIPT}'", 'match': {}}
NO_STAGE = {'else': 'false', 'match': {}}
OFF = ('authenticate', 'authenticateWithAlias', 'emailSend', 'jmapEmailSubmissionCreate')
LEFT = ' (left)'
ADDRESS = re.compile(r'[a-z0-9][a-z0-9._-]*@[a-z0-9-]+(\.[a-z0-9-]+)*')      # nothing that means something in the script


def _names(value):
    return {k for k, v in value.items() if v} if isinstance(value, dict) else set(value or ())


def is_off(row):
    """Switched off by this program, exactly so: any other right or denial is not ours."""
    rights = row.get('permissions') or {}
    return rights.get('@type') == 'Merge' and not _names(rights.get('enabledPermissions')) and _names(rights.get('disabledPermissions')) == set(OFF)


def called(name):
    """The first name in plain letters, or nothing."""
    plain = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode()
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]*", plain) if len(w) > 1 and w.lower() not in ('dr', 'mr', 'mrs', 'ms', 'prof')]
    return words[0][:40] if words else ''


def sentence(one, successor):
    text = f'{called(one.get("name")) or one["mailbox"]} no longer works here.'
    return f'550 5.1.1 {text} Please write to {successor}.' if successor else f'550 5.1.1 {text}'


def script(entries):
    """`entries`: [(addresses, what the business system said)]."""
    text = 'require ["envelope", "reject", "variables"];\n'
    for addresses, one in sorted(entries, key=lambda e: e[1]['mailbox']):
        listed = ', '.join(f'"{a}", "{a.replace("@", "+*@", 1)}"' for a in sorted(addresses))
        successor = one.get('successor') or ''
        more = f'''  if anyof (not string :is "${{env.authenticated_as}}" "", string :is "${{env.spf.result}}" "pass") {{
    reject "{sentence(one, successor)}";
    stop;
  }}
''' if ADDRESS.fullmatch(successor) else ''
        text += f'''if envelope :matches "to" [{listed}] {{
{more}  reject "{sentence(one, '')}";
  stop;
}}
'''
    return text


def addresses(row, domains):
    """The account's own address and every other name of it, also one that is switched off now."""
    aliases = row.get('aliases') or []
    found = {str(row.get('emailAddress') or '').lower()}
    for alias in aliases.values() if isinstance(aliases, dict) else aliases:
        found.add(f'{alias.get("name")}@{domains.get(alias.get("domainId"))}'.lower())
    return {a for a in found if ADDRESS.fullmatch(a)}


def _account(run, row, off, name=''):
    text = str(row.get('description') or '')
    if off:
        change = {'permissions': {'@type': 'Merge', 'enabledPermissions': {}, 'disabledPermissions': dict.fromkeys(OFF, True)},
                  'description': text if text.endswith(LEFT) else (text or name or row.get('emailAddress') or '') + LEFT}
    else:
        change = {'permissions': {'@type': 'Inherit'}, 'description': text.removesuffix(LEFT) or None}
    run.client.call('x:Account/set', {'update': {row['id']: change}})
    row.update(change)


def _reload(run):
    """The running server takes over the changed script without a restart."""
    run.client.call('x:Action/set', {'create': {'reload': {'@type': 'ReloadSettings'}}})
    run.state['reload'] = False
    run.keep()


def _receiving(run, entries):
    rows = [row for row in run.client.call('x:SieveSystemScript/get', {})['list'] if row['name'] == SCRIPT]
    if not rows and not entries:
        return
    stage = run.client.call('x:MtaStageRcpt/get', {'ids': ['singleton'], 'properties': ['script']})['list'][0]['script']
    if stage not in (NO_STAGE, STAGE):
        raise ValueError('the RCPT stage already runs another script')
    wanted = script(entries)
    same = len(rows) == 1 and rows[0]['isActive'] and rows[0]['contents'].strip() == wanted.strip()
    if same and stage == STAGE and not run.state['reload']:
        return

    def write():
        run.state['reload'] = True      # first: a change the running server has not taken over is tried again
        run.keep()
        if not rows:
            run.client.call('x:SieveSystemScript/set', {'create': {'script': {'name': SCRIPT, 'isActive': True, 'contents': wanted}}})
        elif not same:
            run.client.call('x:SieveSystemScript/set', {'update': {rows[0]['id']: {'isActive': True, 'contents': wanted}}})
        if stage != STAGE:
            run.client.call('x:MtaStageRcpt/set', {'update': {'singleton': {'script': STAGE}}})
        _reload(run)
    run.step(f'addresses that take no mail: {len(entries)}', write)


def apply(run, left):
    """`left`: [{mailbox, mailbox_id, name, successor}], or None: no word about it, and everything stays as it is."""
    if left is None:
        return
    wanted, entries = {}, []
    domains = {row['id']: row['name'] for row in run.client.call('x:Domain/get', {})['list']}
    for one in left:
        row = run.by_id.get(one['mailbox_id'])
        if not row or run.address(row) != one['mailbox'] or run.kinds[row['id']] != 'person':
            run.failed.append(f'refused, no ordinary mailbox: {one["mailbox"]}')
            continue
        wanted[row['id']] = one
        entries.append((addresses(row, domains), one))
    for row in run.rows:
        if row['id'] in wanted and not is_off(row):
            run.step(f'sends nothing any more: {run.address(row)}', lambda: _account(run, row, True, wanted[row['id']]['name']))
        elif row['id'] not in wanted and run.kinds[row['id']] == 'person' and is_off(row):
            run.step(f'sends again: {run.address(row)}', lambda: _account(run, row, False))
    try:
        _receiving(run, [e for e in entries if e[0]])
    except Exception as error:  # noqa: BLE001 - the openings go on; it is tried again in a minute
        run.failed.append(f'addresses that take no mail: {type(error).__name__}: {error}' if isinstance(error, ValueError) else f'addresses that take no mail: {type(error).__name__}')


def close(run):
    """The way back: every address takes mail again. The accounts stay switched off, because an old key would work again."""
    if any(row['name'] == SCRIPT for row in run.client.call('x:SieveSystemScript/get', {})['list']):
        _receiving(run, [])
