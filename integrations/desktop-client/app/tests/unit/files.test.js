// Files taken from the engine's answers, with a stand-in for its developer interface; and what a start deletes.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { Files } = require('../../src/files.js');
const win = require('../../src/win.js');

test('the folder for what a download leaves: one file that cannot go keeps no other one', () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-drop-')), held = path.join(folder, 'b');
  for (const n of ['a', 'b', 'c']) fs.writeFileSync(path.join(folder, n), 'x');
  fs.mkdirSync(path.join(folder, 'd')); fs.writeFileSync(path.join(folder, 'd', 'e'), 'x');
  assert.equal(win.emptyFolder(folder, f => { if (f === held) throw new Error('EBUSY'); fs.rmSync(f, { recursive: true }); }), 1);
  assert.deepEqual(fs.readdirSync(folder), ['b']);
  assert.equal(win.emptyFolder(folder), 0);
  assert.deepEqual(fs.readdirSync(folder), []);
  fs.rmdirSync(folder);
  assert.equal(win.emptyFolder(folder), 0, 'no folder, nothing in it');
});

const turn = () => new Promise(done => setImmediate(done));

test('each file keeps what was said when it was asked for', async () => {
  const debug = new EventEmitter(), wc = new EventEmitter(), waiting = {}, got = [];
  debug.sendCommand = (method, p) => {
    if (method === 'Fetch.takeResponseBodyAsStream') return Promise.resolve({ stream: p.requestId });
    if (method === 'IO.read') return new Promise(done => { waiting[p.handle] = () => done({ data: p.handle, eof: true }); });
    return Promise.resolve({});
  };
  wc.debugger = debug;
  let now = 1;
  new Files(wc, { may: () => ({ turn: now }), file: (f, asked) => got.push([f.name, asked.turn]), failed: () => got.push('failed'), lost() {} });
  const comes = id => debug.emit('message', null, 'Fetch.requestPaused', { requestId: id, request: { url: 'https://a.example/' + id }, responseStatusCode: 200, responseHeaders: [{ name: 'Content-Disposition', value: `attachment; filename="${id}"` }] });
  comes('before');
  await turn();
  now = 2;      // a sign-out, and the next person asks for one of their own
  comes('after');
  for (let i = 0; i < 5; i++) await turn();
  waiting.after();
  waiting.before();
  for (let i = 0; i < 10; i++) await turn();
  assert.deepEqual(got, [['after', 2], ['before', 1]]);
});

test('a start deletes what a person left who signed out, and old copies of opened files in any case', () => {
  const data = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-left-')), desk = path.join(data, 'browser', 'Partitions', 'desk');
  const fill = () => { for (const f of ['Cache/a', 'Code Cache/b', 'Local Storage/c']) { fs.mkdirSync(path.dirname(path.join(desk, f)), { recursive: true }); fs.writeFileSync(path.join(desk, f), 'x'); } };
  assert.equal(win.clearLeft(data), false, 'the first start ever');
  assert.equal(win.marked(data), false);
  fill();
  assert.equal(win.clearLeft(data), true);
  assert.deepEqual(fs.readdirSync(desk), ['Local Storage'], 'the sign-in stays over a restart');
  win.markOut(data);
  fill();
  assert.equal(win.clearLeft(data), false);
  assert.ok(!fs.existsSync(desk));
  win.markIn(data);
  fill();
  assert.equal(win.clearLeft(data), true, 'somebody is in again');
  fs.rmSync(data, { recursive: true });
});

test('everything is asked for at once: a page load that has begun holds the answers back', async () => {
  const debug = new EventEmitter(), wc = new EventEmitter(), said = [], answers = [];
  Object.assign(debug, { isAttached: () => false, attach() {}, sendCommand(m) { said.push(m); return new Promise(done => answers.push(done)); } });
  Object.assign(wc, { debugger: debug, isDestroyed: () => false });
  const files = new Files(wc, { chooser() {}, locks: 'x' });
  let ready = false;
  const start = files.start().then(() => { ready = true; });
  await files.sent;
  for (const m of ['Page.setInterceptFileChooserDialog', 'Page.addScriptToEvaluateOnNewDocument', 'Fetch.enable', 'Target.setAutoAttach']) assert.ok(said.includes(m), m);
  assert.equal(ready, false);
  for (const done of answers) done({});
  await start;
});
