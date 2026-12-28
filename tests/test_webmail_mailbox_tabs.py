"""P369: the mailboxes as tabs of the Desk's row (docs/guides/desk-portal.md): the webmail's rules, run in Node.js, and what is added to its files."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
MAIL = ROOT / 'integrations/mail'
PATCHES = json.loads((MAIL / 'source-patches.json').read_text(encoding='utf-8'))


def node():
    path = shutil.which('node')
    major = path and int(subprocess.run([path, '-p', 'process.versions.node.split(".")[0]'], capture_output=True, text=True).stdout or 0)
    if not path or major < 24:
        raise unittest.SkipTest('Node.js 24 reads TypeScript as it is')
    return path


def run(files, script):
    with tempfile.TemporaryDirectory() as folder:
        for name, text in files.items():
            Path(folder, name).write_text(text, encoding='utf-8')
        Path(folder, 'try.mts').write_text("import assert from 'node:assert/strict';\n" + script, encoding='utf-8')
        done = subprocess.run([node(), str(Path(folder, 'try.mts'))], capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)


def patch(file, words):
    found = [p['to'] for p in PATCHES[file] if words in p['to']]
    assert len(found) == 1, (file, words, len(found))
    return found[0]


class TheRules(unittest.TestCase):
    def test_rules(self):
        run({'tabs.ts': (MAIL / 'overlay/lib/cloud-mailbox-tabs.ts').read_text(encoding='utf-8')}, '''
import { asked, folderFor, isTab, ownerOf, paneTree, rowOf } from './tabs.ts';
const box = (id: string, name: string, more = {}) => ({ id, address: id + '@example.org', name, own: false, group: true, readOnly: false, ...more });
const me = box('m', 'Ravi Kumar', { own: true, group: false }), acc = box('a', 'Accounts'), pro = box('p', 'Projects', { readOnly: true });
const left = box('l', 'Priya Sharma (left)', { group: false, readOnly: true }), open = box('o', 'Anil Verma', { group: false, readOnly: true });
const all = [open, pro, left, acc, me];
// A group mailbox with read rights only is a tab; somebody's own mailbox that is open for another reason is not, nor when the server did not say.
assert.deepEqual(all.filter(isTab).map((b) => b.id), ['p', 'l', 'a', 'm']);
assert.equal(isTab(box('x', '', { group: null, readOnly: true })), false); assert.equal(isTab(box('x', '', { group: null })), true);
const f = (owner: string, role: string, unreadEmails = 0) => owner === 'm' ? { id: role, role, unreadEmails, accountId: 'm' } : { id: owner + ':' + role, role, unreadEmails, accountId: owner, isShared: true };
const folders = [f('m', 'inbox', 4), f('m', 'sent', 9), f('a', 'inbox', 2), f('a', 'sent'), f('p', 'inbox'), f('l', 'inbox', 7), f('o', 'inbox', 5)];
assert.deepEqual(rowOf(all, folders), [{ id: 'm', name: 'Ravi Kumar', unread: 4 }, { id: 'a', name: 'Accounts', unread: 2 }, { id: 'l', name: 'Priya Sharma (left)', unread: 7 }, { id: 'p', name: 'Projects', unread: 0 }]);
assert.deepEqual(rowOf([me, acc, box('b', 'Accounts'), box('c', '')], []).map((r) => r.name), ['Ravi Kumar', 'a@example.org', 'b@example.org', 'c@example.org']);
assert.equal(rowOf([me, ...Array.from({ length: 200 }, (_, i) => box('g' + i, 'n'.repeat(300) + i))], []).length, 100);
assert.equal(rowOf([box('g', 'n'.repeat(300))], [])[0].name.length, 200);
assert.equal(ownerOf(folders[0], all), 'm'); assert.equal(ownerOf(folders[2], all), 'a'); assert.equal(ownerOf(undefined, all), undefined);
assert.equal(folderFor('a', undefined, all, folders), 'a:inbox'); assert.equal(folderFor('a', 'a:sent', all, folders), 'a:sent');
assert.equal(folderFor('a', 'a:gone', all, folders), 'a:inbox'); assert.equal(folderFor('m', undefined, all, folders), 'inbox'); assert.equal(folderFor('zz', undefined, all, folders), undefined);
const word = (more: object) => asked({ kind: 'mailbox', round: 3, id: 'a', ...more }, 2);
assert.deepEqual(word({}), { round: 3, id: 'a' });
for (const wrong of [{ kind: 'room' }, { round: 2 }, { round: 3.5 }, { round: '3' }, { id: 4 }]) assert.equal(word(wrong), null);
assert.equal(asked(null, 0), null);
// The pane.
const build = (list: any[]) => list.map((x) => ({ ...x, children: [] }));
const pane = (shown: any) => paneTree(build, folders as any, shown).map((n: any) => n.id);
assert.deepEqual(pane({ alone: null, apart: [] }), folders.map((x) => x.id));               // outside the Desk: as upstream draws it
assert.deepEqual(pane({ alone: null, apart: ['a', 'l', 'p'] }), ['inbox', 'sent', 'o:inbox']);  // the one open for another reason stays reachable
assert.deepEqual(pane({ alone: 'a', apart: ['a', 'l', 'p'] }), ['a:inbox', 'a:sent']);
assert.ok(paneTree(build, folders as any, { alone: 'a', apart: [] }).every((n: any) => n.isShared));
''')

    def test_the_accounts_are_read_again_when_the_session_changed(self):
        added = patch('lib/jmap/client.ts', 'cloudLook()').rpartition('  async getAccountOwners')[0]
        run({}, '''
class Client { accountId = 'm'; accounts: any = { m: { name: 'm@example.org' } }; session: any = { state: '1' }; intentionallyDisconnected = false; sseWanted = true;
  cloudOwners: any = { m: { type: 'individual', description: 'Ravi Kumar' }, a: { type: 'group', description: 'Accounts' } }; next: any; reads = 0; polls = 0; fail = false;
  async refreshSession() { this.reads++; if (this.fail) throw new Error('no'); this.accounts = this.next; this.session = { state: '2' }; }
  startSecondaryAccountPoll() { this.polls++; }
''' + added + '''}
const c: any = new Client(); let told = 0; c.next = { ...c.accounts, a: { name: 'accounts@example.org', isReadOnly: true } };
c.cloudNote({ sessionState: '2' }); assert.equal(c.reads, 0);     // nobody listens (outside the Desk): as upstream
c.cloudAccountsChanged = () => { told++; };
c.cloudNote({ sessionState: '1' }); c.cloudNote({}); c.cloudNote(null); assert.equal(c.reads, 0);
c.cloudNote({ sessionState: '2' }); c.cloudNote({ sessionState: '2' }); await new Promise((r) => setTimeout(r, 5));
assert.deepEqual([c.reads, told, c.polls], [1, 1, 1]);
assert.deepEqual(c.cloudBoxes()[1], { id: 'a', address: 'accounts@example.org', name: 'Accounts', own: false, group: true, readOnly: true });
c.session = { state: '1' }; c.cloudLooking = false; c.cloudNote({ sessionState: '2' }); assert.equal(c.reads, 1);   // a state is followed once only
await c.cloudLook(); assert.deepEqual([c.reads, told], [2, 1]);   // the same accounts: nothing is told
c.cloudLooking = false; c.fail = true; await c.cloudLook(); assert.equal(told, 1); process.exit(0);
''')


class WhatIsAdded(unittest.TestCase):
    """The words that must stay; that they still fit upstream's files is checked when the webmail is prepared (tools/prepare_mail.py)."""
    PAGE = (MAIL / 'overlay/components/cloud-mailbox-tabs.tsx').read_text(encoding='utf-8')

    def test_only_the_desk_is_heard_and_told(self):
        self.assertIn("e.origin !== DESK || e.source !== window.parent || e.data?.source !== 'cloud-desk'", self.PAGE)
        self.assertIn('window.self === window.top', self.PAGE)
        self.assertEqual(re.findall(r'postMessage\([^;]*, (\w+)\);', self.PAGE), ['DESK'])

    def test_no_words_on_a_screen(self):
        self.assertNotIn('toast', self.PAGE)
        self.assertIn('return null;', self.PAGE)

    def test_the_mail_being_written_keeps_its_sender(self):
        self.assertIn('usePinnedPerSession(composerSessionId, resolveComposeAccountEmail(', patch('components/mail/mail-app.tsx', 'const composerFromEmail'))
        patch('components/mail/mail-app.tsx', 'composeFromAccountEmail={composerFromEmail}')

    def test_the_pane(self):
        patch('components/layout/sidebar.tsx', 'paneTree(buildMailboxTree, mailboxes, cloudShown)')
        patch('app/(main)/[locale]/layout.tsx', '<CloudMailboxTabs />')

    def test_register(self):
        self.assertIn('### WEBMAIL-8', (ROOT / 'docs/upstream-customizations.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
