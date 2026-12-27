"""The Desk's six colour themes: readable in all twelve combinations, one list, names only in messages, kept per person."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import desk_colours  # noqa: E402

own = desk_colours.colours()
TABLE = own.table()
PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
READ = {name: (ROOT / name).read_text(encoding='utf-8') for name in desk_colours.JS + desk_colours.TS}
BEGIN = '/* DESK-COLOURS-BEGIN'
# Where each application turns a theme into its own variables, up to the line after it.
APPS = {'erpnext_drive_integrations/public/session.js': ("    addEventListener('message'", 'colour'),
        'integrations/drive/workspace.js': ("/* The Desk's mode (light", 'colour'),
        'integrations/dms/cloud_session/session.js': ("let wanted=''", 'colour'),
        'integrations/chat/web-module/index.js': ('function onMessage(event)', 'applyColour')}
ODD = ['', None, 7, {}, 'Ocean', 'pink', '__proto__', 'constructor', 'toString', '#ff0000', 'ocean;}body{display:none']


def node(script):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'run.js'
        path.write_text(script, encoding='utf-8')
        done = subprocess.run([shutil.which('node') or 'node', str(path)], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def painted(name):
    """What the application's own code puts in its style sheet, for every theme and for names that are not ours."""
    end, function = APPS[name]
    text = READ[name]
    start = text.index(BEGIN)
    return node("const document={adoptedStyleSheets:[],documentElement:{setAttribute(){}}};const kinds=[];class CSSStyleSheet{constructor(o){kinds.push(o.media);}replaceSync(c){this.css=c;}}\n"
                + text[start:text.index(end, start)] +
                "\nconst out={known:{},odd:[]};for(const n of %s)for(const d of [false,true]){%s(n,d);out.known[n+(d?' dark':' light')]=document.adoptedStyleSheets[0].css;}"
                "for(const n of %s){%s(n,false);out.odd.push(document.adoptedStyleSheets[0].css);}out.kinds=kinds;out.sheets=document.adoptedStyleSheets.length;"
                "console.log(JSON.stringify(out));" % (json.dumps(list(TABLE)), function, json.dumps(ODD), function))


class Readable(unittest.TestCase):
    def test_text_and_controls_in_all_twelve(self):
        self.assertEqual(sum(len(modes) for modes in TABLE.values()), 12)
        grounds = ('surface', 'canvas', 'side', 'hover')
        text = [(t, g) for t in ('text', 'muted', 'link') for g in grounds]
        text += [('barText', 'bar'), ('barText', 'barHover'), ('on', 'button'), ('on', 'buttonHover'), ('on', 'link')]
        controls = [('edge', g) for g in grounds] + [('button', g) for g in grounds] + [('link', g) for g in grounds]
        for name, modes in TABLE.items():
            for mode, c in modes.items():
                for pairs, least in ((text, 4.5), (controls, 3)):
                    for one, other in pairs:
                        self.assertGreaterEqual(own.contrast(c[one], c[other]), least, (name, mode, one, other))
                for ground in grounds:   # our own pages whose design asks for 7
                    self.assertGreaterEqual(own.contrast(c['strong'], c[ground]), 7, (name, mode, ground))
                self.assertGreaterEqual(own.contrast(c['on'], c['strong']), 7, (name, mode))

    def test_red_amber_and_green_can_be_told_on_every_theme(self):
        signs = {'light': ('#b3261e', '#c92a2a', '#b7791f', '#2e7d32'), 'dark': ('#f2a19b', '#f2c94c', '#66bb6a')}
        for sign in signs['light'] + signs['dark']:
            self.assertIn(sign, PAGE)
        for name, modes in TABLE.items():
            for mode, c in modes.items():
                for sign in signs[mode]:
                    for ground in ('surface', 'canvas'):
                        self.assertGreaterEqual(own.contrast(sign, c[ground]), 3, (name, mode, sign, ground))

    def test_the_contrast_is_counted_right(self):
        self.assertAlmostEqual(own.contrast('#ffffff', '#000000'), 21)
        self.assertAlmostEqual(own.contrast('#777777', '#ffffff'), 4.48, 2)

    def test_the_agreed_picture(self):
        self.assertEqual(list(own.NAMES.values()), ['Unformat', 'Ocean', 'Forest', 'Plum', 'Brick', 'Graphite'])
        self.assertEqual([m['light']['bar'] for m in TABLE.values()], ['#1f3a5f', '#0b6577', '#1f5c43', '#5b2a57', '#8a3324', '#343a43'])
        self.assertEqual([m['light']['link'] for m in TABLE.values()], ['#1d5fa8', '#0a6375', '#1c6b49', '#7b3576', '#9a3a28', '#2f5fb3'])
        self.assertEqual([m['dark']['link'] for m in TABLE.values()], ['#93bff2', '#7fd3e2', '#8ad3ae', '#e0a6da', '#f2ab9b', '#a5c1f0'])
        self.assertEqual(own.DEFAULT, 'unformat')


class OneList(unittest.TestCase):
    def test_every_copy_is_the_list(self):
        for name, text in READ.items():
            self.assertEqual(desk_colours.BLOCK.findall(text), [desk_colours.block(name in desk_colours.TS)], name)

    def test_the_windows_clients_pages(self):
        self.assertEqual((ROOT / desk_colours.CSS).read_text(encoding='utf-8'), desk_colours.sheet())

    def test_only_a_name_is_told(self):
        self.assertIn('dark:dark(),colour:look.colour}', PAGE)
        self.assertIn('applyDeskColour(e.data.colour, e.data.dark === true);',
                      (ROOT / 'integrations/mail/overlay/components/cloud-session-guard.tsx').read_text(encoding='utf-8'))


@unittest.skipUnless(shutil.which('node'), 'needs Node.js')
class Applications(unittest.TestCase):
    def test_each_application(self):
        for name in APPS:
            with self.subTest(name):
                out = painted(name)
                self.assertEqual(len(set(out['known'].values())), 12)
                self.assertEqual(set(out['odd']), {out['known']['unformat light']}, 'an unknown name is the default')
                self.assertEqual((out['kinds'], out['sheets']), (['screen'], 1), 'a printout does not change')
                for key, css in out['known'].items():
                    theme, mode = key.split()
                    self.assertNotIn('undefined', css)
                    self.assertLessEqual(set(re.findall(r'#[0-9a-f]{6}\b', css)), set(TABLE[theme][mode].values()) | {'#171717', '#525252', '#ededed'})
                    # what stands for red, amber and green is the application's own
                    self.assertNotRegex(css, r'--[a-z-]*(danger|critical|warning|success|-red-|green|amber|yellow|orange|error)')


class Desk(unittest.TestCase):
    MENU = re.search(r'<div id="ph-user-menu".*?</div><dialog', PAGE, re.S).group(0)

    def test_the_choice_stands_after_the_mode(self):
        self.assertLess(self.MENU.index('data-theme-choice="auto"'), self.MENU.index('id="ph-colour"'))
        self.assertLess(self.MENU.index('id="ph-colour"'), self.MENU.index('id="ph-commands-open"'))
        self.assertIn('<span>Colour: <b id="ph-colour-name"></b></span>', self.MENU)
        self.assertIn('{% for id, name in desk_colours.items() %}', self.MENU)

    def test_the_name_on_the_screen_is_not_touched(self):
        rules = PAGE[PAGE.index('/* The colour themes (owner'):PAGE.index('<script id="ph-colour-set">')]
        self.assertNotIn('#ph-name', rules)

    def test_no_white_text_is_left_on_the_light_accent_of_the_dark_mode(self):
        style, rules = PAGE[:PAGE.index('/* The colour themes (owner')], PAGE[PAGE.index('/* The colour themes (owner'):PAGE.index('<script id="ph-colour-set">')]
        style += (ROOT / 'erpnext_drive_integrations/public/team_tasks/inbox.css').read_text(encoding='utf-8')
        found = 0
        for selectors, body in re.findall(r'([^{}]+)\{([^{}]*)\}', re.sub(r'/\*.*?\*/', '', style, flags=re.S)):
            if re.search(r'background:var\(--ph-accent[,)]', body) and re.search(r'(^|;)color:#fff', body):
                for one in selectors.split(','):
                    found += 1
                    self.assertIn(one.strip(), rules)
        self.assertGreater(found, 8)

    @unittest.skipUnless(shutil.which('node'), 'needs Node.js')
    def test_set_before_anything_is_drawn(self):
        script = re.search(r'<script id="ph-colour-set">\{% raw %\}(.*?)\{% endraw %\}</script></head>', PAGE, re.S).group(1)
        out = node("const document={adoptedStyleSheets:[],documentElement:{dataset:{colour:'plum'}}},window={},localStorage={getItem:()=>JSON.stringify({theme:'dark',colour:'brick'})},matchMedia=()=>({matches:false});"
                   "class CSSStyleSheet{replaceSync(c){this.css=c;}}\n" + script +
                   "\nconst first=document.adoptedStyleSheets[0].css;window.cloudColour.paint('nothing',false);"
                   "console.log(JSON.stringify([first,document.adoptedStyleSheets[0].css,window.cloudColour.base('ocean')]));")
        self.assertIn('--ph-barbg:' + TABLE['plum']['dark']['bar'], out[0], "the server's colour, not one left in this browser by somebody else")
        self.assertIn('--ph-barbg:' + TABLE['unformat']['light']['bar'], out[1])
        self.assertEqual(out[2], TABLE['ocean']['light']['bar'])


class Kept(unittest.TestCase):
    def setUp(self):
        self.kept = {}
        test = self

        class Refused(Exception):
            pass

        def throw(text, kind=None):
            raise Refused(text)
        self.Refused = Refused
        self.frappe = types.ModuleType('frappe')
        self.frappe.session = types.SimpleNamespace(user='meena@example.com')
        self.frappe.PermissionError = self.frappe.ValidationError = Refused
        self.frappe.throw = throw
        self.frappe.defaults = types.SimpleNamespace(
            get_user_default=lambda key, user=None: test.kept.get((user, key)),
            set_user_default=lambda key, value, user=None: test.kept.__setitem__((user, key), value))
        patch = mock.patch.dict(sys.modules, {'frappe': self.frappe})
        patch.start()
        self.addCleanup(patch.stop)

    def test_for_the_person_signed_in_only(self):
        self.assertEqual(own.of('meena@example.com'), 'unformat')
        self.assertEqual(own.keep('forest'), {'colour': 'forest'})
        self.assertEqual(own.of('meena@example.com'), 'forest')
        self.assertEqual(own.of('ravi@example.com'), 'unformat')
        self.assertEqual(own.keep('unformat'), {'colour': 'unformat'})
        self.assertEqual(own.of('meena@example.com'), 'unformat')

    def test_refused(self):
        for odd in ODD:
            with self.assertRaisesRegex(self.Refused, 'DESK_COLOUR_UNKNOWN'):
                own.keep(odd)
        self.frappe.session.user = 'Guest'
        with self.assertRaises(self.Refused):
            own.keep('ocean')
        self.assertEqual(self.kept, {})

    def test_a_stored_value_that_is_not_ours_gives_the_default(self):
        self.kept[('meena@example.com', own.KEY)] = 'red;}'
        self.assertEqual(own.of('meena@example.com'), 'unformat')

    def test_the_call(self):
        desk = (ROOT / 'erpnext_drive_integrations/portal/desk.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef keep_colour(colour=None):", desk)
        self.assertIn("deskErp('portal.desk.keep_colour',{colour:name})", PAGE)


if __name__ == '__main__':
    unittest.main()
