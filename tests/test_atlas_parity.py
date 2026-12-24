"""The phone app and the server name the same calls (P390, 24 December 2026).

Read from the source, never from the map of tools/build_code_atlas.py: no site, no Frappe, no parser package.
1. Every server call the Kotlin app names exists as a whitelisted function here, also one put together from a prefix
   constant (`HR + "name"`) and one that only stands in a table (Outbox.ROUTES).
2. tests/endpoint_classes.txt names every other whitelisted function, one name a line, so a new one is added on purpose. A
   line for a function that is gone, or that the app now calls, fails too.
"""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = 'erpnext_drive_integrations'
CLASSES = Path(__file__).with_name('endpoint_classes.txt')
# Calls of Frappe and Frappe HR: their source is not in this repository, so a new one is looked up there and added here.
OF_OTHERS = {
    'frappe.client.get', 'frappe.client.get_list', 'frappe.core.doctype.file.file.download_file',
    'frappe.desk.doctype.number_card.number_card.get_result', 'frappe.integrations.oauth2.authorize',
    'frappe.integrations.oauth2.get_token', 'frappe.integrations.oauth2.revoke_token', 'hrms.api.get_holidays_for_employee',
    'hrms.api.get_leave_applications', 'hrms.api.get_leave_balance_map'}
ROOTS = rf'(?:{SERVER}|frappe|hrms|erpnext)'
STRING = r'"""(?:.|\n)*?"""|"(?:\\.|[^"\\\n])*"'
TOKEN = re.compile(rf"({STRING})|'(?:\\.|[^'\\\n])'|//[^\n]*|/\*(?:.|\n)*?\*/")


def kotlin_calls(source):
    """(calls, unclear) of one Kotlin file: {name: line}, and the lines where a name is made in a way this cannot read."""
    source = TOKEN.sub(lambda m: m.group(1) or re.sub(r'[^\n]', ' ', m.group(0)), source)  # without comments
    line = lambda at: source[:at].count('\n') + 1  # noqa: E731
    calls, unclear = {}, []
    found = [m for m in re.finditer(rf'private (?:const )?val (\w+)(?:: String)? = ("({ROOTS}\.(?:\w+\.)*)")', source)]
    prefixes, homes = {m.group(1): m.group(3) for m in found}, {m.start(2) for m in found}
    where = {m.group(1): m.start() for m in found}
    for m in re.finditer(STRING, source):
        text = m.group(0).strip('"')
        if re.fullmatch(rf'{ROOTS}(?:\.\w+){{2,}}', text):
            calls.setdefault(text, line(m.start()))
        elif m.start() not in homes and (text == SERVER or f'{SERVER}.' in text or re.fullmatch(rf'{ROOTS}\.(?:\w+\.)*', text)):
            unclear.append(line(m.start()))  # a part of a name that is not the private constant of this file
        elif any(re.search(rf'\$(?:\{{(?:\w+\.)*)?{p}\b', text) for p in prefixes):
            unclear.append(line(m.start()))
    bare = re.sub(STRING, lambda m: m.group(0) if re.fullmatch(r'"\w+"', m.group(0)) else re.sub(r'[^\n]', ' ', m.group(0)), source)
    for name, prefix in prefixes.items():
        for m in re.finditer(rf'(?<![\w."])(val )?{name}\b(?!")(?:\s*\+\s*"(\w+)"(?!\s*\+))?', bare):
            if m.group(2):
                calls.setdefault(prefix + m.group(2), line(m.start()))
            elif not m.group(1):
                unclear.append(line(m.start()))
        # The prefix after a dot: `this.HR`, `Calls.HR` (Calls: the object it stands in), or any `x.HR +`. `Tool.HR` alone is
        # another thing of the same name.
        owner = re.findall(r'\b(?:object|class|interface)\s+(\w+)', bare[:where[name]])[-1:] or ['this']
        unclear += [line(m.start()) for m in re.finditer(rf'\b(?:this|{owner[0]})\.{name}\b|(?<=\.){name}\b(?=\s*\+)', bare)]
    return calls, unclear


def app_calls():
    """Every call the app's own source names (test sources left out): {name: file:line}, and the unclear places."""
    calls, unclear = {}, []
    for path in sorted((ROOT / 'mobile-native').glob('*/src/*/**/*.kt')):
        place = path.relative_to(ROOT).as_posix()
        if 'test' in place.split('/')[3].lower():
            continue
        found, lost = kotlin_calls(path.read_text(encoding='utf-8'))
        for name, line in found.items():
            calls.setdefault(name, f'{place}:{line}')
        unclear += [f'{place}:{line}' for line in lost]
    return calls, unclear


def whitelisted(source, module):
    """The full names of the whitelisted functions of one Python file."""
    tree, found = ast.parse(source), set()
    holders = [('', tree)] + [(n.name + '.', n) for n in tree.body if isinstance(n, ast.ClassDef)]
    for owner, holder in holders:
        for node in ast.walk(holder) if holder is tree else holder.body:
            for deco in getattr(node, 'decorator_list', ()):
                if ast.unparse(deco).partition('(')[0].rpartition('.')[2] in ('whitelist', '_whitelist'):
                    found.add(f'{module}.{owner}{node.name}')
    if 'globals()[_name] = (frappe.whitelist(' in source:  # notifications/entry_points.py makes some from its table
        table = next(n.value for n in tree.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == 'WRAPPED')
        found.update(f'{module}.{row.elts[1].value}' for row in table.elts)
    return found


def server_calls():
    out = set()
    for path in sorted((ROOT / SERVER).rglob('*.py')):
        source = path.read_text(encoding='utf-8')
        if 'whitelist(' in source:
            out.update(whitelisted(source, path.relative_to(ROOT).with_suffix('').as_posix().replace('/', '.')))
    return out


def listed(text):
    """The names of tests/endpoint_classes.txt, in full."""
    return [f'{SERVER}.{line.strip()}' for line in text.splitlines() if line.strip() and not line.startswith('#')]


def problems(calls, server, known):
    """What does not fit, one sentence each; nothing when app, server and list agree."""
    out = [f'{place} names {name}, which the server does not have' for name, place in calls.items() if name.startswith(SERVER) and name not in server]
    out += [f'{place} names {name}, a call of Frappe or Frappe HR that is not in OF_OTHERS' for name, place in calls.items()
            if not name.startswith(SERVER) and name not in OF_OTHERS]
    out += [f'{name} does not stand in the app and has no line in endpoint_classes.txt' for name in sorted(server) if name not in calls and name not in known]
    for name in known:
        if name not in server:
            out.append(f'endpoint_classes.txt has a line for {name}, which is gone')
        elif name in calls:
            out.append(f'endpoint_classes.txt has a line for {name}, which the app calls now ({calls[name]})')
    return out


class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calls, cls.unclear = app_calls()
        cls.server = server_calls()
        cls.known = listed(CLASSES.read_text(encoding='utf-8'))

    def test_every_call_of_the_app_is_on_the_server_and_every_other_function_has_its_line(self):
        self.assertEqual([], problems(self.calls, self.server, self.known))

    def test_no_name_is_made_in_a_way_this_check_cannot_read(self):
        self.assertEqual([], self.unclear, 'write a call as "full.name" or PREFIX + "name", the prefix a private constant of the same file')

    def test_it_reads_the_whole_app_and_server(self):
        # Guards the reader itself: an empty search would find nothing wrong.
        for name in ('bootstrap', 'phone_heartbeat', 'self_check_in'):
            self.assertIn(f'{SERVER}.custom_hr.api.{name}', self.calls)
            self.assertIn(f'{SERVER}.custom_hr.api.{name}', self.server)
        self.assertGreater(len(self.calls), 150)
        self.assertGreater(len(self.server), 300)
        self.assertIn(f'{SERVER}.notifications.entry_points.form_savedocs', self.server, 'one of those made from a table')

    def test_a_renamed_call_fails(self):
        name = f'{SERVER}.custom_hr.api.bootstrap'
        calls = {**{n: p for n, p in self.calls.items() if n != name}, name + '_dummy': 'Dummy.kt:1'}
        self.assertEqual([f'Dummy.kt:1 names {name}_dummy, which the server does not have',
                          f'{name} does not stand in the app and has no line in endpoint_classes.txt'], problems(calls, self.server, self.known))

    def test_a_function_without_a_line_and_a_line_without_its_function_fail(self):
        gone, *rest = self.known
        self.assertEqual([f'{gone} does not stand in the app and has no line in endpoint_classes.txt'], problems(self.calls, self.server, rest))
        self.assertEqual([f'endpoint_classes.txt has a line for {gone}, which is gone'], problems(self.calls, self.server - {gone}, self.known))
        called = f'{SERVER}.custom_hr.api.bootstrap'
        self.assertEqual([f'endpoint_classes.txt has a line for {called}, which the app calls now ({self.calls[called]})'],
                         problems(self.calls, self.server, [*self.known, called]))

    def test_a_name_from_a_prefix_is_read_and_a_computed_one_is_told(self):
        source = ('private const val PHONE = "erpnext_drive_integrations.phone_app.api."\n// PHONE + "in_a_comment"\n'
                  'val a = Route("C49", PHONE + "phone_heartbeat", "ask PHONE", Tool.PHONE)\nval b = "erpnext_drive_integrations.x.api.y"\n')
        self.assertEqual(({f'{SERVER}.x.api.y': 4, f'{SERVER}.phone_app.api.phone_heartbeat': 3}, []), kotlin_calls(source))
        self.assertEqual([2], kotlin_calls('object Calls { private const val HR = "hrms.api." }\nval a = call(Calls.HR, Tool.HR)')[1])
        for computed in ('PHONE + name', '"${PHONE}name"', 'PHONE + "a_" + b', 'call(PHONE)', '"erpnext_drive_integrations.x.$y"',
                         '"erpnext_drive_integrations" + rest', 'const val F = "frappe.client."', '"hrms.api." + name', '"erpnext." + name',
                         'const val P = "erpnext_drive_integrations.phone_app.api."', 'Calls.PHONE + "name"', 'this.PHONE', '"${Calls.PHONE}name"'):
            self.assertEqual([5], kotlin_calls(source + computed)[1], computed)

    def test_the_list_is_in_order_and_its_head_says_how_many(self):
        self.assertEqual(sorted(set(self.known)), self.known)
        self.assertIn(f"\n# {len(self.known)} names\n", CLASSES.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
