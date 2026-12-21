"""Private sheet views: one view per person and sheet, never a loop of "Temporary View N", made only when the person
first filters or sorts on the sheet (owner, 22 December 2026), and their filters never reach other people.

The bug (21 Nov 2026, workbook with several people): creating a view fires the
sheet-changed event again before the rename is visible in the view list; the old code
looked the name up, did not find it and created another view, again and again. The
simulation below runs the real code block in headless Chrome against a fake editor whose
rename only becomes visible after 1.5 s, and also runs the old algorithm to prove the
simulation reproduces the loop. Skipped when Chrome is not installed.
"""
from pathlib import Path
import json
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EJS = (ROOT / "integrations/onlyoffice/editor-wopi.ejs").read_text()
CHROME = next((p for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                           "C:/Program Files/Google/Chrome/Application/chrome.exe",
                           shutil.which("google-chrome") or "", shutil.which("chromium") or "") if p and Path(p).exists()), None)

OLD = """var makeOld = function (api, name, w) { var ensure = function () { try {
  var views = api.asc_getNamedSheetViews() || [];
  var mine = views.filter(function (v) { return v.asc_getName() === name; })[0];
  if (mine) { if (!mine.asc_getIsActive()) api.asc_setActiveNamedSheetView(name); return; }
  api.asc_addNamedSheetView(null, true);
  var created = (api.asc_getNamedSheetViews() || []).filter(function (v) { return v.asc_getIsActive(); })[0];
  if (created) created.asc_setName(name);
} catch (e) {} }; return { run: ensure, schedule: function () { setTimeout(ensure, 300); } }; };"""

HARNESS = """<script>
%s
%s
function fakeEditor(existing) {
  var views = [], n = 0, listeners = [];
  var mk = function (name) { var v = { name: name, active: true, visible: name };
    v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; };
    v.asc_setName = function (x) { setTimeout(function () { v.visible = x; }, 1500); }; return v; };
  var api = {
    asc_getNamedSheetViews: function () { return views.slice(); },
    asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { views.forEach(function (v) { v.active = false; }); views.push(mk('View' + (++n)));
      setTimeout(function () { listeners.forEach(function (f) { f(); }); }, 0); },
    asc_setActiveNamedSheetView: function (name) { views.forEach(function (v) { v.active = v.visible === name; }); },
    asc_registerCallback: function (e, f) { listeners.push(f); },
    asc_applyAutoFilter: function () { var a = views.filter(function (v) { return v.active; })[0]; applied.push(a || 'Default'); }
  };
  var applied = [];
  for (var i = 0; i < (existing || 0); i++) { var o = mk('Private - Person ' + i); o.active = false; views.push(o); }
  return { api: api, views: views, applied: applied };
}
/* A visit (run), then the person's first filter: the old keepers made the view at the visit, ours at the filter. */
function simulate(factory, existing, noFilter) {
  var ed = fakeEditor(existing), k = factory(ed.api, 'Private - Asha', window);
  ed.api.asc_registerCallback('asc_onActiveSheetChanged', k.schedule);
  k.run();
  if (!noFilter) setTimeout(function () { ed.api.asc_applyAutoFilter({}); }, 1000);
  return ed;
}
var a = simulate(makeOld), b = simulate(makePrivateViewKeeper);
var full = simulate(makePrivateViewKeeper, MAX_VIEWS), below = simulate(makePrivateViewKeeper, MAX_VIEWS - 1);
var visit = simulate(makePrivateViewKeeper, 0, true), own = fakeEditor(0);
own.views.push((function () { var v = { visible: 'Private - Asha', active: false };
  v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; }; return v; })());
var ownKeeper = makePrivateViewKeeper(own.api, 'Private - Asha', window); ownKeeper.run();
setTimeout(function () {
  var names = function (ed) { return ed.views.map(function (v) { return v.visible; }); };
  var where = function (ed) { return ed.applied.map(function (v) { return v === 'Default' ? v : v.visible; }); };
  document.title = JSON.stringify({ old: names(a).length, fixed: names(b), cap: MAX_VIEWS,
    full: names(full).length, below: names(below).filter(function (x) { return x.indexOf('Person') < 0; }),
    fixed_applied: where(b), full_applied: where(full), visit_only: names(visit),
    own_on_visit: own.views.map(function (v) { return v.visible + (v.active ? '*' : ''); }) });
}, 9000);
</script>"""


# The keeper before 23 Nov 2026: one creation attempt and one rename per sheet and visit, then it gave up.
ONCE = """var makeOnce = function (api, name, w) { var attempted = false, renamed = false;
  var run = function () { var mine = api.asc_getNamedSheetViews().filter(function (v) { return v.asc_getName() === name; })[0];
    if (mine || attempted) return; attempted = true; api.asc_addNamedSheetView(null, true);
    var t = 0, timer = w.setInterval(function () { t++;
      var fresh = api.asc_getNamedSheetViews().filter(function (v) { return v.asc_getIsActive() && /^Temporary View \\d+$/.test(v.asc_getName()); })[0];
      if (fresh && !renamed) { fresh.asc_setName(name); renamed = true; } if (t >= 40) w.clearInterval(timer); }, 250); };
  return { run: run, schedule: function () { w.setTimeout(run, 300); } }; };"""

# ONLYOFFICE refuses to create or rename a view while another person has View manager open
# (LockedEditView); the fake editor refuses for the first `createLock` / `renameLock` milliseconds.
LOCKED = """<script>
%s
%s
function lockingEditor(createLock, renameLock) {
  var views = [], n = 0, listeners = [], canCreate = !createLock, canRename = !renameLock;
  setTimeout(function () { canCreate = true; }, createLock); setTimeout(function () { canRename = true; }, renameLock);
  var mk = function (name) { var v = { visible: name, active: true };
    v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; };
    v.asc_setName = function (x) { if (canRename) setTimeout(function () { v.visible = x; }, 300); }; return v; };
  var api = {
    asc_getNamedSheetViews: function () { return views.slice(); },
    asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { if (!canCreate) return; views.forEach(function (v) { v.active = false; });
      views.push(mk('Temporary View ' + (++n))); setTimeout(function () { listeners.forEach(function (f) { f(); }); }, 0); },
    asc_setActiveNamedSheetView: function (name) { views.forEach(function (v) { v.active = v.visible === name; }); },
    asc_registerCallback: function (e, f) { listeners.push(f); },
    asc_applyAutoFilter: function () { var a = views.filter(function (v) { return v.active; })[0]; applied.push(a ? a : 'Default'); }
  };
  var applied = [];
  return { api: api, views: views, applied: applied };
}
function start(factory, createLock, renameLock) {
  var ed = lockingEditor(createLock, renameLock), k = factory(ed.api, 'Private - Test User', window);
  ed.api.asc_registerCallback('asc_onActiveSheetChanged', k.schedule); k.run(); ed.keeper = k;
  ed.api.asc_applyAutoFilter({});   /* the person's first filter on the sheet */
  return ed;
}
var where = function (ed) { return ed.applied.map(function (v) { return v === 'Default' ? v : v.visible; }); };
var names = function (ed) { return ed.views.map(function (v) { return v.visible + (v.active ? '*' : ''); }); };
var out = {};
var c1 = start(makePrivateViewKeeper, 6000, 0), c0 = start(makeOnce, 6000, 0);       /* creation refused at first */
var r1 = start(makePrivateViewKeeper, 0, 9000), r0 = start(makeOnce, 0, 9000);       /* rename refused at first */
/* while the rename is refused the person is in their own (still unnamed) view: no notice */
var frame = document.createElement('iframe'); document.body.appendChild(frame);
var rn = makeViewNotice(r1.api, r1.keeper, frame.contentDocument); setInterval(rn.check, 1500);
/* the notice, in the real page: person works in their own view, then picks Default */
var nv = start(makePrivateViewKeeper, 0, 0), notice = makeViewNotice(nv.api, nv.keeper, document);
setInterval(notice.check, 1500);
var bar = function () { var b = document.getElementById('cloud-view-notice'); return b && b.style.display !== 'none' ? b.firstChild.textContent : ''; };
setTimeout(function () { out.own_view_bar = bar(); nv.views.forEach(function (v) { v.active = false; }); }, 4000);
setTimeout(function () { out.default_bar = bar(); document.querySelector('#cloud-view-notice button').click(); }, 11000);
setTimeout(function () { out.after_back = names(nv); out.after_back_bar = bar(); }, 13000);
setTimeout(function () { out.r1_early = names(r1); var b = frame.contentDocument.getElementById('cloud-view-notice');
  out.r1_early_bar = b && b.style.display !== 'none' ? b.firstChild.textContent : ''; }, 8000);
/* creation refused for longer than the retries: the filter is never applied, and the notice says so */
var never = start(makePrivateViewKeeper, 1e9, 0), nn = makeViewNotice(never.api, never.keeper, document.createElement('iframe') && (function () {
  var f = document.createElement('iframe'); document.body.appendChild(f); return f.contentDocument; })());
setInterval(nn.check, 1500);
setTimeout(function () {
  out.create_new = names(c1); out.create_old = names(c0); out.rename_new = names(r1); out.rename_old = names(r0);
  out.create_applied = where(c1); out.rename_applied = where(r1);
}, 30000);
setTimeout(function () {
  out.never_views = names(never); out.never_applied = where(never);
  var b = never.keeper && document.querySelectorAll('iframe')[1].contentDocument.getElementById('cloud-view-notice');
  out.never_bar = b && b.style.display !== 'none' ? b.firstChild.textContent : '';
  document.title = JSON.stringify(out);
}, 50000);
</script>"""


@unittest.skipUnless(CHROME, "Chrome is not installed")
class RefusedViewChangeTests(unittest.TestCase):
    """When ONLYOFFICE refuses a create or rename (another person in View manager), the keeper tries again
    instead of leaving the person in the shared Default view; a notice shows when they are not in their own view."""

    @classmethod
    def setUpClass(cls):
        block = re.search(r"/\* PRIVATE-VIEWS-BEGIN \*/(.*?)/\* PRIVATE-VIEWS-END \*/", EJS, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "locked.html"
            page.write_text("<!doctype html><title>x</title><body></body>" + LOCKED % (ONCE, block), encoding="utf-8")
            out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=60000",
                                  "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=120).stdout
        cls.result = json.loads(re.search(r"<title>(\{.*?\})</title>", out, re.S).group(1).replace("&quot;", '"'))

    def test_refused_creation_is_retried_and_the_old_keeper_gave_up(self):
        self.assertEqual(self.result["create_old"], [], "the simulation must reproduce the bug: nobody's own view")
        self.assertEqual(self.result["create_new"], ["Private - Test User*"])

    def test_refused_rename_is_retried_on_the_same_view_never_a_second_one(self):
        self.assertEqual(self.result["rename_old"], ["Temporary View 1*"], "old keeper left an unnamed view")
        self.assertEqual(self.result["rename_new"], ["Private - Test User*"])

    def test_no_notice_in_ones_own_view_even_before_it_is_renamed(self):
        self.assertEqual(self.result["r1_early"], ["Temporary View 1*"])
        self.assertEqual(self.result["r1_early_bar"], "")
        self.assertEqual(self.result["own_view_bar"], "")

    def test_notice_in_the_shared_view_and_its_button_returns_to_ones_own(self):
        self.assertIn("shared Default view", self.result["default_bar"])
        self.assertEqual(self.result["after_back"], ["Private - Test User*"])
        self.assertEqual(self.result["after_back_bar"], "")

    def test_a_new_view_is_recognised_by_being_new_not_by_its_name(self):
        # 28 November 2026: the editor named new views "ViewN"; the keeper only knew "Temporary View N",
        # renamed nothing and made a view at every attempt. The first simulation's editor uses "ViewN".
        block = re.search(r"/\* PRIVATE-VIEWS-BEGIN \*/(.*?)/\* PRIVATE-VIEWS-END \*/", EJS, re.S).group(1)
        self.assertNotIn("Temporary View \\d", block)
        self.assertIn("before.indexOf(v.asc_getName()) < 0", block)
        self.assertIn("mk('View' + (++n))", HARNESS)
        self.assertIn("mk('Temporary View ' + (++n))", LOCKED)

    def test_a_filter_waits_for_ones_own_view_and_is_applied_there(self):
        # Owner, 22 December 2026: the view is made at the first filter or sort, and the filter goes into it.
        self.assertEqual(self.result["create_applied"], ["Private - Test User"])
        self.assertEqual(self.result["rename_applied"], ["Private - Test User"])

    def test_a_filter_is_never_applied_outside_ones_own_view_and_the_notice_says_so(self):
        self.assertEqual(self.result["never_views"], [])
        self.assertEqual(self.result["never_applied"], [])
        self.assertEqual(self.result["never_bar"], "Your filter or sort was not applied: your own view could not be made "
                                                   "just now. Try again in a moment.")

    def test_the_page_starts_the_notice(self):
        self.assertIn("var notice = makeViewNotice(api, keeper, doc);", EJS)
        self.assertIn("w.setInterval(notice.check, 1500);", EJS)
        self.assertNotIn("innerHTML", re.search(r"var makeViewNotice = (.*?)return \{ check: check \};", EJS, re.S).group(1))


@unittest.skipUnless(CHROME, "Chrome is not installed")
class PrivateSheetViewTests(unittest.TestCase):
    def run_simulation(self):
        block = re.search(r"/\* PRIVATE-VIEWS-BEGIN \*/(.*?)/\* PRIVATE-VIEWS-END \*/", EJS, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "sim.html"
            page.write_text("<!doctype html><title>x</title>" + HARNESS % (OLD, block))
            out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=20000",
                                  "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=120).stdout
        return json.loads(re.search(r"<title>(\{.*?\})</title>", out).group(1).replace("&quot;", '"'))

    def test_old_logic_loops_and_new_logic_creates_exactly_one_named_view(self):
        result = self.run_simulation()
        self.assertGreater(result["old"], 3, "the simulation must reproduce the loop with the old algorithm")
        self.assertEqual(result["fixed"], ["Private - Asha"])

    def test_a_visit_makes_no_view_and_the_first_filter_goes_into_the_new_one(self):
        result = self.run_simulation()
        self.assertEqual(result["visit_only"], [], "a visit alone makes no view")
        self.assertEqual(result["fixed_applied"], ["Private - Asha"])

    def test_a_visit_moves_the_person_into_the_view_they_already_have(self):
        self.assertEqual(self.run_simulation()["own_on_visit"], ["Private - Asha*"])

    def test_at_the_cap_the_filter_applies_in_the_normal_view_as_before(self):
        self.assertEqual(self.run_simulation()["full_applied"], ["Default"])

    def test_a_sheet_with_many_views_gets_no_new_one(self):
        result = self.run_simulation()
        self.assertEqual(result["cap"], 20)
        self.assertEqual(result["full"], 20, "no view is added to a sheet that already has the cap")
        self.assertEqual(result["below"], ["Private - Asha"], "below the cap the person still gets one")

    def test_the_block_is_what_the_editor_page_uses(self):
        self.assertIn("var keeper = makePrivateViewKeeper(api, name, w);", EJS)
        self.assertIn("registerCallback('asc_onActiveSheetChanged', keeper.schedule)", EJS)


if __name__ == "__main__":
    unittest.main()
