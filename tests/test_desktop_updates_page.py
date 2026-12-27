"""The administrators' page for updates of the Windows client (P198, /admin-updates): its Python with the real `admin_phone`,
its files, and its script run in Node with a small stand-in for the browser and the server.

These checks fail if a text differs from the table the owner agreed on 26 December 2026; if "Nothing was changed" is said
before the page knows it; if anybody but an administrator gets more than the refusal; if a name or a version is written as
HTML; if a window or a dialog of the browser is opened; if a person approves something
else than the page showed; or if the page calls anything but its calls. Written with AI
assistance (Claude).
"""
import json
import re
import shutil
import subprocess
import sys
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

from erpnext_drive_integrations.desktop_updates import rules  # noqa: E402

fake = gates.fake
APP = ROOT / 'erpnext_drive_integrations'
SCRIPT = APP / 'public/desktop_updates/admin-updates.js'
JS = SCRIPT.read_text(encoding='utf-8')
HTML = (APP / 'www/admin-updates.html').read_text(encoding='utf-8')

# The table, word for word (owner, 26 December 2026).
OUT = 'All approved. Version 1.4 is out.'
READY = ('Version 1.5 is ready. Code: 7F3K-92QM-4T6P-XW2H. Compare it with the code on the build\'s page on GitHub. If they differ, '
         'do not approve.')
WAITING = 'Open the request on your phone and approve it with your fingerprint.'
APPROVED = 'Version 1.5 is approved. PCs get it at their next check.'
ENDING = 'Approve version 1.4 again before 23 February. After that, PCs stop getting updates.'
NOT_TRUSTED = 'Your phone cannot approve updates yet. Ask an administrator whose phone can.'
ADD = "Add Ravi's phone? Call them first and compare the code on their phone."
PAUSE = 'Pause ERP Desktop on all PCs? People have to stop working in it.'
FAILED = 'It did not work. Nothing was changed. Try again.'
APPROVE = 'Approve on my phone'
FIRST = 'Use your phone to approve updates? It will be the first one that counts.'
SET_UP = 'Your phone can approve updates now. Give this file to the person who builds the setup file.'
NONE = 'No version has been approved yet.'
FILE = 'Add the release file of a finished build.'
WRONG_FILE = 'This is not a release file of ERP Desktop. Nothing was changed.'
ADDED = "Ravi's phone can approve updates now."
REMOVE = "Remove Ravi's phone? It can no longer approve updates."
REMOVED = "Ravi's phone can no longer approve updates."
PAUSED = 'ERP Desktop is paused. PCs stop at their next check.'
END = 'End the pause? Do this only if version 1.4 is safe after all.'
ENDED = 'The pause has ended. PCs start again at their next check.'
LOST = 'No phone on the list can approve any more. Start again with your phone? Every PC then needs a visit with a new setup file.'
CHOOSE = 'Choose file'
ADD_HELPER = 'Add Meena as second administrator?'
REMOVE_ALONE = 'Remove Meena? Every PC needs a visit if your phone is lost.'
PASSED_ON = "Ravi is the owner now. Put Ravi's phone in place of yours? Call Ravi first and compare the code on their phone."
# Owner, 27 December 2026.
HELPER = ("If Priya's phone is lost, Meena and Ravi can put in the new one together. Meena cannot approve updates. "
          'Call Meena first and compare the code on their phone.')
HELPER_ADDED = 'Meena can help now if your phone is lost.'
HELPER_REMOVE = 'Remove Meena? Then only Ravi is left if your phone is lost, and every PC needs a visit.'
HELPER_REMOVED = 'Meena can no longer help if your phone is lost.'
TWO = "Add an administrator's phone first. Updates need two people here."
NEW_PHONE = "Priya has a new phone. Call Priya first and compare the code on their phone. Then approve it. Ravi and Meena must both approve."
ONE_OF_TWO = "You approved Priya's new phone. Ravi has to approve it too."
STOP = "Stop Priya's new phone? The old one stays on the list."
STOPPED = "Priya's new phone for updates was stopped. The old one stays on the list."
VISIT = 'Ravi and a second administrator cannot put in your new phone. Start again with your phone? Every PC then needs a visit with a new setup file.'
OWNER_ONLY = 'Only the owner can change this list.'
# Agreed for other pages, used here where the table has no word.
REASON = 'Reason (5 to 1,000 characters)'
WHY = 'Write why, in at least 5 characters.'
OFFLINE = 'No connection. Look on your phone to see if it was saved. This page looks again by itself.'
NOT_ADMIN = 'Only the admin can do this.'
SIGN_IN = 'You signed in a long time ago. Sign in again to go on.'
NO_PHONES = 'No phone counts for updates yet. The owner adds the first one.'


class ThePage(unittest.TestCase):
    def context(self, user, roles=()):
        from erpnext_drive_integrations.www import admin_updates
        self.assertEqual(admin_updates.no_cache, 1)
        headers, self.flags = {}, types.SimpleNamespace(redirect_location=None)
        context = types.SimpleNamespace(refusal=None, csrf_token=None, http_status_code=None)
        with mock.patch.object(fake, 'session', types.SimpleNamespace(user=user)), \
                mock.patch.object(fake, 'local', types.SimpleNamespace(response_headers=headers, flags=self.flags)), \
                mock.patch.object(fake, 'get_roles', create=True, side_effect=lambda user=None: list(roles)), \
                mock.patch.object(fake, 'Redirect', type('Redirect', (Exception,), {}), create=True) as self.redirect, \
                mock.patch.object(fake, 'sessions', types.SimpleNamespace(get_csrf_token=lambda: 'csrf-1'), create=True):
            try:
                return admin_updates.get_context(context)
            finally:
                self.assertEqual(headers, {'Content-Security-Policy': "frame-ancestors 'self'"})

    def test_a_guest_goes_to_sign_in_and_comes_back(self):
        with self.assertRaises(Exception) as raised:
            self.context('Guest')
        self.assertIs(type(raised.exception), self.redirect)
        self.assertEqual(self.flags.redirect_location, '/login?redirect-to=%2Fadmin-updates')

    def test_anybody_but_an_administrator_gets_the_refusal_and_no_token(self):
        for user, roles in (('hr@example.com', ['HR Manager']), ('w@example.com', []), ('Administrator', ['System Manager'])):
            context = self.context(user, roles)
            self.assertEqual((context.refusal, context.http_status_code, context.csrf_token), (NOT_ADMIN, 403, None), user)

    def test_an_administrator_gets_the_page(self):
        context = self.context('admin@example.com', ['System Manager'])
        self.assertEqual((context.refusal, context.csrf_token, context.no_cache), (None, 'csrf-1', 1))


class TheFiles(unittest.TestCase):
    def test_the_refused_get_no_script(self):
        refused = re.sub(r'\{% if refusal %\}(.*?)\{% else %\}.*?\{% endif %\}', r'\1',
                         re.sub(r'\{% if not refusal %\}.*?\{% endif %\}', '', HTML, flags=re.S), flags=re.S)
        for word in ('{%', 'admin-updates.js', 'csrf', 'ac-main'):
            self.assertNotIn(word, refused)
        self.assertEqual(re.findall(r'\{\{(?!.*?\|e \}\}).*?\}\}', HTML), [], 'everything is escaped')

    def test_no_window_no_dialog_no_html_nothing_kept(self):
        for word in ('window.open', 'alert(', 'confirm(', 'prompt(', 'showModal', '_blank', 'innerHTML', 'outerHTML', 'insertAdjacentHTML',
                     'document.write', 'DOMParser', 'srcdoc', 'eval(', 'new Function', 'localStorage', 'sessionStorage', 'indexedDB',
                     'document.cookie', 'console.', 'postMessage'):
            self.assertNotIn(word, JS + HTML, word)
        self.assertEqual(re.findall(r'(?:https?:)?//[\w-]+\.\w+[^\s\'"]*', JS + HTML), [], 'nothing from another place')

    def test_only_its_calls_and_only_the_windows_product(self):
        found = re.findall(r"(?:UPDATES \+ |CHANGES \+ |method: |look\(|simple\()'(\w+)'", JS)
        self.assertEqual(set(found), {'overview', 'first_phones', 'add_release', 'start_release', 'start_phones', 'restart_phones',
                                      'start_owner_phone', 'stop_owner_phone',
                                      'change_cancel', 'change_status'})
        self.assertEqual(re.findall(r"PRODUCT = '(\w+)'", JS), ['windows'])
        self.assertNotIn('ERP Desktop', JS + HTML, 'the name comes from the setting')


# The browser as far as the script uses it. Setting HTML, opening a window and the browser's dialogs do not exist here, so using
# one of them fails.
HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const [script, given] = process.argv.slice(1);
const {answers, steps} = JSON.parse(given);
class Text { constructor(text) { this.text = String(text); } get textContent() { return this.text; } }
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.value = ''; this.files = []; }
  click() { if (this.type === 'file') pickers.push(this); }     // the browser's own window to choose a file: a step answers it
  append(...all) { this.children.push(...all.map((c) => (typeof c === 'string' ? new Text(c) : c))); }
  replaceChildren(...all) { this.children = []; this.append(...all); }
  get textContent() { return this.children.map((c) => c.textContent).join(''); }
  set textContent(text) { this.children = [new Text(text)]; }
  focus() {}
  * all() { for (const c of this.children) if (c instanceof Node) { yield c; yield* c.all(); } }
}
let current = null;
function signed(method, args) {
  if (method !== 'start_release') {
    const by = Object.fromEntries(current.phones.map((p) => [p.role, p.code])), code = (user) => current.others.filter((p) => p.user === user)[0].code;
    let first = 'Phones that approve updates of x', at = {...by};
    if (method === 'restart_phones') at = {owner: current.you.phone};
    if (method === 'start_owner_phone') { at.owner = current.owner.code; first = 'New phone of the owner, counts after 24 hours'; }
    if (method === 'stop_owner_phone') { at.owner = current.new_owner_phone.code; first = "Stop the owner's new phone"; }
    for (const role in at) if (at[role] === args.remove) delete at[role];
    if (args.add) at.admin = code(args.add);
    if (args.helper) at.helper = code(args.helper);
    if (args.owner) at.owner = current.owner.code;
    return [first, 'Channel stable', ...[['owner', 'Owner'], ['admin', 'Administrator'], ['helper', 'Second administrator, signs no updates']]
      .filter(([role]) => at[role]).map(([role, said]) => said + ' ' + at[role]), 'List 0'].join('\n');
  }
  const build = [current.out, ...current.releases].filter((r) => r && r.version === args.version)[0];
  return ['x ' + args.version, 'Code ' + build.code, 'Channel stable', 'Pause: ' + (args.paused ? 'every version' : 'none'), 'List 0'].join('\n');
}
let now = Date.parse('2027-02-10T06:00:00Z'), ticker = null;
class Clock extends Date { static now() { return now; } }
const calls = [], pickers = [], main = new Node('main'), note = new Node('div');
const all = (test) => [...main.all()].filter(test);
const context = {
  document: {createElement: (t) => new Node(t), querySelector: () => ({content: 'csrf-1'}), addEventListener() {},
    getElementById: (id) => ({'ac-main': main, 'ac-say': note})[id] || all((n) => n.id === id)[0]},
  window: {scrollTo() {}}, Date: Clock, AbortSignal: {timeout: () => null}, URLSearchParams, setInterval: (fn) => { ticker = fn; },
  fetch: async (url, options) => {
    const method = url.split('?')[0].split('.').pop();
    calls.push({method, http: options.method || 'GET', token: options.headers['X-Frappe-CSRF-Token'] || null,
      args: options.body ? JSON.parse(options.body) : Object.fromEntries(new URLSearchParams(url.split('?')[1]))});
    const queue = answers[method], answer = queue.length > 1 ? queue.shift() : queue[0];
    if (method === 'overview' && answer.releases) current = answer;
    // The server's own words of what will be signed, unless a test says that it answers with something else.
    if (answer.change && answer.value === undefined) answer.value = signed(method, calls[calls.length - 1].args);
    if (answer === 'down') throw new TypeError('no connection');
    if (answer === 'broken') return {status: 500, json: async () => ({exc_type: 'x'})};
    return {status: answer.code || answer.status ? answer.status || 417 : 200, json: async () => (answer.code || answer.status ? {code: answer.code,
      _server_messages: answer.says && JSON.stringify([JSON.stringify({message: answer.says})])} : {message: answer})};
  }};
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(setImmediate); };
(async () => {
  vm.runInNewContext(fs.readFileSync(script, 'utf8'), context);
  await settle();
  const seen = [];
  const look = () => seen.push({say: note.textContent, texts: all((x) => x.tag === 'p').map((x) => x.textContent), all: main.textContent,
    buttons: all((x) => ['button', 'a'].includes(x.tag)).map((x) => x.textContent), qr: all((x) => x.tag === 'img').map((x) => x.src),
    links: all((x) => x.tag === 'a').map((x) => [x.href, x.download || null]), unsaved: context.window.cloudUnsaved()});
  look();
  for (const [what, a, b] of steps) {
    if (what === 'press') {
      const at = all((x) => x.tag === 'button' && x.textContent === a)[b || 0];
      if (!at) throw new Error('no button ' + a);
      if (at.onclick) at.onclick();
      else all((x) => x.tag === 'form' && [...x.all()].includes(at))[0].onsubmit({preventDefault() {}});
    }
    if (what === 'file') {      // {size, text} of what the person chose, or null: closed without a file
      const field = pickers.pop();
      if (!field) throw new Error('no file was asked for');
      field.files = a ? [{size: a.size === undefined ? Buffer.byteLength(a.text) : a.size, text: async () => { if (a.text === undefined) throw new Error('x'); return a.text; }}] : [];
      field.onchange();
    }
    if (what === 'type') all((x) => x.tag === 'textarea')[b || 0].value = a;
    if (what === 'wait') for (let s = 0; s < a; s++) { now += 1000; ticker(); await settle(); }
    await settle();
    look();
  }
  process.stdout.write(JSON.stringify({seen, calls}), () => process.exit(0));
})().catch((e) => { process.stderr.write(String(e.stack)); process.exit(1); });
"""

V14 = {'version': '1.4', 'code': 'AAAA-BBBB-CCCC-DDDD', 'engine': 'x', 'creation': 'x', 'known': True}
V15 = dict(V14, version='1.5', code='7F3K-92QM-4T6P-XW2H')
RAVI = {'user': 'ravi@example.com', 'name': 'Ravi', 'code': '1111-2222-3333-4444'}
NOW = {'version': '1.4', 'code': V14['code'], 'issued': '2026-12-25T06:00:00Z', 'expires': '2027-02-23T06:00:00Z', 'paused': False, 'paused_below': None,
       'too_old_after': None, 'approved_on': 'x', 'phone_removed': False, 'over': False, 'ending': False}
STARTED = {'change': 'ID-1', 'qr': '<svg onload="x()"></svg>', 'state': 'waiting', 'because': None, 'expires_in_s': 300}


NAMES = {'P1': 'Priya', 'P7': 'Meena', RAVI['code']: 'Ravi'}
ROLES = ('owner', 'admin', 'helper')
OWNER = {'you': {'owner': True, 'phone': 'P1'}}


def view(out=None, releases=(V14,), others=(), phones=('P1',), **more):
    return {'product': 'windows', 'name': 'ERP Desktop', 'releases': list(releases), 'out': dict(NOW, **out) if out is not None else None,
            'you': {'owner': False, 'phone': 'P1'}, 'lost': False, 'owner_phone': 'counts', 'owner': {'name': 'Priya', 'code': None},
            'new_owner_phone': None, 'admin_needed': False, 'test_site': False,
            'phones': [{'code': code, 'role': role, 'name': NAMES.get(code), 'user': code} for role, code in zip(ROLES, phones) if code], 'others': list(others), 'config': {'product': 'x'}, 'pcs': [], **more}


def state(name, because=None):
    return dict(STARTED, state=name, because=because)


IS_OUT = view({})
IS_READY = view({}, [V14, V15])
NEW_OUT = view({'version': '1.5', 'issued': '2027-02-10T06:01:00Z'}, [V14, V15])
PAUSED_14 = view({'paused': True, 'issued': 'later'})
WITH_RAVI = view({}, phones=('P1', RAVI['code']), **OWNER)
BUILD_FILE = json.dumps({'v': 1, 'version': '1.5'})
GO = [('type', 'a new version'), ('press', APPROVE)]


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheScript(unittest.TestCase):
    def run_page(self, steps, *overview, **answers):
        answers = {'overview': list(overview), 'start_release': [STARTED], 'start_phones': [STARTED], 'restart_phones': [STARTED],
                   'start_owner_phone': [STARTED], 'stop_owner_phone': [STARTED],
                   'first_phones': [{'trusted_phones': {}, 'code': None}], 'add_release': [{'version': '1.5', 'state': 'added'}],
                   'computer_change_status': [state('waiting')], 'computer_change_cancel': [state('cancelled', 'cancelled')], **answers}
        done = subprocess.run(['node', '-e', HARNESS, str(SCRIPT), json.dumps({'answers': answers, 'steps': steps})],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:1500])
        out = json.loads(done.stdout)
        self.calls = out['calls']
        return out['seen']

    def last(self, steps, *overview, **answers):
        return self.run_page(steps, *overview, **answers)[-1]

    def is_failed(self, seen):
        self.assertEqual((seen['all'], seen['buttons'], seen['say']), (FAILED + 'Try againClose', ['Try again', 'Close'], ''))

    def is_out(self, seen):
        self.assertEqual((seen['texts'], seen['buttons'][:2], seen['say']), ([OUT, FILE], ['Pause', CHOOSE], ''))
        self.assertTrue(seen['all'].startswith(OUT + 'Pause' + FILE + CHOOSE))

    # ---------- the table ----------
    def test_nothing_new(self):
        self.is_out(self.last([], IS_OUT))
        self.assertEqual(self.calls, [{'method': 'overview', 'http': 'GET', 'token': None, 'args': {'product': 'windows'}}])

    def test_a_new_version_waiting_and_approved(self):
        seen = self.run_page(GO + [('wait', 4), ('press', 'Close')], IS_READY, NEW_OUT, computer_change_status=[state('done', 'saved')])
        self.assertEqual((seen[0]['all'], seen[0]['buttons']), (READY + REASON + APPROVE + 'Pause' + FILE + CHOOSE, [APPROVE, 'Pause', CHOOSE]))
        self.assertEqual((seen[2]['texts'][0], seen[2]['buttons'], len(seen[2]['qr'])), (WAITING, ['Cancel'], 1))
        self.assertTrue(seen[2]['qr'][0].startswith('data:image/svg+xml,%3Csvg'))
        self.assertIn('Time left: 5:00', seen[2]['all'])
        self.assertEqual((seen[3]['all'], seen[3]['buttons']), (APPROVED + 'Close', ['Close']))
        self.assertEqual(seen[4]['all'], 'All approved. Version 1.5 is out.Pause' + FILE + CHOOSE)
        self.assertEqual(self.calls[1], {'method': 'start_release', 'http': 'POST', 'token': 'csrf-1',
                                         'args': {'product': 'windows', 'version': '1.5', 'reason': 'a new version'}})

    def test_the_highest_version_this_server_can_approve_is_offered(self):
        v110, strange = dict(V15, version='1.10'), dict(V15, version='2.0', known=False)
        for releases, first in (((V14, V15, v110, strange), 'Version 1.10 is ready.'), ((V14, dict(V14, version='1.3')), OUT), ((strange,), OUT),
                                ((dict(V14, version='1.4.0'),), OUT)):
            self.assertTrue(self.last([], view({}, releases))['all'].startswith(first), first)
        self.assertTrue(self.last([], view(None, [V15]))['all'].startswith(READY))

    def test_a_file_with_a_high_number_hides_nothing(self):
        high = dict(V15, version='99999.0', code='0000-0000-0000-0000')
        said = lambda v: READY.replace('1.5', v['version']).replace(V15['code'], v['code'])
        seen = self.last([], view({}, [V14, V15, high]))
        self.assertEqual((seen['texts'], seen['buttons']), ([said(high), READY, FILE], [APPROVE, APPROVE, 'Pause', CHOOSE]))
        seen = self.last([('type', 'the real one', 1), ('press', APPROVE, 1)], view({}, [high, V15]))
        self.assertEqual((seen['texts'][0], self.calls[-1]['args']['version']), (WAITING, '1.5'))
        # nor that the version which is out needs a phone again
        for more in ({'over': True}, {'phone_removed': True}):
            self.assertIn(said(V14), self.last([], view(more, [V14, high]))['texts'])

    def test_an_approval_about_to_end(self):
        seen = self.last(GO, view({'ending': True, 'too_old_after': '2027-03-01'}))
        self.assertEqual(self.calls[-1]['args'], {'product': 'windows', 'version': '1.4', 'paused': 0, 'too_old_after': '2027-03-01', 'reason': 'a new version'})
        self.assertEqual(seen['texts'][0], WAITING)
        seen = self.last([], view({'ending': True}))
        self.assertEqual((seen['all'], seen['buttons']), (ENDING + REASON + APPROVE + 'Pause' + FILE + CHOOSE, [APPROVE, 'Pause', CHOOSE]))
        both = self.last([('type', 'a new version', 1), ('press', APPROVE, 1)], view({'ending': True}, [V14, V15]))
        self.assertEqual((both['texts'][0], self.calls[-1]['args']['version']), (WAITING, '1.4'))

    def test_an_approval_the_pcs_refuse_now_is_asked_for_like_a_new_one(self):
        for why in ('over', 'phone_removed'):
            seen = self.last([], view({why: True}))
            self.assertEqual(seen['all'], READY.replace('1.5', '1.4').replace(V15['code'], V14['code']) + REASON + APPROVE + 'Pause' + FILE + CHOOSE)

    def test_this_phone_does_not_count(self):
        seen = self.run_page(GO + [('press', 'Close')], IS_READY, start_release=[{'code': 'phone_not_trusted', 'says': 'x'}])
        self.assertEqual((seen[2]['all'], seen[2]['buttons'], seen[2]['say']), (NOT_TRUSTED + 'Close', ['Close'], ''))
        self.assertTrue(seen[3]['all'].startswith(READY))

    def test_a_phone_is_added(self):
        before = view({}, others=[RAVI], **OWNER)
        seen = self.run_page([('press', "Add Ravi's phone?"), ('type', 'she asked me'), ('press', APPROVE), ('wait', 4), ('press', 'Close')], before, WITH_RAVI,
                             computer_change_status=[state('done')])
        self.assertEqual(seen[0]['buttons'], ['Pause', CHOOSE, "Add Ravi's phone?"], "the owner's own phone cannot be removed")
        self.assertEqual((seen[1]['texts'], seen[1]['buttons']), ([ADD, RAVI['code']], [APPROVE, 'Cancel']))
        self.assertEqual(self.calls[1]['args'], {'product': 'windows', 'add': 'ravi@example.com', 'reason': 'she asked me'})
        self.assertEqual((seen[4]['all'], seen[4]['buttons']), (ADDED + 'Close', ['Close']))
        self.is_out(seen[5])
        self.assertEqual(seen[5]['buttons'][2:], [], 'an administrator only makes room for another one')
        self.is_out(self.last([('press', "Add Ravi's phone?"), ('press', 'Cancel')], before, IS_OUT))
        self.assertEqual({call['method'] for call in self.calls}, {'overview'}, 'Cancel asks for nothing')

    def test_the_administrator_is_never_only_removed(self):
        """The PCs take no list without an administrator after one with."""
        for page in (WITH_RAVI, view({}, phones=('P1', '9999-X'), **OWNER), view({}, phones=('P1', RAVI['code'], 'P7'), **OWNER)):
            self.assertFalse([b for b in self.last([], page)['buttons'] if b.startswith('Remove') and 'phone' in b])

    def test_an_administrator_takes_the_place_of_the_one_before(self):
        meena = {'user': 'meena@example.com', 'name': 'Meena', 'code': 'P7'}
        before, after = view({}, others=[meena], phones=('P1', RAVI['code']), **OWNER), view({}, phones=('P1', 'P7'), **OWNER)
        go = [('press', "Add Meena's phone?"), ('type', 'he moves on'), ('press', APPROVE)]
        seen = self.run_page(go + [('wait', 4)], before, after, computer_change_status=[state('done')])
        both = ADD.replace('Ravi', 'Meena') + ' ' + REMOVE
        self.assertEqual((seen[1]['texts'], self.calls[1]['args']['add']), ([both, 'P7'], 'meena@example.com'))
        self.assertEqual(seen[4]['all'], ADDED.replace('Ravi', 'Meena') + ' ' + REMOVED + 'Close')
        # the same person with a new phone: one sentence
        own = view({}, others=[dict(RAVI, user=RAVI['code'], code='NEW-1')], phones=('P1', RAVI['code']), **OWNER)
        self.assertEqual(self.last([('press', "Add Ravi's phone?")], own)['texts'], [ADD, 'NEW-1'])
        # the one before is still on it, or the owner is not the same: not what the page said
        for wrong in ('Owner P1\nAdministrator P7\nSecond administrator, signs no updates ' + RAVI['code'], 'Owner P1'):
            self.is_failed(self.last(go, before, start_phones=[dict(STARTED, value='x\nChannel stable\n' + wrong)]))

    def test_only_the_owner_gets_the_buttons_of_the_list(self):
        names = lambda **more: [b for b in self.last([], view({}, others=[RAVI], phones=('P1', 'P7'), **more))['buttons'] if 'phone' in b or 'second' in b]
        self.assertEqual(names(**OWNER), ["Add Ravi's phone?", 'Add Ravi as second administrator?'])
        self.assertEqual(names(), [])
        self.assertEqual(names(you={'owner': False, 'phone': 'P7'}), [], 'the administrator')
        self.assertEqual(names(you={'owner': True, 'phone': 'NEW'}), [], "the owner's new phone, which does not count yet")
        self.assertEqual(names(test_site=True, **OWNER), [], 'a test site has one phone')

    def test_the_file_for_the_setup_file_names_two_people(self):
        config = {'v': 2, 'owner': 'k'}
        alone = self.last([], view(None, (), others=[RAVI], admin_needed=True, config=config, **OWNER))
        self.assertEqual((alone['texts'][0], 'Download' in alone['all'], "Add Ravi's phone?" in alone['buttons']), (TWO, False, True))
        for more in ({}, {'test_site': True}):
            self.assertIn('Download', self.last([], view(None, (), config=config, **more, **OWNER))['all'])

    def test_two_people_are_needed(self):
        seen = self.last([], view({}, [V14, V15], others=[RAVI], admin_needed=True, **OWNER))
        self.assertEqual((seen['texts'], seen['buttons']), ([TWO, FILE], ['Pause', CHOOSE, "Add Ravi's phone?"]))
        self.assertNotIn(TWO, self.last([], view({}, admin_needed=True, **OWNER))['all'], 'nothing waits for an approval')
        for more in ({'over': True}, {'ending': True}, {'phone_removed': True}):
            self.assertIn(TWO, self.last([], view(more, admin_needed=True, **OWNER))['texts'])
        self.assertEqual(self.last(GO, IS_READY, start_release=[{'code': 'admin_needed', 'says': 'x'}])['texts'], [TWO])

    def test_somebody_else_reads_who_changes_the_list(self):
        self.assertEqual(self.last([], view({}, phones=('P5', 'P1'), you={'owner': False, 'phone': 'P1'}))['texts'], [OUT, FILE, OWNER_ONLY])
        self.assertNotIn(OWNER_ONLY, self.last([], view({}, test_site=True, you={'owner': False, 'phone': 'P5'}))['texts'])
        self.assertEqual(self.last([('press', "Add Ravi's phone?"), ('type', 'she asked'), ('press', APPROVE)], view({}, others=[RAVI], **OWNER),
                                   start_phones=[{'code': 'owner_only', 'says': 'x'}])['texts'], [OWNER_ONLY])

    def test_the_owners_new_phone(self):
        all_three, new = ('P1', RAVI['code'], 'P7'), {'name': 'Priya', 'code': 'NEW-1'}
        lost = lambda you, **more: view({}, phones=all_three, owner_phone='pair', owner=new, you={'owner': False, 'phone': you}, **more)
        one = {'state': 'one', 'code': 'NEW-1', 'by': 'P7', 'missing': RAVI['code'], 'missing_name': 'Ravi'}
        waits = {'state': 'waits', 'code': 'NEW-1', 'counts_from': '2027-02-11T06:00:00Z'}
        seen = self.run_page(GO + [('wait', 4)], lost('P7'), lost('P7', new_owner_phone=one), computer_change_status=[state('done')])
        self.assertEqual((seen[0]['texts'][:2], self.calls[1]['method']), ([NEW_PHONE, 'NEW-1'], 'start_owner_phone'))
        self.assertEqual(seen[3]['texts'][0], ONE_OF_TWO)
        self.assertIn(NEW_PHONE, self.last([], lost(RAVI['code'], new_owner_phone=one))['texts'], 'the other one is asked too')
        self.assertNotIn('new phone', self.last([], lost('NEW-1'))['all'], 'the owner waits for them')
        for you in (RAVI['code'], 'P7', 'NEW-1'):
            seen = self.last([], lost(you, new_owner_phone=waits))
            self.assertRegex(seen['texts'][0], r"^Priya's new phone counts from 11 February at \d\d:\d\d\. Until then it can be stopped\.$")
            self.assertEqual("Stop Priya's new phone?" in seen['buttons'], you != 'NEW-1', you)
        rounded = [self.last([], lost('P7', new_owner_phone=dict(waits, counts_from=at)))['texts'][0] for at in ('2027-02-11T06:00:01Z', '2027-02-11T06:01:00Z')]
        self.assertEqual(rounded[0], rounded[1], 'never a minute too early')
        # what will be signed is something else: the code is not shown
        for wrong in ('Phones that approve updates of x\nOwner NEW-1', 'New phone of the owner, counts after 24 hours\nOwner NEW-2'):
            self.is_failed(self.last(GO, lost('P7'), start_owner_phone=[dict(STARTED, value=wrong)]))

    def test_each_of_the_three_stops_it(self):
        waits = {'state': 'waits', 'code': 'NEW-1', 'counts_from': '2027-02-11T06:00:00Z'}
        go = [('press', "Stop Priya's new phone?"), ('type', 'not Priya'), ('press', APPROVE)]
        for you in ('P1', 'P5', 'P7'):
            page = lambda **more: view({}, others=[RAVI], phones=('P1', 'P5', 'P7'), you={'owner': False, 'phone': you}, **more)
            before = page(new_owner_phone=waits, owner={'name': 'Priya', 'code': 'NEW-1'})
            seen = self.run_page(go + [('wait', 4)], before, page(), computer_change_status=[state('done')])
            self.assertEqual((seen[1]['texts'], seen[1]['buttons']), ([STOP, 'NEW-1'], [APPROVE, 'Cancel']))
            self.assertEqual((seen[-1]['texts'], seen[-1]['buttons'], self.calls[1]['method']), ([STOPPED], ['Close'], 'stop_owner_phone'))
            self.assertFalse([b for b in seen[0]['buttons'] if 'Add' in b], 'nobody changes the list meanwhile')
        # it counted before anybody stopped it: the page does not say that it was stopped
        counted = view({}, phones=('NEW-1', 'P5', 'P7'), you={'owner': False, 'phone': 'P7'})
        self.assertNotIn(STOPPED, self.last(go + [('wait', 320)], before, counted, computer_change_status=[state('expired')])['texts'])
        for wrong in ("New phone of the owner, counts after 24 hours\nOwner NEW-1", "Stop the owner's new phone\nOwner NEW-2"):
            self.is_failed(self.last(go, before, stop_owner_phone=[dict(STARTED, value=wrong)]))

    def test_the_ownership_was_passed_on(self):
        before = view({}, phones=('P1', 'P5'), owner={'name': 'Ravi', 'code': RAVI['code']})
        seen = self.run_page(GO + [('wait', 4)], before, view({}, phones=(RAVI['code'], 'P5')), computer_change_status=[state('done')])
        self.assertEqual((seen[0]['texts'][:2], self.calls[1]['args']['owner']), ([PASSED_ON, RAVI['code']], 1))
        self.assertEqual(seen[3]['texts'], [ADDED])
        # it goes to the present administrator: another one has to come first
        self.assertEqual(self.last(GO, before, start_phones=[{'code': 'admin_needed', 'says': 'x'}])['texts'], [TWO])

    def test_the_owners_phone_is_lost_and_the_two_cannot_help(self):
        lost = view({}, phones=('P8', RAVI['code']), owner_phone='visit', **OWNER)
        seen = self.run_page(GO + [('press', 'Cancel'), ('press', 'Cancel')], lost)
        self.assertEqual((seen[0]['texts'][0], self.calls[1]['method']), (VISIT, 'restart_phones'))
        self.assertNotIn(VISIT, self.last([('press', 'Cancel')], lost)['all'])
        self.assertNotIn(VISIT, self.last([], dict(lost, you={'owner': False, 'phone': RAVI['code']}))['all'])

    def test_no_text_of_the_page_is_a_code(self):
        texts = JS[JS.index('const SAY = {'):JS.index("const main = document.getElementById('ac-main')")]
        said = [quoted for line in texts.split('\n') for quoted in re.findall(r"`[^`]*`|'(?:[^'\\\\]|\\\\.)*'", line.split(' // ')[0]) if not line.strip().startswith('//')]
        self.assertGreater(len(said), 40)
        self.assertEqual([each for each in said if re.search(r'[a-z]_[a-z]', re.sub(r'\$\{[^}]*\}', '', each))], [])

    def test_the_second_administrator_alone_is_taken_off(self):
        alone = view({}, phones=('P1', None, 'P7'), **OWNER)
        seen = self.run_page([('press', 'Remove Meena?')], alone)
        self.assertEqual(seen[1]['texts'], [REMOVE_ALONE, 'P7'])

    def test_the_second_administrator_comes_and_goes(self):
        meena = {'user': 'meena@example.com', 'name': 'Meena', 'code': 'P7'}
        two, three = view({}, others=[meena], phones=('P1', RAVI['code']), **OWNER), view({}, phones=('P1', RAVI['code'], 'P7'), **OWNER)
        done = dict(computer_change_status=[state('done')])
        seen = self.run_page([('press', ADD_HELPER), ('type', 'for the worst'), ('press', APPROVE), ('wait', 4)], two, three, **done)
        self.assertEqual((seen[1]['texts'], self.calls[1]['args']['helper'], seen[4]['texts']),
                         ([HELPER, 'P7'], 'meena@example.com', [HELPER_ADDED]))
        seen = self.run_page([('press', 'Remove Meena?'), ('type', 'she left'), ('press', APPROVE), ('wait', 4)], three, two, **done)
        self.assertEqual((seen[1]['texts'], self.calls[1]['args']['remove'], seen[4]['texts']),
                         ([HELPER_REMOVE, 'P7'], 'P7', [HELPER_REMOVED]))
        # nobody is offered twice, and another one only when the place is free
        priya2 = {'user': RAVI['code'], 'name': 'Ravi', 'code': 'NEW-1'}
        names = lambda page: [b for b in self.last([], page)['buttons'] if b not in ('Pause', CHOOSE)]
        self.assertEqual(names(dict(three, others=[priya2, {'user': 'P7', 'name': 'Meena', 'code': 'NEW-2'}, dict(meena, user='x', name='Asha')])),
                         ["Add Ravi's phone?", "Add Asha's phone?", ADD_HELPER, 'Remove Meena?'])
        # the administrator is not on the list that would be signed any more
        self.is_failed(self.last([('press', ADD_HELPER), ('type', 'for the worst'), ('press', APPROVE)], two, start_phones=[
            dict(STARTED, value='x\nOwner P1\nSecond administrator, signs no updates P7')]))

    def test_a_pause(self):
        paused = PAUSED_14
        seen = self.run_page([('press', 'Pause'), ('type', 'a flaw'), ('press', APPROVE), ('wait', 4)], IS_OUT, paused, computer_change_status=[state('done')])
        self.assertEqual((seen[1]['all'], seen[1]['buttons']), (PAUSE + REASON + APPROVE + 'Cancel', [APPROVE, 'Cancel']))
        self.assertEqual(self.calls[1]['args'], {'product': 'windows', 'version': '1.4', 'paused': 1, 'reason': 'a flaw'})
        self.assertEqual((seen[4]['texts'], seen[4]['buttons']), ([PAUSED, FILE], ['End the pause', CHOOSE]))
        self.is_out(self.last([('press', 'Pause'), ('press', 'Cancel')], IS_OUT))
        self.last(GO, view({'paused': True, 'ending': True}))
        self.assertEqual(self.calls[-1]['args']['paused'], 1, 'approved again it stays paused')
        # also while a new version waits, and it is the version that is out that is paused
        for more in ({}, {'ending': True}, {'over': True}, {'phone_removed': True}):
            self.last([('press', 'Pause'), ('type', 'a flaw'), ('press', APPROVE)], view(more, [V14, V15]))
            self.assertEqual(self.calls[-1]['args'], {'product': 'windows', 'version': '1.4', 'paused': 1, 'reason': 'a flaw'}, more)
        self.assertEqual(self.last([], view({'paused': True}, [V14, V15]))['buttons'], ['End the pause', APPROVE, CHOOSE], 'the fix can be approved')
        self.assertIn('Pause Other name on all PCs?', self.last([('press', 'Pause')], dict(IS_OUT, name='Other name'))['all'])

    def test_the_end_of_a_pause(self):
        paused = view({'paused': True, 'paused_below': '1.3', 'too_old_after': '2027-03-01'})
        go = [('press', 'End the pause'), ('type', 'a false alarm'), ('press', APPROVE)]
        seen = self.run_page(go + [('wait', 4), ('press', 'Close')], paused, view({'issued': 'later'}), computer_change_status=[state('done')])
        self.assertEqual((seen[1]['all'], seen[1]['buttons']), (END + REASON + APPROVE + 'Cancel', [APPROVE, 'Cancel']))
        self.assertEqual(self.calls[1]['args'], {'product': 'windows', 'version': '1.4', 'paused': 0, 'false_alarm': 1, 'too_old_after': '2027-03-01',
                                                 'reason': 'a false alarm'})
        self.assertEqual((seen[4]['all'], seen[4]['buttons']), (ENDED + 'Close', ['Close']))
        self.is_out(seen[5])
        self.assertEqual(self.last(go + [('wait', 320)], paused, view({'issued': 'later'}), computer_change_status=[state('expired')])['texts'], [ENDED])
        self.last([('press', 'End the pause'), ('press', 'Cancel')], paused)
        self.assertEqual({call['method'] for call in self.calls}, {'overview'})

    # ---------- the first day, files and lost phones ----------
    def test_the_first_phone_of_the_owner(self):
        config = {'v': 1, 'product': 'x-y', 'phones': ['A/b+c=']}
        empty, begun = view(None, [], [], [], config=None, **OWNER), view(None, [], [], config=config, **OWNER)
        seen = self.run_page([('press', 'Use my phone')], empty, begun)
        self.assertEqual((seen[0]['all'], seen[0]['buttons']), (FIRST + 'Use my phoneCancel', ['Use my phone', 'Cancel']))
        self.assertEqual(self.calls[1], {'method': 'first_phones', 'http': 'POST', 'token': 'csrf-1', 'args': {'product': 'windows'}})
        self.assertEqual((seen[1]['texts'], seen[1]['buttons']), ([SET_UP, NONE], ['Download', CHOOSE]))
        (address, name), = seen[1]['links']
        head, _comma, body = address.partition(',')
        self.assertEqual((head, name), ('data:application/json;charset=utf-8', 'trusted_phones.json'))
        self.assertEqual(json.loads(urllib.parse.unquote(body)), config)
        self.assertEqual(self.last([('press', 'Cancel')], empty)['all'], NO_PHONES)
        self.assertEqual([call['method'] for call in self.calls], ['overview'])
        self.is_failed(self.last([('press', 'Use my phone')], empty, first_phones=[{'code': 'release_phones', 'says': 'x'}]))
        self.assertEqual(self.last([('press', 'Use my phone')], empty, begun, first_phones=['down'])['texts'], [SET_UP, NONE], 'a lost answer is looked up')
        # another administrator neither begins nor gets the file
        self.assertEqual(self.last([], view(None, [], [], [], config=None))['all'], NO_PHONES)
        self.assertEqual(self.last([], view(None, []))['all'], NONE + CHOOSE)
        # once a build knows the list, the file has been used
        self.assertEqual(self.last([], view(None, [V15], **OWNER))['links'], [])

    def test_a_release_file_is_added(self):
        pick = lambda file: [('press', CHOOSE), ('file', file)]
        empty = view(None, [])
        seen = self.run_page(pick({'text': BUILD_FILE}), empty, view(None, [V15]))
        self.assertEqual(self.calls[1], {'method': 'add_release', 'http': 'POST', 'token': 'csrf-1', 'args': {'product': 'windows', 'release': BUILD_FILE}})
        self.assertTrue(seen[2]['all'].startswith(READY), 'its code is compared before anybody approves it')
        for refused in ('release_invalid', 'release_trial', 'product_invalid'):
            seen = self.last(pick({'text': 'MZ'}), empty, add_release=[{'code': refused, 'says': 'x'}])
            self.assertEqual((seen['all'], seen['buttons'], seen['say']), (WRONG_FILE + CHOOSE, [CHOOSE], ''))
        self.assertTrue(self.last(pick({'text': 'MZ'}) + pick({'text': BUILD_FILE}), empty, view(None, [V15]),
                                  add_release=[{'code': 'release_invalid'}, {'version': '1.5'}])['all'].startswith(READY))
        # too large or unreadable: it is not even sent
        for file in ({'text': ' ' * 4097}, {'size': 2 ** 40}, {'size': 5}):
            self.assertEqual(self.last(pick(file), empty)['texts'], [WRONG_FILE])
            self.assertEqual([call['method'] for call in self.calls], ['overview'])
        self.assertEqual(self.last(pick(None), empty)['texts'], [NONE], 'closed without a file')
        for refused in ('release_phones', 'release_exists', 'limit_reached'):
            self.is_failed(self.last(pick({'text': BUILD_FILE}), empty, add_release=[{'code': refused}]))
        self.assertEqual(self.last(pick({'text': BUILD_FILE}), empty, add_release=[{'code': 'not_allowed', 'says': NOT_ADMIN}])['say'], NOT_ADMIN)
        self.assertTrue(self.last(pick({'text': BUILD_FILE}), empty, view(None, [V15]), add_release=['down'])['all'].startswith(READY))

    def test_every_phone_is_lost(self):
        lost = view({}, phones=('P8', 'P9'), lost=True, owner_phone='visit', **OWNER)
        again = view(None, [], config={'v': 1}, **OWNER)
        seen = self.run_page([('type', 'both are gone'), ('press', APPROVE), ('wait', 4)], lost, again, computer_change_status=[state('done')])
        self.assertEqual((seen[0]['all'], seen[0]['buttons']), (LOST + REASON + APPROVE + 'Cancel', [APPROVE, 'Cancel']))
        self.assertEqual((self.calls[1]['method'], self.calls[1]['args']), ('restart_phones', {'product': 'windows', 'reason': 'both are gone'}))
        self.assertEqual((seen[3]['texts'], seen[3]['buttons']), ([SET_UP, NONE], ['Download', CHOOSE]))
        self.is_out(self.last([('press', 'Cancel')], lost))
        self.assertEqual(self.last([], dict(lost, you={'owner': False, 'phone': 'P1'}))['texts'], [OUT, FILE, OWNER_ONLY])

    def test_only_what_the_page_showed_goes_to_the_phone(self):
        """The text that will be signed is the server's; when it is not about what the person read here, its code is never shown."""
        good = 'x 1.5\nCode ' + V15['code'] + '\nChannel stable\nPause: {}\nList 0'
        for pause in ('none', 'every version older than 1.4'):
            self.assertEqual(self.last(GO, IS_READY, start_release=[dict(STARTED, value=good.format(pause))])['texts'][0], WAITING)
        for wrong in (good.replace(V15['code'], V14['code']), good.replace('x 1.5', 'x 1.4'), good.replace('{}', 'every version'),
                      good.replace('{}', 'every version, and later still every version older than 1.3'), '', None):
            seen = self.last(GO, IS_READY, start_release=[dict(STARTED, value=wrong and wrong.format('none'))])
            self.is_failed(seen)
            self.assertEqual((self.calls[-1]['method'], self.calls[-1]['args'], seen['qr']), ('computer_change_cancel', {'change': 'ID-1'}, []))
        pause = [('press', 'Pause'), ('type', 'a flaw'), ('press', APPROVE)]
        line = 'x 1.4\nCode ' + V14['code'] + '\nChannel stable\nPause: '
        self.is_failed(self.last(pause, IS_OUT, start_release=[dict(STARTED, value=line + 'every version older than 1.4')]))
        self.assertEqual(self.last(pause, IS_OUT, start_release=[dict(STARTED, value=line + 'every version, and later still every version older than 1.3')])['texts'][0], WAITING)
        phones = 'Phones that approve updates of x\nChannel stable\nOwner P1'
        self.is_failed(self.last([('press', "Add Ravi's phone?"), ('type', 'he asked'), ('press', APPROVE)], view({}, others=[RAVI], **OWNER),
                                 start_phones=[dict(STARTED, value=phones + '\nAdministrator 5555')]))
        self.is_failed(self.last([('press', 'Remove Meena?'), ('type', 'she left'), ('press', APPROVE)], view({}, phones=('P1', RAVI['code'], 'P7'), **OWNER),
                                 start_phones=[dict(STARTED, value=phones + '\nAdministrator ' + RAVI['code'] + '\nSecond administrator, signs no updates P7')]))

    def test_the_page_reads_the_servers_own_words(self):
        package = {'url': 'https://updates.example.com/a.zip', 'size': 5, 'sha256': 'ab' * 32}
        for paused, below in ((False, None), (False, '1.4'), (True, None), (True, '1.4')):
            data = {'product': 'x', 'version': '1.5', 'package': package, 'channel': 'stable', 'paused': paused, 'paused_below': below}
            page = view({'version': '1.5', 'code': rules.code(package['sha256']), 'paused': paused, 'ending': True}, [])
            seen = self.last(GO, page, start_release=[dict(STARTED, value=rules.shown_release(data))])
            self.assertEqual(seen['texts'][0], WAITING, (paused, below))

    # ---------- it did not work ----------
    def test_a_refusal_changed_nothing(self):
        for code in ('release_unknown', 'release_older', 'release_phones', 'pause_invalid', 'field_not_possible', 'limit_reached', 'signature_needed',
                     'qr_unavailable', 'in_progress', 'product_off', 'person_invalid', 'nothing_to_change', 'phones_missing'):
            self.is_failed(self.last(GO, IS_READY, start_release=[{'code': code, 'says': 'the server says why'}]))
        seen = self.last(GO + [('press', 'Try again')], IS_READY, start_release=[{'code': 'in_progress'}, STARTED])
        self.assertEqual(seen['texts'][0], WAITING)
        self.assertEqual(self.calls[-1]['args'], self.calls[-2]['args'])
        self.assertTrue(self.last(GO + [('press', 'Close')], IS_READY, start_release=[{'code': 'in_progress'}])['all'].startswith(READY))

    def test_a_lost_start_is_looked_up_before_anything_is_said(self):
        for lost in ('down', 'broken'):
            seen = self.run_page(GO + [('wait', 4), ('wait', 4)], IS_READY, 'down', 'down', IS_READY, start_release=[lost])
            for each in seen[2:4]:
                self.assertEqual((each['say'], each['all']), (OFFLINE, ''))
            self.is_failed(seen[4])

    def test_a_lost_state_is_asked_again(self):
        seen = self.run_page(GO + [('wait', 4), ('wait', 4)], IS_READY, computer_change_status=['down', state('done')])
        self.assertEqual((seen[3]['say'], seen[3]['texts'][0]), (OFFLINE, WAITING))
        self.assertEqual((seen[4]['say'], seen[4]['texts'][0]), ('', APPROVED))

    def test_a_request_that_ended_without_the_phone(self):
        for ended in (state('cancelled', 'not_me'), state('cancelled', 'replaced'), {'code': 'change_unknown'}):
            seen = self.run_page(GO + [('wait', 4)], IS_READY, computer_change_status=[ended])
            self.is_failed(seen[3])
            self.assertEqual([call['method'] for call in self.calls][-2:], ['computer_change_status', 'overview'], 'read again first')

    def test_the_time_is_over_but_the_phone_was_faster(self):
        """An approval of the last second is told as approved, and "nothing was changed" only when it is so."""
        over = [state('expired')]
        seen = self.run_page(GO + [('wait', 312), ('wait', 8)], IS_READY, computer_change_status=over)
        self.assertEqual(seen[3]['texts'][0], WAITING)
        self.is_failed(seen[4])
        self.assertEqual(self.last(GO + [('wait', 320)], IS_READY, NEW_OUT, computer_change_status=over)['texts'][0], APPROVED)
        other = view({'issued': 'by somebody else', 'paused': True}, [V14, V15])
        seen = self.last(GO + [('wait', 320)], IS_READY, other, computer_change_status=over)
        self.assertEqual(seen['texts'][0], PAUSED, 'something was changed: what holds now')
        self.assertNotIn(FAILED, seen['all'])

    def test_cancel(self):
        seen = self.run_page(GO + [('press', 'Cancel')], IS_READY)
        self.assertTrue(seen[3]['all'].startswith(READY))
        self.assertEqual([call['method'] for call in self.calls][-2:], ['computer_change_cancel', 'overview'])
        self.assertEqual(self.last(GO + [('press', 'Cancel')], IS_READY, NEW_OUT, computer_change_cancel=[state('done')])['texts'][0], APPROVED,
                         'the phone was faster')
        self.assertEqual(self.last(GO + [('press', 'Cancel')], IS_READY, computer_change_cancel=['down'])['say'], OFFLINE)

    # ---------- the rest ----------
    def test_who_may_not(self):
        for code, says in (('not_allowed', NOT_ADMIN), ('computer_only', 'x'), ('admin_paused', 'x')):
            seen = self.last([('wait', 60)], {'code': code, 'says': says, 'status': 403})
            self.assertEqual((seen['say'], seen['all'], len(self.calls)), (says, '', 1))
        for refusal in ({'code': 'sign_in_again', 'says': SIGN_IN}, {'status': 401, 'says': SIGN_IN}):
            seen = self.last([], refusal)
            self.assertEqual((seen['say'], seen['buttons']), (SIGN_IN, ['Sign in']))
        self.assertEqual(self.last(GO, IS_READY, start_release=[{'code': 'not_allowed', 'says': NOT_ADMIN}])['say'], NOT_ADMIN)
        self.assertEqual(self.last(GO + [('wait', 4)], IS_READY, computer_change_status=[{'code': 'sign_in_again', 'says': SIGN_IN}])['say'], SIGN_IN)

    def test_no_connection_at_the_start(self):
        seen = self.run_page([('wait', 4)], 'down', IS_OUT)
        self.assertEqual((seen[0]['say'], seen[0]['all']), (OFFLINE, ''))
        self.is_out(seen[1])

    def test_no_phone_counts_yet(self):
        self.assertEqual(self.last([], view(None, [], [RAVI], [], config=None))['all'], NO_PHONES)
        self.assertEqual(self.last([], view(None, []))['all'], NONE + CHOOSE)

    def test_a_reason_is_needed_and_counts_as_unsaved(self):
        seen = self.run_page([('press', APPROVE), ('type', ' abcd '), ('press', APPROVE)], IS_READY)
        self.assertEqual([each['say'] for each in seen], ['', WHY, WHY, WHY])
        self.assertEqual([each['unsaved'] for each in seen], [False, False, True, True])
        self.assertEqual(len(self.calls), 1)
        seen = self.last(GO, IS_READY, start_release=[{'code': 'text_not_allowed', 'says': 'This text has hidden characters.'}])
        self.assertEqual((seen['say'], seen['unsaved']), ('This text has hidden characters.', True), 'what was typed stays')
        self.assertFalse(self.last(GO, IS_READY)['unsaved'])

    def test_names_and_versions_are_only_text(self):
        bad = '<img src=x onerror=y()>'
        seen = self.last([('press', f"Add {bad}'s phone?")], view({}, others=[dict(RAVI, name=bad)], **OWNER))
        self.assertIn(f"Add {bad}'s phone?", seen['texts'][0])
        self.assertEqual(seen['qr'], [])
        self.assertIn(bad, self.last([], view(None, [dict(V15, code=bad)]))['all'])


if __name__ == '__main__':
    unittest.main()
