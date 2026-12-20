"""P277 additions of 20 December 2026 (owner: "ALL GOES INTO THIS BUILD. I NEED IT TODAY"), thin clients only:

| Situation | What shows | Choices |
| Alt+Tab, Alt held | A strip in the middle of the screen: the applications' icons and names, most recent first, the chosen one marked | Tab: next; Shift+Tab: back; let go of Alt: switch; Escape: close without switching |
| A quick Alt+Tab | Nothing (no strip) | Swaps the two most recent applications |
| The person's menu | "Desk N · Thin client v1.N" on one line at the top ("Desk N" only with 2 or more desks; the version only when known) | — |

On a PC the computer keeps Alt+Tab and the menu has no such line. The applications in frames (Drive, Mail, Chat,
Documents, the business system, the editor) pass Alt+Tab, Alt+Shift+Tab and the release of Alt to the Desk:
{source:'cloud-desk-keys', type:'app-switch', key:'tab'|'alt-up', back}. The thin client hands the Desk tc_desk and
tc_version the way it hands it the P219 mark: on the start address, "?thinclient=1&tc_desk=2&tc_version=v1.13".
Written with AI assistance.
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
SCRIPT = re.search(r'<script>\{% raw %\}(.*?)\{% endraw %\}</script>', PAGE, re.S).group(1)
SWITCH_MODEL = SCRIPT[SCRIPT.index('/* P277-SWITCH-BEGIN */'):SCRIPT.index('/* P277-SWITCH-END */')]
SWITCH = SCRIPT[SCRIPT.index('/* P277-SWITCH-END */'):SCRIPT.index('/* P236 (owner, 13 December 2026)')]
MARK = SCRIPT[SCRIPT.index('const TC_KEYS='):SCRIPT.index('const apps=JSON.parse(')]


def node(code):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[:1500])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class SwitchModel(unittest.TestCase):
    def run_steps(self, steps):
        code = SWITCH_MODEL + r"""
const m=appSwitchModel(),out=[];m.known(['mail','chat','drive','erpnext','dms']);
for(const [what,...args] of STEPS){const r=m[what](...args);out.push({r:r===undefined?null:r,open:m.open,list:m.list()});}
console.log(JSON.stringify(out));""".replace('STEPS', json.dumps(steps))
        return node(code)

    def test_a_quick_alt_tab_swaps_the_two_most_recent(self):
        out = self.run_steps([['used', 'drive'], ['used', 'mail'], ['step', False, 'mail'], ['done'],
                              ['used', 'drive'], ['step', False, 'drive'], ['done']])
        self.assertEqual(out[1]['list'][:2], ['mail', 'drive'])
        self.assertEqual(out[3]['r'], 'drive')
        self.assertIsNone(out[3]['open'])
        self.assertEqual(out[6]['r'], 'mail')

    def test_tab_steps_on_shift_tab_steps_back_round_the_ends(self):
        out = self.run_steps([['used', 'drive'], ['step', False, 'drive'], ['step', False, 'drive'],
                              ['step', True, 'drive'], ['step', True, 'drive'], ['step', True, 'drive'], ['done']])
        self.assertEqual(out[1]['open']['list'], ['drive', 'mail', 'chat', 'erpnext', 'dms'])
        self.assertEqual([o['open']['at'] for o in out[1:6]], [1, 2, 1, 0, 4])
        self.assertEqual(out[6]['r'], 'dms')

    def test_shift_tab_first_picks_the_least_recent(self):
        out = self.run_steps([['used', 'drive'], ['step', True, 'drive'], ['done']])
        self.assertEqual(out[2]['r'], 'dms')

    def test_from_home_the_first_tab_picks_the_most_recent(self):
        out = self.run_steps([['used', 'chat'], ['step', False, ''], ['done']])
        self.assertEqual(out[2]['r'], 'chat')

    def test_escape_closes_without_switching(self):
        out = self.run_steps([['used', 'drive'], ['step', False, 'drive'], ['cancel'], ['done']])
        self.assertIsNone(out[2]['open'])
        self.assertEqual(out[3]['r'], '')

    def test_a_click_on_an_application_in_the_strip(self):
        out = self.run_steps([['used', 'drive'], ['step', False, 'drive'], ['pick', 3], ['done']])
        self.assertEqual(out[3]['r'], 'erpnext')

    def test_nothing_to_switch_to(self):
        code = SWITCH_MODEL + "const m=appSwitchModel();m.known(['drive']);m.used('drive');" \
                              "console.log(JSON.stringify([m.step(false,'drive'),m.open]));"
        self.assertEqual(node(code), [False, None])

    def test_applications_no_longer_offered_leave_the_list(self):
        out = self.run_steps([['used', 'drive'], ['known', ['drive', 'mail']]])
        self.assertEqual(out[1]['list'], ['drive', 'mail'])


class SwitchGlue(unittest.TestCase):
    def test_thin_clients_only(self):
        self.assertTrue(SWITCH.lstrip('/* P277-SWITCH-END */\n').startswith('if(thinClient){'))
        self.assertLess(SCRIPT.index('const thinClient=(()=>{'), SCRIPT.index('/* P277-SWITCH-BEGIN */'))

    def test_keys_on_the_desk(self):
        self.assertIn("document.addEventListener('keydown',e=>{if(e.key==='Tab'&&e.altKey&&!e.ctrlKey&&!e.metaKey){e.preventDefault();e.stopPropagation();stepSwitch(e.shiftKey);return;}", SWITCH)
        self.assertIn("if(switcher.open&&e.key==='Escape')", SWITCH)
        self.assertIn("document.addEventListener('keyup',e=>{if(switcher.open&&(e.key==='Alt'||!e.altKey)){e.preventDefault();finishSwitch();}},true);", SWITCH)
        # a quick Alt+Tab swaps without the strip flashing up
        self.assertIn('later=setTimeout(paintSwitch,150);', SWITCH)

    def test_keys_from_the_frames_only_from_a_window_inside_the_desks_frames(self):
        self.assertIn("if(d?.source!=='cloud-desk-keys'||d.type!=='app-switch'||(d.key!=='tab'&&d.key!=='alt-up'))return;", SWITCH)
        self.assertIn("const ours=[...frames.values(),...openFileFrames()].map(f=>f.contentWindow);", SWITCH)
        self.assertIn("if(!found)return;if(d.key==='tab')stepSwitch(d.back===true);else if(switcher.open)finishSwitch();", SWITCH)

    def test_the_strip_names_and_icons_as_text_and_copies(self):
        self.assertIn("name.textContent=manifest.get(id)?.name||id;", SWITCH)
        self.assertIn("b.setAttribute('aria-selected',String(i===st.at));", SWITCH)
        self.assertIn('return own.cloneNode(true);', SWITCH)
        self.assertNotIn('innerHTML', SWITCH)
        self.assertIn('<div id="ph-switcher" role="listbox" aria-label="Applications" hidden></div>', PAGE)
        self.assertIn('#ph-switcher{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);', PAGE)

    def test_the_most_recent_follows_the_desks_one_show(self):
        self.assertIn("appShown.push(id=>{current=manifest.has(id)?id:'';switcher.used(current);});", SWITCH)
        self.assertIn("if(id&&id!==current)show(id);", SWITCH)

    def test_every_application_in_a_frame_passes_the_keys_on(self):
        msg = 'cloud-desk-keys'
        for path in ('integrations/drive/workspace.js', 'integrations/chat/web-module/index.js',
                     'integrations/mail/overlay/components/cloud-session-guard.tsx',
                     'integrations/dms/cloud_session/session.js', 'erpnext_drive_integrations/public/session.js',
                     'integrations/onlyoffice/editor-wopi.ejs'):
            text = (ROOT / path).read_text(encoding='utf-8')
            self.assertIn(msg, text, path)
            self.assertIn("'alt-up'", text, path)
            self.assertRegex(text, r"e(vent)?\.key ?=== ?'Tab' ?&& ?e(vent)?\.altKey ?&& ?!e(vent)?\.ctrlKey ?&& ?!e(vent)?\.metaKey", path)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class ThinClientLine(unittest.TestCase):
    def probe(self, search, store=None, cookies=''):
        code = r"""
const store=Object.assign({},STORE);const localStorage={getItem:k=>k in store?store[k]:null,setItem:(k,v)=>{store[k]=String(v);},removeItem:k=>{delete store[k];}};
let jar=COOKIES;const document={get cookie(){return jar;},set cookie(v){const [kv]=v.split(';');const [k]=kv.split('=');const rest=jar?jar.split('; ').filter(x=>!x.startsWith(k+'=')):[];if(!/max-age=0/.test(v))rest.push(kv);jar=rest.join('; ');}};
const location={search:SEARCH,pathname:'/place_holder',hash:'#drive'};let address='';const history={state:null,replaceState:(s,t,u)=>{address=u;}};
const line={hidden:true,textContent:''};const $=id=>id==='ph-tc-line'?line:null;
""".replace('STORE', json.dumps(store or {})).replace('COOKIES', json.dumps(cookies)).replace('SEARCH', json.dumps(search))
        code += MARK + "console.log(JSON.stringify({thin:thinClient,line:line.hidden?null:line.textContent,address,store,jar}));"
        return node(code)

    def test_desk_and_version_from_the_start_address(self):
        out = self.probe('?thinclient=1&tc_desk=2&tc_version=v1.13&x=1')
        self.assertTrue(out['thin'])
        self.assertEqual(out['line'], 'Desk 2 · Thin client v1.13')
        self.assertEqual(out['address'], '/place_holder?x=1#drive')
        self.assertEqual((out['store']['tc_desk'], out['store']['tc_version']), ('2', 'v1.13'))
        self.assertIn('cloud_tc_desk=2', out['jar'])

    def test_one_desk_no_desk_number_unknown_version_none(self):
        self.assertEqual(self.probe('?thinclient=1&tc_version=v1.13')['line'], 'Thin client v1.13')
        self.assertEqual(self.probe('?thinclient=1&tc_desk=3')['line'], 'Desk 3 · Thin client')
        self.assertEqual(self.probe('?thinclient=1')['line'], 'Thin client')

    def test_a_new_start_address_replaces_what_was_kept(self):
        out = self.probe('?thinclient=1', {'thinclient': '1', 'tc_desk': '2', 'tc_version': 'v1.12'})
        self.assertEqual(out['line'], 'Thin client')
        self.assertNotIn('tc_desk', out['store'])

    def test_kept_after_a_reload_and_after_sign_out_from_the_cookie(self):
        self.assertEqual(self.probe('', {'thinclient': '1', 'tc_desk': '2', 'tc_version': 'v1.13'})['line'],
                         'Desk 2 · Thin client v1.13')
        out = self.probe('', {}, 'cloud_thinclient=1; cloud_tc_desk=4; cloud_tc_version=v1.14')
        self.assertEqual(out['line'], 'Desk 4 · Thin client v1.14')

    def test_values_not_in_their_form_are_ignored(self):
        self.assertEqual(self.probe('?thinclient=1&tc_desk=0&tc_version=1.13')['line'], 'Thin client')
        self.assertEqual(self.probe('?thinclient=1&tc_desk=2x&tc_version=v1.13<b>')['line'], 'Thin client')

    def test_a_pc_shows_no_line(self):
        out = self.probe('?tc_desk=2&tc_version=v1.13')
        self.assertFalse(out['thin'])
        self.assertIsNone(out['line'])

    def test_thinclient_0_removes_them(self):
        out = self.probe('?thinclient=0', {'thinclient': '1', 'tc_desk': '2'}, 'cloud_tc_desk=2')
        self.assertFalse(out['thin'])
        self.assertNotIn('tc_desk', out['store'])
        self.assertNotIn('cloud_tc_desk', out['jar'])

    def test_the_details_survive_the_sign_in(self):
        code = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
        found = re.search(r'THIN_CLIENT_DETAILS = .*?return out\n', code, re.S).group(0)
        space = {'re': re}
        exec(found, space)
        details = space['thin_client_details']
        self.assertEqual(details({'tc_desk': '2', 'tc_version': 'v1.13'}), '&tc_desk=2&tc_version=v1.13')
        self.assertEqual(details({'tc_version': 'v1.13'}), '&tc_version=v1.13')
        self.assertEqual(details({'tc_desk': '2&x=1', 'tc_version': 'v1'}), '&tc_version=v1')
        self.assertEqual(details({}), '')
        self.assertIn("back += thin_client_details(frappe.form_dict)", code)
        # the same forms as the page
        self.assertIn("const TC_KEYS={tc_desk:/^[1-9][0-9]?$/,tc_version:/^v[0-9]{1,4}(\\.[0-9]{1,4}){0,3}$/}", SCRIPT)

    def test_the_line_is_at_the_top_of_the_menu(self):
        self.assertIn('<div id="ph-user-menu" class="ph-pop" role="menu" hidden><p class="ph-tc" id="ph-tc-line" hidden></p><p class="ph-who">', PAGE)


if __name__ == '__main__':
    unittest.main()
