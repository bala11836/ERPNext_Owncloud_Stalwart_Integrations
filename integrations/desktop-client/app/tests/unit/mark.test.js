// The name over the outside websites looks as the Desk's own does: one tile, written twice, because the two pages share no file. Written with AI assistance (Claude).
'use strict';
const test = require('node:test'), assert = require('node:assert'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');

const read = p => fs.readFileSync(path.join(__dirname, p), 'utf8');
function from(text, name) {
  const at = text.indexOf(`function ${name}(`), end = text.indexOf('</svg>`;', at) < 0 || name === 'nameTile' ? text.indexOf("</g></svg>';}", at) + 13 : text.indexOf('}', text.indexOf('</svg>`;', at)) + 1;
  assert.ok(at > 0 && end > at, name);
  return vm.runInNewContext(`(${text.slice(at, end)})`);
}

test('one tile for the Desk and the outside window', () => {
  const ours = from(read('../../pages/mark.js'), 'tile'), desk = from(read('../../../../../erpnext_drive_integrations/www/place_holder.html'), 'nameTile');
  for (const [text, width] of [['A. Person \u00b7 28 Dec 2026 \u00b7 11:38', 262.4], ['a<b>&"c\'\u0007', 40], ['x'.repeat(150), 1300]]) for (const strength of [1, 2, 3]) assert.equal(ours(text, strength, width), desk(text, strength, width));
  const [, w, h] = /width="(\d+)" height="(\d+)"/.exec(ours('A. Person', 1, 262.4));
  assert.deepEqual([w, h], ['523', '360']);
  assert.match(ours('x', 1, 1300), /width="1560" height="615"/);
});
