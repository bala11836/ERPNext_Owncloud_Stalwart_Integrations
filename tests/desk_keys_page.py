"""The page and the helpers that the two test_desk_keys files have in common; no test of its own.
Written with AI assistance.
"""
import json
import re
import unittest
from pathlib import Path

from tests import test_desk_windows_client as wc

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = wc.SCRIPT
BEGIN, END = '/* DESK-KEYS-BEGIN */', '/* DESK-KEYS-END */'
PAGES = ('erpnext_drive_integrations/public/session.js', 'integrations/chat/web-module/index.js',
         'integrations/dms/cloud_session/session.js', 'integrations/drive/workspace.js',
         'integrations/mail/overlay/components/cloud-session-guard.tsx', 'integrations/onlyoffice/editor-wopi.ejs')
ORIGIN = 'https://erp.example.com'
APPS = [{'id': 'erpnext', 'url': '/desk/setup/home?uf_entry=erpnext'}, {'id': 'hrms', 'url': '/desk/hr-setup'},
        {'id': 'insights', 'url': '/insights'}, {'id': 'drive', 'url': 'https://drive.example.com/files/spaces/projects'},
        {'id': 'admin', 'url': '/admin-board', 'tabs': [{'url': '/admin-board'}, {'url': '/admin-alerts'}]}]


def part(name):
    return SCRIPT[SCRIPT.index('/* P198-%s-BEGIN */' % name):SCRIPT.index('/* P198-%s-END */' % name)]


def keys_of(text):
    text = text[text.index(BEGIN):text.index(END)]
    return re.sub(r'\s+', ' ', text.replace('(e: KeyboardEvent): string {', '(e){').replace('(w: Window, on: () => boolean): void {', '(w,on){')
                  .replace(': HTMLElement | null', '').replace(' as HTMLElement', ''))


# A page of the business system with the real shared script; DIRTY: a form with unsaved work.
ERP_PAGE = ('<!doctype html><title>erp</title><input id="f"><script>window.LOADED=Math.random();window.frappe={app:{},session:'
            "{user:'a'},router:{route(){}}};window.ROUTED=[];addEventListener('popstate',()=>ROUTED.push(location.pathname));"
            'window.cur_frm={is_dirty:()=>window.DIRTY===true};</script><script>' + wc.SESSION.replace('</script', '<\\/script') + '</script>')
ADMIN = {'id': 'admin', 'name': 'Admin', 'url': '/admin-board', 'logo': 'x', 'tabs': [
    {'id': 'admin', 'name': 'Admin', 'url': '/admin-board'}, {'id': 'alerts', 'name': 'Alerts', 'url': '/admin-alerts'},
    {'id': 'devices', 'name': 'Devices', 'url': '/private-network'}]}
THIN = "if(window.top===window){window.SENT=[];addEventListener('message',e=>{const d=e.data,k=/^thinclient-(lock|switch-off)-ask$/.exec(d&&d.type);if(e.source===window&&d&&(d.source==='desk'||k)){SENT.push(d);const a=k&&(window.ANSWERS||{})[k[1]];if(a)postMessage({type:'thinclient-'+k[1],id:d.id,...a},location.origin);}});}"
CAN = "window.thinclientInfo={tc_desk:'',tc_version:'v1.20',can:['lock','switch-off','keys-1225']};dispatchEvent(new Event('thinclient-info'));"


class Browser(unittest.TestCase):
    setUpClass = classmethod(wc.InABrowser.setUpClass.__func__)
    tearDownClass = classmethod(wc.InABrowser.tearDownClass.__func__)
    base = wc.InABrowser.desk
    run_on = staticmethod(wc.InABrowser.run_on)
    said = wc.InABrowser.said

    def desk(self, **over):
        over.setdefault('own', ERP_PAGE)
        over.setdefault('apps', wc.APPS + [ADMIN])
        page = self.base(**over)
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return page

    def thin(self, **over):
        page = self.desk(client=False, query='?thinclient=1', first=THIN, **over)
        page.evaluate(CAN)
        return page

    def frame(self, page, part_):
        for _ in range(100):
            found = [f for f in page.frames if f is not page.main_frame and part_ in f.url]
            if found:
                return found[0]
            page.wait_for_timeout(20)
        self.fail(part_)

    def settle(self, page, ms=1000):
        page.wait_for_timeout(30)
        self.run_on(page, ms)

    def at(self, page):
        return page.evaluate('location.hash')

    def strip(self, page):
        return page.locator('#ph-switcher button span').all_inner_texts()

    # A page that takes the keyboard in every way a page can, as it finishes loading, and writes down each key it gets.
    GRABS = ERP_PAGE + ('<input id="g" autofocus><script>window.GOT=[];addEventListener("keydown",e=>GOT.push(e.key));const g=document.getElementById("g"),'
                        'take=()=>{window.focus();g.focus();};take();setTimeout(take,50);addEventListener("load",take);</script>')

    def late(self, page, where='/admin-alerts'):
        """The page at `where` is asked for and answered only when the returned function is called."""
        held = []
        page.route(lambda url: where in url, lambda route: held.append(route))

        def answer():
            for _ in range(100):
                if held:
                    break
                page.wait_for_timeout(20)
            for route in held:
                route.fulfill(status=200, content_type='text/html; charset=utf-8', body=self.GRABS)
            found = self.frame(page, where)
            found.wait_for_function('window.GOT&&document.readyState==="complete"')
            page.wait_for_timeout(200)       # its last focus() comes 50 ms after it loaded
            self.settle(page, 300)
            return found
        return answer

    # What the pages tell the Desk about keys is held back until the test lets it go (a busy computer: 54 ms were seen).
    HELD = ("if(window.top===window){window.HELD=[];addEventListener('message',e=>{if(e.data&&e.data.source==='cloud-desk-keys'&&!e.freed&&window.HOLD)"
            "{e.stopImmediatePropagation();HELD.push(e);}});window.FREE=()=>{window.HOLD=false;for(const e of HELD.splice(0)){const c=new MessageEvent('message',"
            "{data:e.data,origin:e.origin,source:e.source});c.freed=true;dispatchEvent(c);}};}")
    NESTED = ('()=>{const i=document.createElement("iframe");i.name="inner";i.srcdoc=%s;document.body.append(i);}' % json.dumps(
        "<input id=g><script>" + wc.DESK_KEY + "deskField(window,()=>true);addEventListener('keydown',e=>{const k=deskKey(e);if(k){e.preventDefault();e.stopImmediatePropagation();"
        "if(k!=='none')top.postMessage({source:'cloud-desk-keys',type:'key',key:k},'*');}},true);</script>"))

    def opens(self, page):
        """The command box after Alt+Space in an application's page: the Desk hears of the key by a message, a moment later."""
        page.locator('#ph-commands').wait_for(state='visible')

    def question(self, page, off=False):
        """The question's sentence at Sign out (or Switch off), answered with "stay"; '' when it is not asked."""
        page.evaluate("id=>document.getElementById(id).click()", 'ph-switch-off' if off else 'ph-signout')
        for _ in range(25):
            page.clock.run_for(100)
            page.wait_for_timeout(10)
        box = '#ph-off' if off else '#ph-leave'
        if not page.is_visible(box):
            return ''
        text = page.inner_text(box + '-text')
        page.click(box + ' button[value=stay]')
        return text

    ADMIN_PAGES = {
        'private_network/devices.js': ('<p id=pn-status></p><form id=pn-approve><input name=code><input name=confirm></form><form id=pn-key><select name=tag>'
                                       '<option>a</select><input name=hours value=1><input name=confirm></form><p id=pn-key-out></p><table><tbody id=pn-devices></table><button id=pn-refresh>',
                                       {'message': {'devices': []}}, ['#pn-approve [name=code]', '#pn-key [name=confirm]']),
        'private_network/waiting.js': ('<p id=tw-status></p><table><tbody id=tw-rows></table><button id=tw-refresh>',
                                       {'message': {'typed': 6, 'waiting': [{'id': 'e', 'name': 'n', 'code': 'c', 'asked': 1, 'minutes_left': 5}]}}, ['tbody input']),
        'thin_client_sessions/web_sites.js': ('<p id=ws-status></p><table><tbody id=ws-sites></table><input id=ws-new-name><input id=ws-new-address><button id=ws-add-site></button><button id=ws-save></button>',
                                              {'message': {'ok': True, 'sites': [{'id': 's', 'name': 'S', 'host': 'a.example', 'address': 'https://a.example', 'media': 0, 'addresses': ['b.example'], 'blocked': []}]}},
                                              ['#ws-new-name', '.ws-add input'])}
    BLOCKED = "postMessage({source:'thinclient',type:'blocked'},%s)"
