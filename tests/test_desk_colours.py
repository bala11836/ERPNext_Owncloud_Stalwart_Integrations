"""The Desk's six colour themes: readable in all twelve combinations, one list, names only in messages, kept per person."""
import colorsys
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


class NeverTheColourAlone(unittest.TestCase):
    """Owner, 27 December 2026: a warning sign beside errors and warnings, and a deleting button of another form."""
    OWN = ROOT / 'erpnext_drive_integrations'
    # Red or amber letters without the sign: a status with its word in a pill, marks that are drawn already, a button that
    # is not for deleting (it has a red border and its own cross), and the lines of the administration pages (below).
    PILLS = {'.sev', '.new', '.pill.', '.pn-flag', '.ph-ib-example', '.ph-ib-warning'}
    DRAWN = {'.ph-ls-unknown', '#hov button.danger', '.ac-warn', '.ac-bad'}
    RED = r'(?<![-\w])color:\s*(var\(--(?:ph-)?(?:bad|warn|red)\)|#[0-9a-fA-F]{6}\b)'

    @classmethod
    def setUpClass(cls):
        cls.sheets = {}
        for path in [*cls.OWN.glob('www/*.html'), *(p for p in cls.OWN.glob('public/**/*.css') if 'novnc' not in p.parts)]:
            text = path.read_text(encoding='utf-8')
            if path.suffix == '.html':
                text = '\n'.join(re.findall(r'<style>(.*?)</style>', text, re.S))
            cls.sheets[path.name] = re.sub(r'/\*.*?\*/', '', text, flags=re.S)

    @staticmethod
    def warm(value):
        if value.startswith('var'):
            return True
        r, g, b = (int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))
        hue, full, _ = colorsys.rgb_to_hsv(r, g, b)
        return full >= .25 and not 50 / 360 < hue < 340 / 360

    def signs(self, css):
        return [(one.strip(), body) for selectors, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css) if '"Warning"' in body
                for one in re.split(r',(?![^(]*\))', selectors)]

    def test_the_sign_is_one_drawing_with_a_name(self):
        bodies = {body.strip().rstrip(';') for css in self.sheets.values() for _, body in self.signs(css)}
        self.assertEqual(len(bodies), 1, bodies)
        body = bodies.pop()
        self.assertIn('content:"";content:"" / "Warning"', body, 'a browser that does not know the name still draws the sign')
        self.assertIn('clip-path:polygon(evenodd', body)
        self.assertIn('currentColor', body)

    def test_red_and_amber_text_has_the_sign_in_every_page(self):
        found = 0
        for name, css in self.sheets.items():
            signed = [one for one, _ in self.signs(css)]
            for selectors, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
                colour = re.search(self.RED, body)
                if not colour or not self.warm(colour[1]):
                    continue
                for one in (each.strip() for each in selectors.split(',')):
                    if '::before' in one or any(each in one for each in self.PILLS | self.DRAWN):
                        continue
                    found += 1
                    last = one.split()[-1].split(')')[-1]
                    if last == '#ph-notice-text':
                        last = '#ph-notice-open'   # the text is cut off when long, so the sign stands before it
                    self.assertTrue(any(last in each for each in signed), (name, one))
        self.assertGreater(found, 10)

    def test_every_desk_text_about_something_that_failed_has_the_sign(self):
        self.assertIn('[data-sign]::before{content', PAGE)
        self.assertIn("box.toggleAttribute('data-sign',!!bad)", PAGE)
        self.assertIn("const sayIt=(text,calm)=>{signed($('ph-say-text'),text,!calm);", PAGE)
        calm = re.findall(r"sayIt\([^;]*?'([^';]*)',true\)", PAGE)
        self.assertEqual(calm, [' is saved.', ' is in the archive. It will be here within 24 hours. We will tell you.'], 'nothing else is without it')
        for text in ("siteNote(host,'This site is not allowed.',true)", "TOO_MANY:st==='failed'?NOT_ASKED:NOT_SENT,true)", "siteNote(host,NOT_SENT,true)",
                     "siteNote(host,'Sent to your administrator.')", "run:()=>{tcWork(null);}},true)", "if(bad)s.setAttribute('data-sign','')",
                     """signed(pickNote,'Could not read "'+it.name+'" ('+why(d.reason)+').',true)""", "will be lost when you sign out.',problem)"):
            self.assertEqual(PAGE.count(text), 1, text)
        for box in ('pickNote', 'leaveText', "$('ph-say-text')"):
            self.assertNotIn(box + '.textContent=', PAGE, 'written without a word on whether it failed')

    def test_the_lines_of_the_administration_pages(self):
        for name, both in (('console.css', '.ac-bad,.ac-warn'), ('admin-computer.css', '.ac-bad')):
            self.assertIn('.ac-line:is(%s)::before' % both, self.sheets[name])
            self.assertIn('.ac-line:is(%s):has(.ac-icon)::before{position:absolute' % both, self.sheets[name], 'not drawn twice')

    def test_a_deleting_button_is_not_a_main_button_in_another_colour(self):
        rule = re.search(r'#ph-web-leave\.ph-dialog button\.ph-danger\{([^}]*)\}', PAGE)[1]
        self.assertEqual(rule, 'background:var(--ph-card);border:2px solid var(--ph-bad);color:var(--ph-bad);font-weight:600')
        self.assertIn('id="ph-web-leave" class="ph-dialog"', PAGE)
        self.assertIn('#ph-web-leave button.ph-danger::before', PAGE)
        self.assertNotRegex(PAGE, r'background:(#b3261e|var\(--ph-bad\))')
        for name, button in (('devices.css', '.pn-danger'), ('admin-computer.css', '.ac-danger')):
            self.assertIn(button + '{background:var(--card);border:2px solid var(--bad);color:var(--bad)}', self.sheets[name])
            self.assertIn(button + '::before', self.sheets[name])

    def test_the_sign_is_read_beside_links_and_buttons_in_all_twelve(self):
        for red in ("--ph-bad:#b3261e", "[data-theme=dark]{--ph-bad:#f2a19b}", "[data-theme=auto]{--ph-bad:#f2a19b}"):
            self.assertIn(red, PAGE)
        for name, modes in TABLE.items():
            for mode, c in modes.items():
                red = {'light': '#b3261e', 'dark': '#f2a19b'}[mode]
                for ground in ('surface', 'canvas', 'side', 'hover'):
                    self.assertGreaterEqual(own.contrast(red, c[ground]), 4.5, (name, mode, ground))
                # The ground of a deleting button against the ground of a main button: seen without any colour.
                self.assertGreaterEqual(own.contrast(c['surface'], c['button']), 3, (name, mode))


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
    def test_a_thin_client_hears_a_choice_at_once(self):
        """Only in the Desk's own window on a thin client, and only the colour's name and dark or not."""
        start = PAGE.index('function paintColour(){')
        script = PAGE[start:PAGE.index('function sendLook(', start)]
        said = node("const run=(thinClient,ownWindow)=>{const said=[];const window={postMessage:(m,o)=>said.push([m,o])};"
                    "const location={origin:'https://desk.example.com'},look={colour:'teal'},colours=[],dark=()=>true;"
                    + script + "paintColour();return said;};"
                    "console.log(JSON.stringify([run(true,false),run(true,true),run(false,false)]));")
        self.assertEqual(said, [
            [[{'source': 'desk', 'type': 'look', 'colour': 'teal', 'dark': True}, 'https://desk.example.com']], [], []])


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
        self.assertLess(self.MENU.index('id="ph-colour"'), self.MENU.index('id="ph-shortcuts-open"'))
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
