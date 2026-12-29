"""The editor in a process of its own, tried in the real Desk page with the real ONLYOFFICE (register: ONLYOFFICE, "own process").

    python integrations/onlyoffice/own-process-test/trial.py <folder of the unpacked editor> [folder for pictures]

The folder holds `web-apps`, `sdkjs` and `document-templates` of the public package onlyoffice-documentserver of the version we pin
(`var/www/onlyoffice/documentserver` in the .deb; compare its SHA-256 with the publisher's). Headless Chrome frames everything as on a
thin client: the Desk's page and session.js, Drive's script, our start page and the editor are the real ones. Stand-ins: Drive's own
page, the editor's server connection, the font list. Every request is answered here; nothing leaves the computer. Each step runs
without the header and with the header of the production route file. The test that needs no package: tests/test_editor_own_process.py.
Written with AI assistance (Claude)."""
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from tests import test_desk_windows_client as wc  # noqa: E402
from tests.test_editor_own_process import office_headers  # noqa: E402

FILES = {'cell': ('xlsx', 'cell'), 'word': ('docx', 'word'), 'pdf': ('pdf', 'pdf')}
MIME = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml',
        '.wasm': 'application/wasm', '.png': 'image/png'}
FONTS = ('window["__fonts_files"]=["one.ttf"];window["__fonts_infos"]=[["Arial",0,0,0,0,0,0,0,0]];window["__fonts_ranges"]=[];'
         'window["g_fonts_selection_bin"]="";')
FONT = next((p for p in (Path('C:/Windows/Fonts/arial.ttf'), Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')) if p.exists()), None)
WATCH = """<script>(()=>{window.GAPS=[];let last=performance.now();setInterval(()=>{const n=performance.now();if(n-last>400)GAPS.push(Math.round(n-last));last=n;},50);
window.FOCUS=0;addEventListener('focus',()=>FOCUS++);window.KEYS='';addEventListener('keydown',e=>{if(e.key.length===1)KEYS+=e.key;},true);})();</script>"""
# A document is open: the field the editor types into, or, in a PDF, its number of pages without the loading cover.
OPENED = "!!document.getElementById('area_id')||(!document.getElementById('loading-mask')&&/Page [1-9]\\d* of [1-9]/.test(document.body.innerText))"
# Drive's page: its list with three files, and a file's page with the editor's start page in it.
DRIVE = """<!doctype html><title>Drive</title><body>%s<div id="web"></div><script>localStorage.setItem('oc_oAuth.user:x',JSON.stringify({access_token:'t'}));
const before=[],after=[];let cur={path:location.pathname,fullPath:location.pathname+location.search,matched:[]};const FILES=%s;
const paint=()=>{const box=document.getElementById('web'),n=(location.search.match(/id(\\d)/)||[])[1];if(/^\\/external/.test(location.pathname)){const f=document.createElement('iframe');
f.style='position:fixed;inset:0;width:100%%;height:100%%;border:0';f.src='https://office.example.com/hosting/wopi/'+FILES[n-1][1]+'/edit'+location.search;box.replaceChildren(f);}
else box.innerHTML=FILES.map((f,i)=>'<button id=f'+(i+1)+' onclick="go('+(i+1)+')">'+f[0]+'</button>').join(' ');};
const router={beforeEach:f=>before.push(f),afterEach:f=>after.push(f),async push(p){const u=new URL(p,location.href),to={path:u.pathname,fullPath:u.pathname+u.search,matched:[1]};
for(const f of before)if((await f(to,cur))===false)return;history.pushState({},'',to.fullPath);const was=cur;cur=to;paint();for(const f of after)f(to,was);}};
window.go=n=>router.push('/external-onlyoffice/personal/File'+n+'.'+FILES[n-1][0]+'?fileId=id'+n);
document.getElementById('web').__vue_app__={config:{globalProperties:{$router:router}}};paint();cur.matched=[1];</script><script src="/uf-workspace.js"></script>"""
# The editor's connection: the licence, the sign-in, the opened file, locks and saves, as the server answers them.
SERVER = """(()=>{const io=()=>{const h={},fire=(t,x)=>(h[t]||[]).forEach(f=>f(x)),say=(x,ms)=>setTimeout(()=>fire('message',x),ms||5);window.SAVED=0;
const s={auth:{},connected:true,io:{opts:{},on(){},reconnectionAttempts(){},reconnectionDelay(){},reconnectionDelayMax(){},setOpenToken(){},setSessionToken(){}},on(t,f){(h[t]=h[t]||[]).push(f);return s;},
connect(){fire('connect');},disconnect(){},emit(t,m){if(!m)return;if(m.type==='auth'){say({type:'auth',result:1,sessionId:'s',sessionTimeConnect:Date.now(),
participants:[{id:'a1',idOriginal:'a',username:'Asha',indexUser:1,view:false,connectionId:'s'}],messages:[],locks:{},indexUser:1,buildVersion:'10.0.0',buildNumber:169,openedAt:Date.now(),settings:{}},20);
say({type:'documentOpen',data:{type:'open',status:'ok',openedAt:Date.now(),data:{'Editor.bin':location.origin+'/opened'+parent.location.pathname}}},60);}
else if(m.type==='isSaveLock')say({type:'saveLock',saveLock:false});else if(m.type==='saveChanges'){SAVED++;say({type:'unSaveLock',index:1,time:Date.now(),syncChangesIndex:1});}
else if(m.type==='getLock'){const l={};(m.block||[]).forEach((b,i)=>{l[i]={time:Date.now(),user:'a1',block:b};});say({type:'getLock',locks:l});}}};
setTimeout(()=>{fire('connect');say({type:'license',license:{type:3,light:false,mode:0,rights:1,buildVersion:'10.0.0',buildNumber:169,protectionSupport:true,isAnonymousSupport:true,liveViewerSupport:true,branding:false,customization:false}},20);},30);
return s;};window.io=io;if(typeof define==='function'&&define.amd)define([],()=>io);})();"""


class Trial:
    def __init__(self, browser, editor, kinds, headers):
        self.editor, self.kinds, self.headers = editor, kinds, headers
        self.errors, self.dialogs = [], []
        self.pages = {'whole': wc.render(wc.APPS).replace('<head>', '<head>' + WATCH, 1),
                      'drive': DRIVE % (WATCH, json.dumps([FILES[k] for k in kinds])),
                      'workspace': (ROOT / 'integrations/drive/workspace.js').read_text('utf-8'),
                      'session': (ROOT / 'erpnext_drive_integrations/public/session.js').read_text('utf-8')}
        context = browser.new_context(viewport={'width': 1280, 'height': 800})
        self.page = page = context.new_page()
        page.set_default_timeout(20000)
        page.on('pageerror', lambda e: self.errors.append(str(e)[:200]))
        page.on('dialog', lambda d: (self.dialogs.append(d.message), d.accept()))
        context.route('**/*', self.answer)
        page.goto('https://erp.example.com/place_holder?thinclient=1')
        page.evaluate("window.thinclientInfo={tc_desk:'',tc_version:'v1.20',can:['lock','switch-off','keys-1225']};dispatchEvent(new Event('thinclient-info'));")
        page.wait_for_timeout(500)
        page.click('[data-app-id=drive]')
        assert self.wait(lambda: self.drive().evaluate('!!window.__ufFileTabs')), "Drive's script did not start"
        page.wait_for_timeout(1500)

    def start_page(self, kind):
        """Our start page, filled in as the editor's server does."""
        quoted = lambda value: json.dumps(value).replace('"', '&quot;')  # noqa: E731
        info = {'BaseFileName': 'File.' + FILES[kind][0], 'UserFriendlyName': 'Asha', 'UserId': 'a', 'UserCanWrite': True, 'PostMessageOrigin': 'https://drive.example.com'}
        text = (ROOT / 'integrations/onlyoffice/editor-wopi.ejs').read_text('utf-8')
        for mark, value in (('<%= key %>', 'k'), ('<%= JSON.stringify(fileInfo) %>', quoted(info)), ('<%= JSON.stringify(queryParams) %>', '{}'),
                            ('<%= JSON.stringify(userAuth) %>', quoted({'mode': 'edit', 'wopiSrc': 'https://office.example.com/x'})),
                            ('<%= JSON.stringify(docs_api_config) %>', '{}'), ('<%- apiQuery %>', ''), ('<%= documentType %>', kind), ('<%= token %>', '')):
            text = text.replace(mark, value)
        text = re.sub(r'<%= typeof statusCode.*?%>', '', text)
        assert '<%' not in text, 'a mark of the start page this trial does not know'
        return text

    def answer(self, route):
        at = urllib.parse.urlparse(route.request.url)
        document = route.request.resource_type == 'document'
        mine = self.headers if at.netloc == 'office.example.com' else {}

        def give(body, kind='text/html; charset=utf-8', status=200):
            route.fulfill(status=status, body=body, headers={'content-type': kind, **mine})
        if at.path == '/uf-workspace.js':
            return give(self.pages['workspace'], 'text/javascript')
        if at.netloc == 'drive.example.com':
            return give(self.pages['drive']) if document else give('', status=404)
        if at.netloc == 'office.example.com':
            return self.office(re.sub(r'^/10\.0\.0-[^/]*', '', at.path).lstrip('/'), give)
        if 'place_holder' in at.path:
            return give(self.pages['whole'].replace('</head>', '<script defer src="/uf-session.js"></script></head>', 1))
        if at.path == '/uf-session.js':
            return give(self.pages['session'], 'text/javascript')
        if '/api/' in at.path:
            message = {'authenticated': True} if 'session_status' in at.path else wc.HOME if 'inbox.home' in at.path else {'items': []}
            return give(json.dumps({'message': message}), 'application/json')
        if document:
            return give(wc.APP_PAGE)
        return give(wc.INBOX, 'text/javascript') if 'inbox.js' in at.path else give('', status=404)

    def office(self, path, give):
        if path.startswith('hosting/wopi/'):
            return give(self.start_page(path.split('/')[2]))
        if path == 'busy':
            return give('<!doctype html><script>setTimeout(()=>{const end=performance.now()+6000;while(performance.now()<end);},1500)</script>')
        if path.startswith('downloadfile/'):
            return give((self.editor / 'document-templates/new/en-US/new.pdf').read_bytes(), 'application/pdf')
        if path.startswith('opened/'):
            kind = path.split('/')[3]
            if kind == 'cell':      # the editor's own empty workbook, in its own format
                text = (self.editor / 'sdkjs/cell/sdk-all.js').read_text('utf-8', 'replace')
                return give(re.search(r'return"(XLSY;v2;[^"]+)"', text).group(1), 'application/octet-stream')
            if kind == 'word':      # an empty text in the editor's own format: no table at all
                return give('DOCY;v5;1;AA==', 'application/octet-stream')
            return give((self.editor / 'document-templates/new/en-US/new.pdf').read_bytes(), 'application/octet-stream')
        if path.endswith('api/documents/api.js'):
            return give((self.editor / 'web-apps/apps/api/documents/api.js.tpl').read_text('utf-8'), 'text/javascript')
        if path.endswith('socket.io.min.js'):
            return give(SERVER, 'text/javascript')
        if path.endswith('AllFonts.js'):
            return give(FONTS, 'text/javascript')
        if path.startswith('fonts/') and FONT:
            return give(FONT.read_bytes(), 'application/octet-stream')
        file = self.editor / path
        if '..' in path or not file.is_file():
            return give('', status=404)
        body = file.read_bytes()
        return give(body.replace(b'<head>', b'<head>' + WATCH.encode(), 1) if path.endswith('main/index.html') else body, MIME.get(file.suffix, 'application/octet-stream'))

    def wait(self, true, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if true():
                    return True
            except Exception:  # noqa: BLE001 - a frame that is just loading
                pass
            self.page.wait_for_timeout(100)
        return False

    def drive(self):
        return next(f for f in self.page.frames if f.name == 'place-holder-drive')

    def editors(self):
        return [f for f in self.page.frames if f.name == 'frameEditor']

    def tab(self, n):
        self.page.click('#ph-filetabs .ph-ftab-name >> nth=%d' % n)
        self.page.wait_for_timeout(400)

    def open(self, n):
        self.drive().click('#f%d' % n)
        return self.wait(lambda: len(self.editors()) == n and self.editors()[-1].evaluate(OPENED), 40)

    def step(self, name, good, more=''):
        self.good = getattr(self, 'good', True) and bool(good)
        print('  ', 'ok  ' if good else 'FAIL', name, more, flush=True)


def documents(browser, editor, kinds, headers, pictures, name):
    """Two documents: open, type, copy from one to the other, save, and the Desk meanwhile."""
    t = Trial(browser, editor, kinds, headers)
    page = t.page
    t.step('the first opens (%s)' % kinds[0], t.open(1))
    page.wait_for_timeout(2500)
    if kinds[0] != 'pdf':
        page.mouse.click(640, 450)
        page.keyboard.type('Plan')
        page.keyboard.press('Enter')
        page.wait_for_timeout(500)
        page.keyboard.press('ArrowUp')
        if kinds[0] == 'word':
            page.keyboard.press('Control+a')
        page.keyboard.press('Control+c')
        page.wait_for_timeout(500)
        page.keyboard.press('Control+s')
        t.step('it saves', t.wait(lambda: t.editors()[0].evaluate('SAVED') > 0, 10))
    t.tab(0)
    t.step('the second opens (%s)' % kinds[1], t.open(2))
    page.wait_for_timeout(2500)
    if 'pdf' not in kinds:
        page.mouse.click(640, 450)
        page.keyboard.press('Control+v')
        page.wait_for_timeout(1500)
        page.keyboard.press('Control+s')
        t.step('saved', t.wait(lambda: t.editors()[1].evaluate('SAVED') > 0, 10))
        if kinds[1] == 'cell':      # what stands in the cell now, as its line above the sheet shows it
            t.step('pasted from the first', t.editors()[1].evaluate("(e=>(e.value||e.textContent||'').trim())(document.getElementById('ce-cell-content'))") == 'Plan')
        else:
            page.keyboard.press('Control+a')
            page.wait_for_timeout(500)
            t.step('pasted from the first', 'Plan' in (t.editors()[1].evaluate('Asc.editor.asc_GetSelectedText()') or ''))
    if pictures:
        page.screenshot(path=str(pictures / ('%s-%s.png' % ('-'.join(kinds), name))))
    page.keyboard.press('Alt+Space')
    page.wait_for_timeout(400)
    t.step("the Desk's box opens from the document", page.evaluate("!!document.querySelector('dialog#ph-commands[open]')"))
    page.keyboard.press('Escape')
    page.evaluate('FOCUS=0')
    page.wait_for_timeout(3000)
    t.step('no focus fight', page.evaluate('FOCUS') <= 1)
    t.step('no page errors, no dialogs', not t.errors and not t.dialogs, str((t.errors + t.dialogs)[:3]))
    print('       the Desk stood still for', page.evaluate('GAPS'), 'ms')
    page.context.close()
    return t.good


def busy(browser, editor, headers):
    """A document that is busy for 6 seconds, and a click in the Desk's bar meanwhile. Seconds until the Desk answers."""
    t = Trial(browser, editor, ['cell'], headers)
    t.drive().evaluate("document.body.insertAdjacentHTML('beforeend','<iframe src=\"https://office.example.com/busy\"></iframe>')")
    t.page.wait_for_timeout(2300)
    start = time.time()
    t.page.mouse.click(1000, 20)
    t.page.evaluate('1')
    took = time.time() - start
    t.page.context.close()
    return took


def main(args):
    editor, pictures = Path(args[0]), Path(args[1]) if len(args) > 1 else None
    good = True
    with wc.sync_playwright() as play:
        for name, headers in (('without', {}), ('with', office_headers())):
            browser = play.chromium.launch(executable_path=wc.CHROME, headless=True)
            print(name, 'the header', headers)
            took = busy(browser, editor, headers)
            print('   the Desk answered beside a busy document after %.1f s' % took)
            good = good and (took < 1 if headers else took > 1)
            for kinds in (['cell', 'cell'], ['word', 'word'], ['word', 'cell'], ['pdf', 'word']):
                good = documents(browser, editor, kinds, headers, pictures, name) and good
            browser.close()
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
