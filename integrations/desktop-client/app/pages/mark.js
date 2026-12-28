// The name of the person and the time, faintly over the outside websites: the same tile as the Desk's own (nameTile in
// www/place_holder.html), so both look alike. The app says the line. Written with AI assistance (Claude).
'use strict';
(() => {
  const wc = window.wcPage, el = document.getElementById('mark');
  if (!wc) return;
  function tile(text, strength, width) {
    const w = Math.ceil(width) + 260, h = Math.max(360, Math.ceil(width * .342) + 170), safe = text.replace(/[&<>"']/g, (c) => '&#' + c.charCodeAt(0) + ';').replace(/\p{Cc}/gu, ' ');
    let out = '';
    for (const x of [-w, 0, w]) for (const y of [-h, 0, h]) for (const [a, b] of [[w / 4, h / 4], [w * 3 / 4, h * 3 / 4]]) out += `<text x="${x + a}" y="${y + b}" transform="rotate(-20 ${x + a} ${y + b})">${safe}</text>`;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><g opacity="${{1: .07, 2: .13, 3: .22}[strength] || .07}" font-family="system-ui,sans-serif" font-size="16" font-weight="600" text-anchor="middle" fill="#000" stroke="#fff" stroke-width="2.5" stroke-linejoin="round" paint-order="stroke">${out}</g></svg>`;
  }
  const pen = document.createElement('canvas').getContext('2d');
  let last = '';
  async function show(state) {
    const {name = '', strength = 1} = state || {};
    last = name + strength;
    if (!name) { el.style.backgroundImage = ''; return; }
    pen.font = '600 16px system-ui,sans-serif';
    const img = new Image(), mine = last;
    img.src = 'data:image/svg+xml,' + encodeURIComponent(tile(name, strength, pen.measureText(name).width));
    try { await img.decode(); } catch { return; }      // the one before stays; without one the websites stay covered
    if (mine !== last) return;
    el.style.backgroundImage = `url("${img.src}")`;
    wc.act('drawn');
  }
  wc.on('state', show);
  Promise.resolve(wc.state()).then(show);
})();
