// The name over the outside websites looks as the Desk's own does: one picture, written twice, because the two pages share no file. Written with AI assistance (Claude).
'use strict';
const test = require('node:test'), assert = require('node:assert'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');

const block = p => { const s = fs.readFileSync(path.join(__dirname, p), 'utf8').replace(/\r/g, ''), at = s.indexOf('/* One tile, twice the text'), end = s.indexOf('/* NAME-ON-SCREEN-END */'); assert.ok(at > 0 && end > at, p); return s.slice(at, end).trim(); };
const ours = block('../../pages/mark.js'), desk = block('../../../../../erpnext_drive_integrations/www/place_holder.html');

test('one picture of the name for the Desk and the outside window', () => {
  assert.equal(ours, desk);
  const run = text => vm.runInNewContext(`${text}\n;((text, one, half, W, H) => { const both = nameHalves(text), fit = nameFit(one, half, W, H); return JSON.stringify([fit, nameTile(fit.two ? both : text, 1, fit.width, fit.scale)]); })`);
  const [a, b] = [run(ours), run(desk)], line = 'A. Person \u00b7 28 Dec 2026 \u00b7 11:38';
  for (const [one, half] of [[262.4, 150], [700, 430], [1300, 1100]]) for (const [W, H] of [[360, 640], [640, 378], [1280, 720]]) assert.equal(a(line, one, half, W, H), b(line, one, half, W, H));
  assert.match(a(line, 262.4, 150, 1280, 720), /"x":0,"y":0.*width=\\"523\\" height=\\"360\\".*opacity=\\"0\.07\\"/, 'an ordinary window');
  assert.match(a(line, 1300, 1100, 360, 640), /"two":true,"scale":0\.\d/, 'a narrow one: two lines, smaller letters');
});
