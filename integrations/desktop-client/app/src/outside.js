// The outside websites: a part of the window below the Desk's bar, with a row of tabs of our own (CONTRACT.md 16). A session of its
// own in memory, and a new one for the next person; its only way out is the filter (web.js). It tells the Desk what happened and decides no text.
'use strict';
const path = require('node:path');
const crypto = require('node:crypto');
const { WebContentsView, dialog, session, ipcMain } = require('electron');
const { fileName, originOf, parseAddress } = require('./core.js');
const { Sites, Filter, readNever, isFileAnswer, carried, typed, resultOf, noSearch, styleOf, askAddress, fromAddress, Questions, LOCKS, SANDBOX } = require('./web.js');
const { Files, again } = require('./files.js');
const { readWhole } = require('./win.js');

const HAND_MOST = 60000;      // milliseconds a page has to take a file
const TABS_MOST = 100;      // more than there are sites is not work
const CLICK = 5000;      // milliseconds after a click or key in which a page may lead away to a website that is not on the list
const ANSWER_FOR = 20000;      // milliseconds the Desk has to answer a question for a website, and its list to come after a yes
const TITLE_MOST = 80;      // characters of a tab's name for the Desk
const GIVEN_FOR = 10 * 60000;      // milliseconds a file picked from Drive waits for the website's question, and the other way round

// A tab: {key, site, views, questions, page}. key: the site's id, or "new.1" for one that began with an address typed by hand. page: our own page in it
// (pages/web.html), null while a website is in front: {n, kind: 'new', address, wrong} the box (wrong: how often what was typed was no address), or {n, kind: 'ask', url, from, typed, state, ask} the
// question for a website that is not on the list. Its state: form, sending, opening, sent, never, too_many, failed, unanswered.
// app: {config, tell(event, bytes), log, layout(), front(view), onKey(wc, e, input), hasClick(wc)}
class Outside {
  #tabs = []; #active = ''; #given = null; #wants = null; #used = false; #old = new Set(); #number = 0; #way = null;
  shown = false;
  #talk = null;
  constructor(app, { never, dropFolder }) {
    this.app = app;
    this.dropFolder = dropFolder;
    this.sites = new Sites(readNever(readWhole(never, 1 << 20) || ''), [...app.config.hostNames, app.config.deskHost, ...app.config.sites.map(s => parseAddress(s).host)]);
    if (!this.sites.never) app.log('web: the list of what is never allowed is missing or damaged, so nothing opens');
    this.filter = new Filter(this.sites, { ...app.filter, blocked: () => app.log('web: an address was refused') });
  }

  async start() {
    await this.filter.start();
    this.#fresh();
    ipcMain.on('wc-dialog', (e, kind, text) => { this.#ask(e.sender, e.senderFrame, kind === 'confirm', String(text)).then(yes => { try { e.returnValue = yes; } catch { /* the page has gone */ } }); });
    ipcMain.on('wc-upload-stopped', e => { if (e.senderFrame && this.#has(e.sender)) this.#uploadOff(this.sites.of(e.senderFrame.url)); });
    await this.#way;
  }

  // The websites' session: each person gets one that nobody had before.
  #fresh() {
    const s = this.session = session.fromPartition('wc-web-' + ++this.#number, { cache: false });      // no "persist:": memory only
    this.#used = false;
    this.#way = s.setProxy(this.filter.rules);
    this.#way.catch(() => this.app.log('web: the filter could not be set, so nothing opens'));
    s.setSpellCheckerEnabled(false);
    s.setDownloadPath(this.dropFolder);
    for (const f of ['preload-common.js', 'preload-web.js']) s.registerPreloadScript({ type: 'frame', filePath: path.join(__dirname, f) });

    s.webRequest.onBeforeRequest((d, answer) => {
      if (/^(?:devtools|data|blob|about|chrome-extension):/i.test(d.url)) return answer({});
      const page = d.resourceType === 'mainFrame' || d.resourceType === 'subFrame';
      if (d.resourceType === 'mainFrame' && d.webContents) d.webContents.asked = d.method;
      const style = styleOf(d.url, d.resourceType, d.webContents ? d.webContents.getURL() : '');
      if (style && this.sites.of(style)) return answer({ redirectURL: style });
      if (!this.sites.of(d.url.replace(/^ws/i, 'http'))) { if (page) this.#blocked(d.webContents, d.url, d.resourceType === 'mainFrame'); return answer({ cancel: true }); }
      // A page waits until the questions for files in its window are watched.
      const go = () => { if (page && d.webContents && d.webContents.files) d.webContents.files.sent.then(() => answer({})); else answer({}); };
      if (!d.uploadData) return go();
      const from = this.#siteOfFrame(d);
      if (from && from.upload) return go();
      const what = carried(d.uploadData);
      if (!what) return go();
      if (what === 'file') this.#uploadOff(from); else this.app.log('web: bytes of a page were not sent');
      answer({ cancel: true });
    });
    // A site's own worker could answer in the server's place, and then nothing below is said to the engine.
    s.webRequest.onBeforeSendHeaders((d, answer) => answer({ cancel: Object.keys(d.requestHeaders).some(k => k.toLowerCase() === 'service-worker') }));
    // Without the tick a file is stopped before the engine takes it for a download, and the page has every right but that one.
    s.webRequest.onHeadersReceived((d, answer) => {
      if (d.resourceType !== 'mainFrame' && d.resourceType !== 'subFrame') return answer({});
      const site = this.sites.of(d.url), headers = { ...d.responseHeaders };
      // A window that a page opened has that page's limits; the engine would refuse it a page that wants no opener.
      if (d.resourceType === 'mainFrame' && d.webContents && d.webContents.opened) for (const k of Object.keys(headers)) if (/^cross-origin-opener-policy/i.test(k)) delete headers[k];
      const may = site && site.download;
      if (!may && isFileAnswer(headers, true) && d.statusCode < 300) { this.#downloadOff(site); return answer({ statusLine: 'HTTP/1.1 204 No Content', responseHeaders: {} }); }
      const name = Object.keys(headers).find(k => k.toLowerCase() === 'content-security-policy') || 'Content-Security-Policy';
      headers[name] = [...[].concat(headers[name] || []), may ? SANDBOX + ' allow-downloads' : SANDBOX];
      answer({ responseHeaders: headers });
    });
    const may = (permission, address, media) => {
      const site = this.sites.of(address);
      if (!site) return false;
      // An empty list is a picture of the screen, asked for the old way. The screen is for our own Chat only.
      if (permission === 'media') return site.media && media.length > 0 && media.every(m => m === 'audio' || m === 'video');
      return permission === 'speaker-selection' ? site.media : permission === 'fullscreen' || permission === 'clipboard-sanitized-write';
    };
    s.setPermissionRequestHandler((wc, permission, answer, d) => {
      const yes = may(permission, d.requestingUrl || '', d.mediaTypes || []);
      if (yes && permission === 'media' && wc) wc.captures = true;
      answer(yes);
    });
    s.setPermissionCheckHandler((wc, permission, origin, d) => may(permission, (d && d.requestingUrl) || origin || '', d && d.mediaType ? [d.mediaType] : []));
    s.setDisplayMediaRequestHandler((q, answer) => { this.app.log('web: the screen was refused'); answer(null); });
    s.on('will-download', (e, item, wc) => {
      const address = item.getURL(), name = item.getFilename(), tab = wc && this.#tabOf(wc), site = tab ? this.sites.of(wc.getURL()) || this.sites.of(address) : null;      // a new window that is a file has no page yet
      e.preventDefault();
      this.app.emptyDrop();
      if (!site || !site.download) return this.#downloadOff(site);
      if (!/^blob:/i.test(address) && !this.sites.of(address)) return this.#downloadOff(site);
      again(s, address, wc).then(f => { if (f && this.#tabs.includes(tab)) this.#took(site, name, f.bytes); }, () => {});
    });
  }

  // alert and confirm of the page in front, as the engine shows them: its text, OK, Cancel. The title says which website speaks: the host of the
  // page's real origin (a page that a site made itself has none in its address), else of the site that the administrator listed.
  #host(wc, frame) {
    const tab = this.#tabOf(wc), site = tab && this.sites.get(tab.site), a = parseAddress((frame && frame.origin) || '') || parseAddress((site && site.url) || '');
    return a ? a.host : '';
  }
  #mayAsk(wc) { const front = this.front; return !!front && front.webContents === wc && this.app.calm(); }
  async #ask(wc, frame, confirm, text) {
    const tab = this.#tabOf(wc), title = this.#host(wc, frame);
    if (this.#talk || !tab || !title || !tab.questions.may || !this.#mayAsk(wc)) return false;
    const stop = new AbortController(), gone = () => stop.abort();
    this.#talk = { wc, stop };
    tab.questions.asked();
    wc.once('destroyed', gone);
    try {
      const r = await dialog.showMessageBox(this.app.window(), { type: 'none', title, message: text.slice(0, 2000), buttons: confirm ? ['OK', 'Cancel'] : ['OK'], defaultId: 0, cancelId: confirm ? 1 : 0, noLink: true, signal: stop.signal });
      return r.response === 0 && !stop.signal.aborted;
    } catch { return false; } finally { this.#talk = null; if (!wc.isDestroyed()) wc.off('destroyed', gone); }
  }
  // Something of ours came to the front, or the window went away: the site's question goes, and the site hears no.
  look() { if (this.#talk && !this.#mayAsk(this.#talk.wc)) this.#talk.stop.abort(); }

  #has(wc) { return this.#tabs.some(t => t.views.some(v => v.webContents === wc)); }
  has(wc) { return !!wc && this.#has(wc); }
  #tabOf(wc) { return this.#tabs.find(t => t.views.some(v => v.webContents === wc)); }
  #siteOfFrame(d) { return this.sites.of((d.frame && d.frame.url) || d.referrer || '') || (d.webContents ? this.sites.of(d.webContents.getURL()) : null); }

  // The log and "blocked" only ever get a host name: an address carries names and tokens.
  // A frame inside a page is refused without a word: nobody asked for it. A click that leads the tab itself to a website that is not on the list shows
  // our question in that tab, one for each click; what a page's script does by itself is only told to the Desk.
  #blocked(wc, address, main) {
    if (main && wc) address = resultOf(address, wc.getURL()) ?? address;
    this.app.log(main ? 'web: blocked' : 'web: a frame was refused');
    if (!main) return;
    const tab = wc && this.#tabOf(wc), url = askAddress(address);
    if (tab && tab.page) return;      // one question at a time; what its page does behind it changes nothing
    if (tab && url) {
      const from = this.#began(wc) ? '' : fromAddress(wc.getURL()), clicked = tab.clicked && Date.now() - tab.clicked < CLICK, first = !wc.opened && !from;
      const to = this.sites.listed(url);
      if (clicked) tab.clicked = 0;
      if (clicked && to) { setImmediate(() => { if (!wc.isDestroyed()) wc.loadURL(to).catch(() => {}); }); return; }
      if ((clicked || first) && !to) {
        this.#question(tab, url, from || fromAddress(((tab.views[0] || {}).webContents || { getURL: () => '' }).getURL()), false);
        // A new window, or a tab that has nothing to show yet, has no page to come back to.
        if (!from) setImmediate(() => { const v = tab.views.find(x => x.webContents === wc); if (v) this.#drop(v); });
        return;
      }
    }
    const a = parseAddress(address);
    if (a) this.app.tell({ type: 'blocked', host: a.host });
  }
  #began(wc) { const at = wc.getURL(); return !at || at === 'about:blank'; }
  #uploadOff(site) { this.app.log('web: an upload was refused'); this.app.tell({ type: 'upload-off', site: site ? site.id : '' }); }
  #downloadOff(site) { this.app.log('web: a download was refused'); this.app.tell({ type: 'download-off', site: site ? site.id : '' }); }
  #took(site, name, bytes) { this.app.log('web: a file for the Desk'); this.app.tell({ type: 'download', site: site.id, name: fileName(name) }, bytes); }

  // A link that names its target a file: without the tick the page has lost the right to save it, and says nothing.
  fileLink(frame) { const site = this.sites.of(frame.url); if (!site || !site.download) this.#downloadOff(site); }

  // A file a page made itself (preload-common.js).
  pageFile(wc, frame, name, bytes) {
    const site = this.sites.of(frame.url) || this.sites.of(originOf(frame.origin));
    if (!site || !site.download) return this.#downloadOff(site);
    if (bytes) this.#took(site, name, bytes);
  }

  setSites(list) {
    if (!this.sites.set(list)) return false;
    for (const t of [...this.#tabs]) { this.#listed(t); if (this.#tabs.includes(t) && t.page && t.page.state === 'opening') this.#go(t, t.page.url); }
    this.filter.recheck();
    if (this.#tabs.length) this.#said = '';      // a Desk that loaded again hears what is open
    this.#changed();
    return true;
  }

  // The site of a view's page; '' for an empty window. A page that a site made itself has the site's origin in its address.
  #siteAt(view) { const at = view.webContents.getURL().replace(/^blob:/i, ''); return !at || at === 'about:blank' ? '' : this.sites.of(at); }
  // The tab is the site of the page in front: its name, its rights and what the Desk hears go by that.
  #follow(tab) { const v = [...tab.views].reverse().find(x => this.#siteAt(x) !== ''), site = v && this.#siteAt(v); if (site) tab.site = site.id; else if (v || !tab.views.length) tab.site = ''; }
  // Every page that is off the list goes, and an empty window with the page that opened it.
  #listed(tab) {
    let stays = !!this.sites.get(tab.site);      // for a page that is still on its way
    for (const v of [...tab.views]) { const site = this.#siteAt(v); if (site !== '') stays = !!site; if (!stays) this.#drop(v); }
    if (this.#tabs.includes(tab)) this.#follow(tab);
  }

  // One tab for each site; a site that is open already comes to the front as it was. Returns '' or why not.
  open(id) {
    const site = this.sites.get(id);
    if (!site) { this.app.log('web: that site is not on the list'); return 'not_listed'; }
    if (!this.sites.of(site.url)) { this.app.log('web: that site is never allowed'); return 'never_allowed'; }
    this.shown = true;
    let tab = this.#tabs.find(t => t.site === id);
    if (!tab) { this.#tabs.push(tab = this.#tab(this.#tabs.some(t => t.key === id) ? 'new.' + ++this.#count : id, id)); this.#load(tab, site.url); }
    this.activate(tab.key);
    return '';
  }
  #tab(key, site) { return { key, site, views: [], questions: new Questions(), page: null, clicked: 0 }; }
  #load(tab, address) {
    const has = tab.views[tab.views.length - 1], wc = (has || this.#view(tab)).webContents;
    Promise.all([this.#way, has ? null : this.#ready(wc, true)]).then(() => { if (!wc.isDestroyed()) wc.loadURL(address).catch(() => {}); }, () => {});
  }

  // ---- a typed address, and the question for a website that is not on the list (CONTRACT.md 16) ----

  // The + at the end of the row. A tab whose box is still there is taken again.
  newTab() {
    let tab = this.#tabs.find(t => t.page && t.page.kind === 'new');
    if (!tab) {
      if (this.#tabs.length >= TABS_MOST) return;
      this.#tabs.push(tab = this.#tab('new.' + ++this.#count, ''));
      this.#box(tab, '');
    }
    this.activate(tab.key);
  }
  #count = 0;
  #box(tab, address) { this.#still(tab); tab.page = { n: ++this.#count, kind: 'new', address, wrong: 0 }; }
  get #asks() { const t = this.#tabs.find(x => x.key === this.#active); return this.shown && t && t.page ? t : null; }
  // What was typed in the box of the tab in front.
  go(text) {
    const tab = this.#asks;
    if (!tab || tab.page.kind !== 'new') return;
    const { url, own, words } = typed(text, (host, how) => this.sites.own(host, how)), search = words ? this.sites.search(words) : '';
    if (own && this.app.ownLink(own)) return this.close(tab.key);
    if (url) { if (!this.#go(tab, url)) this.#question(tab, url, '', true); } else if (search) this.#go(tab, search); else { tab.page.wrong++; this.app.log('web: what was typed is no address'); }
    this.#changed();
  }
  // Opens it in this tab, when it is on the list.
  #go(tab, url) {
    const to = this.sites.listed(url);
    if (!to) return false;
    this.#still(tab);
    tab.page = null;
    tab.site = this.sites.of(to).id;
    this.#load(tab, to);
    return true;
  }
  #question(tab, url, from, typed) {
    url = noSearch(url);
    this.#still(tab);
    const page = tab.page = { n: ++this.#count, kind: 'ask', url, from, typed, state: this.sites.mayAsk(url) ? 'form' : 'never', ask: '', late: null };
    this.#wants = null;
    // Asked for already, or allowed a moment ago? Only for an address the person typed: a website that leads somewhere sends nothing by that.
    if (typed && page.state === 'form') this.#say(tab);
    this.#changed();
  }
  // The person's reason, from the page in front.
  ask(reason) {
    const tab = this.#asks, page = tab && tab.page, why = reason.trim().slice(0, 300);
    if (!page || page.kind !== 'ask' || !['form', 'failed', 'unanswered'].includes(page.state) || !why) return;
    page.state = 'sending';
    this.#say(tab, why);
    this.#changed();
  }
  #say(tab, reason) {
    const page = tab.page, id = page.ask = crypto.randomUUID();
    page.reason = !!reason;
    this.#still(tab);
    // Nobody knows then whether it was sent: the page says so, and an answer that comes later still counts.
    page.late = setTimeout(() => { if (tab.page === page && page.state === 'sending') { page.state = 'unanswered'; this.#changed(); } }, ANSWER_FOR);
    if (this.app.tell({ type: 'ask', id, url: page.url, ...(page.from ? { from_url: page.from } : {}), ...(reason ? { reason } : {}) }) === false) this.answered(id, 'failed');
  }
  #still(tab) { if (tab.page) { clearTimeout(tab.page.late); tab.page.late = null; } }
  // The Desk's answer. Each question is answered once; an answer to any other counts for nothing.
  answered(id, state) {
    const tab = this.#tabs.find(t => t.page && t.page.ask && t.page.ask === id);
    if (!tab) { this.app.log('web: an answer to no question'); return; }
    const page = tab.page, sent = page.reason;
    this.#still(tab);
    page.ask = '';
    if (state === 'allowed') {
      if (this.#go(tab, page.url)) { this.#changed(); return; }
      page.state = 'opening';      // the Desk's list is on its way
      page.late = setTimeout(() => { if (tab.page === page) { page.state = 'form'; this.#changed(); } }, ANSWER_FOR);
    } else if (state === 'sent' || state === 'waiting') page.state = 'sent';
    else if (state === 'never' || state === 'not_address') page.state = 'never';
    else if (state === 'too_many') page.state = 'too_many';
    else page.state = sent && state === 'failed' ? 'failed' : 'form';      // without a reason nothing was to be sent
    this.#changed();
  }
  // Cancel: back to the website it came from, or to the box with the address still in it.
  askCancel() {
    const tab = this.#asks;
    if (!tab || tab.page.kind !== 'ask') return;
    this.#listed(tab);
    if (tab.views.length) { this.#still(tab); tab.page = null; } else if (tab.page.typed) this.#box(tab, tab.page.url); else { this.#end(tab); return; }
    this.#changed();
  }

  #view(tab, given) {
    this.#used = true;
    const view = new WebContentsView({ ...(given || {}), webPreferences: { ...((given && given.webPreferences) || {}), session: this.session, sandbox: true, contextIsolation: true, nodeIntegration: false, nodeIntegrationInSubFrames: true,
      webSecurity: true, focusOnNavigation: false, plugins: false, safeDialogs: true, disableBlinkFeatures: 'FileSystemAccess,FileSystemAccessLocal,DocumentPictureInPictureAPI' } });
    tab.views.push(view);
    // In the Desk's colour until the website is there, then white: a page may count on it. A window that a page opened may have its content at once.
    if (!given) { view.setBackgroundColor(this.app.ground()); view.webContents.on('did-navigate', (e, address) => { if (address !== 'about:blank') view.setBackgroundColor('#ffffff'); }); }
    const wc = view.webContents;
    wc.opened = !!given;
    wc.setWebRTCIPHandlingPolicy('disable_non_proxied_udp');
    wc.files = new Files(wc, {
      pdf: true,
      locks: LOCKS,
      may: address => { const site = this.sites.of(address); if (site && site.download) return true; this.#downloadOff(site); return false; },
      file: f => { const site = this.sites.of(f.address); if (site) this.#took(site, f.name, f.bytes); },
      failed: () => this.app.log('web: a file did not come through'),
      chooser: fill => this.#choose(wc, fill),
      lost: () => { this.app.log('web: a page was closed, its file questions could not be watched'); this.#drop(view); },
    });
    const stay = e => { if (e.url !== 'about:blank' && e.url !== 'about:srcdoc' && !/^blob:/i.test(e.url) && (!this.sites.of(e.url) || (e.isMainFrame && resultOf(e.url, wc.getURL()) !== null))) { e.preventDefault(); this.#blocked(wc, e.url, e.isMainFrame); } };
    wc.on('will-frame-navigate', stay);
    wc.on('will-redirect', stay);
    wc.on('will-attach-webview', e => e.preventDefault());
    wc.setWindowOpenHandler(d => {
      // A payment or sign-in page the site opens: over its own page, in its tab.
      if (d.url && d.url !== 'about:blank' && (!this.sites.of(d.url) || resultOf(d.url, wc.getURL()) !== null)) { this.#blocked(wc, d.url, true); return { action: 'deny' }; }
      if (!tab.views.includes(view) || tab.views.length >= 5) return { action: 'deny' };
      return { action: 'allow', createWindow: options => { const v = this.#view(tab, options); this.#ready(v.webContents); this.#changed(); return v.webContents; } };
    });
    wc.on('before-input-event', (e, input) => { if (input.type === 'keyDown' && !input.isAutoRepeat && (input.key === 'Enter' || input.key === ' ')) tab.clicked = Date.now(); this.app.onKey(wc, e, input); });
    wc.on('input-event', (e, input) => { if (/^(?:mouseDown|touchStart|pointerDown)$/.test(input.type)) { tab.questions.clicked(); tab.clicked = Date.now(); } });
    wc.on('render-process-gone', () => { this.app.log('web: a page ended by itself'); this.#drop(view); });
    wc.on('destroyed', () => this.#forget(view));
    // A video fills the site's own area, not the screen: with the tabs gone, a site could pass for the Desk.
    wc.on('leave-html-full-screen', () => this.app.fit());
    wc.on('page-title-updated', () => this.#changed());
    // The answer to a form is not loaded again: that would send the form once more, and this engine has no question for it.
    wc.on('did-navigate', () => { wc.captures = false; wc.formed = wc.asked === 'POST'; wc.asked = ''; if (tab.views.includes(view)) { this.#follow(tab); this.#changed(); } });
    for (const what of ['did-start-loading', 'did-stop-loading', 'did-navigate-in-page']) wc.on(what, () => { if (tab.views.includes(view)) this.#changed(); });
    wc.on('content-bounds-updated', e => e.preventDefault());
    return view;
  }
  #ready(wc, blank) { return wc.files.start(blank).catch(() => { this.app.log('web: a page was closed, its file questions could not be watched'); if (!wc.isDestroyed()) wc.close(); }); }

  #choose(wc, fill) {
    const tab = this.#tabOf(wc), site = tab && (this.sites.of(wc.getURL()) || this.sites.get(tab.site));
    if (!site || !site.upload) return this.#uploadOff(site);
    this.#wants = { wc, fill, site: site.id, at: Date.now() };
    if (this.#given && Date.now() - this.#given.at < GIVEN_FOR) return this.#hand();
    this.app.log('web: a page asks for a file');
  }
  // A file the person picked from Drive, for the page that asks or for the next one that will. Returns '' or why it was not taken;
  // the answer waits until the page that asks has it.
  give(name, bytes) {
    const asks = this.#wants && !this.#wants.wc.isDestroyed() && Date.now() - this.#wants.at < GIVEN_FOR;
    if (!asks && this.#tabs.length && !this.#tabs.some(t => (this.sites.get(t.site) || {}).upload)) { this.#uploadOff(this.sites.get((this.#tabs.find(t => t.key === this.#active) || {}).site)); return 'upload_off'; }
    this.#given = { name: fileName(name), bytes, at: Date.now() };
    return asks ? this.#hand() : '';
  }
  async #hand() {
    const file = this.#given, to = this.#wants;
    this.#given = this.#wants = null;
    const site = this.sites.get(to.site);
    if (!site || !site.upload) { this.#uploadOff(site); return 'upload_off'; }
    let timer;
    const ok = await Promise.race([to.fill(file).catch(() => false), new Promise(done => { timer = setTimeout(done, HAND_MOST, false); })]);
    clearTimeout(timer);
    if (!ok) { this.app.log('web: a file could not be given'); return 'failed'; }
    this.app.log('web: a file was given to a website');
    this.app.tell({ type: 'uploaded', site: to.site, name: file.name, size: file.bytes.length });
    return '';
  }

  activate(id) { if (id && !this.#tabs.some(t => t.key === id)) return; this.#active = id; this.#wants = null; this.#changed(); }
  // Whether a page got the microphone or the camera, in any tab: it may be in a call. The engine does not say when a page lets go of them, so it counts until the page is left.
  get captures() { return this.#tabs.some(t => t.views.some(v => v.webContents && !v.webContents.isDestroyed() && v.webContents.captures)); }
  // The Desk asks for a tab by its id. false: there is none.
  tab(id) { if (!this.#tabs.some(t => t.key === id)) return false; this.shown = true; this.activate(id); return true; }
  // Back, forward and reload of a tab. null: our own page is in it.
  #ways(tab) {
    const view = !tab.page && tab.views[tab.views.length - 1];
    if (!view || !view.webContents || view.webContents.isDestroyed()) return null;
    const wc = view.webContents, all = wc.navigationHistory, at = all.getActiveIndex(), to = i => i >= 0 && i < all.length() && !!this.sites.of((all.getEntryAtIndex(i) || { url: '' }).url);
    return { back: to(at - 1), forward: to(at + 1), loading: wc.isLoading(), reload: !wc.formed };
  }
  turn(key, what) {
    const tab = this.#tabs.find(t => t.key === key), ways = tab && this.#ways(tab);
    if (!ways) return;
    const wc = tab.views[tab.views.length - 1].webContents;
    if (what === 'reload') { if (ways.loading) wc.stop(); else if (ways.reload) wc.reload(); } else if (ways[what] === true) wc.navigationHistory[what === 'back' ? 'goBack' : 'goForward']();
  }
  show() { this.shown = true; this.#changed(); }
  hide() { this.shown = false; this.#changed(); }

  // The view in front in a tab: the page a site opened last, else the site itself.
  get front() { const t = this.#tabs.find(x => x.key === this.#active); return this.shown && t && !t.page && t.views.length ? t.views[t.views.length - 1] : null; }
  get views() { return this.#tabs.flatMap(t => t.views); }
  #name(t) { return t.page && t.page.kind === 'ask' ? parseAddress(t.page.url).host : (this.sites.get(t.site) || {}).name || ''; }
  // What stands on the tab, for the Desk's list of them: never what the website calls itself.
  #title(t) { return [...(this.#name(t) || 'New tab').replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\s]+/gu, ' ').trim()].slice(0, TITLE_MOST).join(''); }
  get state() {
    const tab = this.#tabs.find(t => t.key === this.#active) || {}, page = tab.page;
    return { active: this.#active, tabs: this.#tabs.map(t => ({ id: t.key, name: this.#name(t), n: t.page ? t.page.n : 0, ...this.#ways(t) })), sites: this.sites.list.map(({ id, name }) => ({ id, name })),
      page: page ? (page.kind === 'new' ? { n: page.n, kind: 'new', address: page.address, wrong: page.wrong } : { n: page.n, kind: 'ask', url: page.url, state: page.state, back: tab.views.length > 0 }) : null };
  }

  // The x on a tab: our question over a website first, then the page a site opened, then the site.
  close(key) {
    const tab = this.#tabs.find(t => t.key === key);
    if (!tab) return;
    if (tab.page && tab.views.length) { this.#still(tab); tab.page = null; this.#changed(); } else if (tab.views.length > 1 && this.sites.get(tab.site)) this.#drop(tab.views[tab.views.length - 1]); else this.#end(tab);
  }
  #end(tab) { this.#still(tab); tab.page = null; for (const v of [...tab.views]) this.#drop(v); this.#gone(tab); }
  #gone(tab) {
    const at = this.#tabs.indexOf(tab);
    if (at < 0) return;
    this.#tabs.splice(at, 1);
    if (!this.#tabs.length) this.shown = false;      // the last one: the Desk is in front again, as it does itself
    if (this.#active === tab.key) this.#active = (this.#tabs[at] || this.#tabs[at - 1] || { key: '' }).key;
    this.#changed();
  }
  #drop(view) { const wc = view.webContents; this.#forget(view); if (wc && !wc.isDestroyed()) { wc.files.end(); wc.close({ waitForBeforeUnload: false }); } }
  #forget(view) {
    const at = this.#tabs.findIndex(t => t.views.includes(view));
    if (at < 0) return;
    const tab = this.#tabs[at];
    this.app.removeView(view);
    tab.views.splice(tab.views.indexOf(view), 1);
    if (!tab.views.length && !tab.page) { this.#gone(tab); return; }
    this.#follow(tab);
    this.#changed();
  }
  #said = '';
  #changed() {
    this.app.layout();
    this.look();
    const tabs = this.#tabs.map(t => ({ site: t.site, active: t.key === this.#active, id: t.key, title: this.#title(t), current: t.key === this.#active })), now = JSON.stringify(tabs);
    if (now !== this.#said) { this.#said = now; this.app.tell({ type: 'tabs', tabs }); }
  }

  // The sign-out and a pause: every page goes, and what comes next has a new session, so nothing waits for the old one. What that kept is cleared
  // too: this ends when it is, also what an earlier call could not clear, and fails when the engine does not do it.
  wipe() {
    this.shown = false;
    this.#given = this.#wants = null;
    for (const t of [...this.#tabs]) this.#end(t);      // what was typed goes too
    this.sites.clear();
    this.filter.closeAll();
    if (this.#used) { this.#old.add(this.session); this.#fresh(); }
    return Promise.all([...this.#old].map(async s => {
      try {
        await Promise.all([s.clearData(), s.clearStorageData(), s.clearCache(), s.clearAuthCache(), s.clearHostResolverCache(), s.closeAllConnections()]);
        this.#old.delete(s);
      } catch (e) { this.app.log('web: what the websites kept is not cleared'); throw e; }
    }));
  }
  answer(info) { return this.filter.answer(info); }
}

module.exports = { Outside, ANSWER_FOR };
