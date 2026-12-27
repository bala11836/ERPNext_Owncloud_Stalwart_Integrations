'use strict';
// The Web window's clearing, with a stand-in for the engine: src/outside.js itself, no window and no network. Written with AI assistance (Claude).
const test = require('node:test'), assert = require('node:assert');
const path = require('node:path'), Module = require('node:module'), { EventEmitter } = require('node:events');

const sessions = [], views = [];
let clears = () => Promise.resolve(), way = () => Promise.resolve();
const nothing = () => {}, wait = ms => new Promise(d => setTimeout(d, ms));
const makeSession = name => Object.assign(new EventEmitter(), {
  name, cleared: 0, webRequest: { onBeforeRequest: nothing, onBeforeSendHeaders: nothing, onHeadersReceived: nothing },
  setProxy() { return way(); }, setSpellCheckerEnabled: nothing, setDownloadPath: nothing, registerPreloadScript: nothing, setPermissionRequestHandler: nothing, setPermissionCheckHandler: nothing, setDisplayMediaRequestHandler: nothing,
  clearData() { this.cleared++; return clears(this); }, clearStorageData: async () => {}, clearCache: async () => {}, clearAuthCache: async () => {}, clearHostResolverCache: async () => {}, closeAllConnections: async () => {},
});
class View {
  constructor({ webPreferences }) {
    this.session = webPreferences.session;
    this.webContents = Object.assign(new EventEmitter(), { loaded: [], gone: false, isDestroyed() { return this.gone; }, close() { this.gone = true; this.emit('destroyed'); }, async loadURL(a) { this.loaded.push(a); }, setWebRTCIPHandlingPolicy: nothing, setWindowOpenHandler(h) { this.asks = h; } });
    views.push(this);
  }
}
const ipcMain = new EventEmitter();
const engine = { WebContentsView: View, dialog: {}, ipcMain, session: { fromPartition(name) { let s = sessions.find(x => x.name === name); if (!s) sessions.push(s = makeSession(name)); return s; } } };
const load = Module._load;
Module._load = function (name, ...more) {
  if (name === 'electron') return engine;
  if (name === './files.js') return { Files: class { sent = Promise.resolve(); async start() {} end() {} }, again: async () => null };
  return load.call(this, name, ...more);
};
const { Outside } = require('../../src/outside.js');

const bank = { id: 'bank', name: 'Example Bank', url: 'https://bank.example.net/', hosts: ['bank.example.net'], media: false, upload: false, download: false };
async function make(t) {
  sessions.length = views.length = 0;
  clears = way = () => Promise.resolve();
  ipcMain.removeAllListeners();
  const log = [], o = new Outside({ config: { hostNames: [], deskHost: 'erp.example.com', sites: [] }, log: x => log.push(x), layout: nothing, tell: nothing, removeView: nothing, emptyDrop: nothing, calm: () => true, window: () => null, onKey: nothing, fit: nothing },
    { never: path.join(__dirname, '../../../../../erpnext_drive_integrations/thinclient_sessions/web_never.json'), dropFolder: '.' });
  await o.start();
  t.after(() => o.filter.stop());
  const opens = async () => { assert.ok(o.setSites([bank])); assert.equal(o.open('bank'), ''); await wait(20); return views[views.length - 1]; };
  return { o, log, opens };
}

test('the next person never gets the session of the last one, however long its clearing takes', async t => {
  const { o, opens } = await make(t);
  const first = await opens();
  let done = false;
  clears = () => wait(300);
  const wiped = o.wipe().then(() => { done = true; });
  const second = await opens();
  assert.notEqual(second.session, first.session);
  assert.ok(first.webContents.gone && !done && second.webContents.loaded.length === 1);
  await wiped;
  assert.equal(first.session.cleared, 1);
  assert.equal(second.session.cleared, 0, 'and what the next one does stays');
  assert.equal(ipcMain.listenerCount('wc-dialog'), 1, 'its questions are answered once');
});

test('a clearing that fails is said, and tried again until it is done', async t => {
  const { o, log, opens } = await make(t);
  const { session } = await opens();
  clears = () => Promise.reject(new Error('no'));
  await assert.rejects(o.wipe());
  assert.ok(log.includes('web: what the websites kept is not cleared'), log.join('\n'));
  await assert.rejects(o.wipe());
  clears = () => Promise.resolve();
  await o.wipe();
  await o.wipe();
  assert.equal(session.cleared, 3);
});

test('one that never ends does not say that it is done', async t => {
  const { o, opens } = await make(t);
  await opens();
  clears = () => new Promise(() => {});
  assert.equal(await Promise.race([o.wipe().then(() => 'done'), wait(100).then(() => 'waits')]), 'waits');
});

test('a page that is being closed opens no window', async t => {
  const { o, opens } = await make(t);
  const { webContents } = await opens(), asks = () => webContents.asks({ url: 'https://bank.example.net/more' }).action;
  assert.equal(asks(), 'allow');
  o.close('bank');
  assert.equal(asks(), 'deny');
  await opens();
  assert.equal(asks(), 'deny', 'also when the site is open again');
});

test('a session that nobody used stays, and a website waits for its way out', async t => {
  const { o, opens } = await make(t);
  await o.wipe();
  await o.wipe();
  assert.equal(sessions.length, 1);
  await opens();
  let ready;
  way = () => new Promise(d => { ready = d; });
  await o.wipe();
  const view = await opens();
  assert.deepEqual(view.webContents.loaded, [], 'nothing goes around the filter');
  ready();
  await wait(20);
  assert.equal(view.webContents.loaded.length, 1);
  way = () => Promise.reject(new Error('no'));
  await o.wipe();
  assert.deepEqual((await opens()).webContents.loaded, []);
});
