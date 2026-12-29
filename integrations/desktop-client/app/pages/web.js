// The outside websites' row of tabs, one for each open site, and their tiles (as the thin client's Web app). Everything from the
// list is put in as text. Written with AI assistance (Claude).
'use strict';
(() => {
  const wc = window.wcPage, strip = document.getElementById('tabs'), home = document.getElementById('home'), grid = document.querySelector('.grid'), own = document.getElementById('own');
  const HINT = 'Type or paste a website address', NEW = 'New tab';
  if (!wc) return;
  const make = (kind, name, text) => { const e = document.createElement(kind); e.className = name; if (text !== undefined) e.textContent = text; return e; };
  // Back and forward are arrows, reload a half circle with an arrow; while the page loads it stops that.
  const WAYS = [['back', 'Back', 'M12 4 6 10l6 6'], ['forward', 'Forward', 'm8 4 6 6-6 6'], ['reload', 'Reload', 'M4 10a6 6 0 0 1 10.6-3.9L16 8M16 3.5V8h-4.5']];
  function way([name, title, line]) {
    const b = make('button', 'way'), NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg'), path = document.createElementNS(NS, 'path');
    b.type = 'button';
    b.dataset.way = name;
    b.title = title;
    b.setAttribute('aria-label', title);
    svg.setAttribute('viewBox', '0 0 20 20');
    svg.setAttribute('aria-hidden', 'true');
    path.setAttribute('d', line);
    svg.append(path);
    b.append(svg);
    return b;
  }
  // A tab stays the same element: a page that loads says so while the mouse button is down on it.
  const tabsNow = new Map();
  function tab(t, active) {
    let b = tabsNow.get(t.id);
    if (!b) {
      tabsNow.set(t.id, b = make('div', 'tab'));
      b.setAttribute('role', 'tab');
      b.tabIndex = 0;
      b.dataset.site = t.id;
      const ways = make('span', 'ways'), x = make('button', 'close', '\u00d7');
      ways.append(...WAYS.map(way));
      x.type = 'button';
      b.append(ways, make('span', 'icon'), make('span', 'name'), x);
    }
    const name = t.name || NEW, [ways, icon, text, x] = b.children, on = { back: !!t.back, forward: !!t.forward, reload: !!(t.reload || t.loading) };
    b.setAttribute('aria-selected', String(t.id === active));
    b.title = name;
    if (t.name) b.removeAttribute('aria-label'); else b.setAttribute('aria-label', name);
    for (const w of ways.children) w.disabled = !on[w.dataset.way];
    ways.lastChild.classList.toggle('busy', !!t.loading);
    if (text.textContent !== name) { text.textContent = name; icon.replaceWith(t.name ? letter(t, 'icon') : make('span', 'icon', '+')); }
    x.title = t.name ? 'Close ' + t.name : 'Close';
    x.setAttribute('aria-label', x.title);
    return b;
  }
  const letter = (site, name) => { const e = make('span', name, (site.name || '?').trim().charAt(0).toUpperCase()); e.setAttribute('aria-hidden', 'true'); return e; };
  // Our page in the tab in front. It is made anew only for another one, so that what the person types stays; nothing of it stays after its tab.
  let at = 0, wrong = 0;
  const button = (name, text, does) => { const b = make('button', name, text); b.type = 'button'; b.addEventListener('click', (e) => { if (e.isTrusted) does(); }); return b; };
  function box(page) {
    const input = make('input', 'address');
    input.type = 'text';
    input.placeholder = HINT;
    input.setAttribute('aria-label', HINT);
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.value = page.address;
    const said = make('p', 'said');
    said.id = 'wrong';
    said.setAttribute('role', 'status');
    input.setAttribute('aria-describedby', 'wrong');
    wrong = 0;
    input.addEventListener('input', () => { input.removeAttribute('aria-invalid'); said.textContent = ''; });
    input.addEventListener('keydown', (e) => { const text = input.value.trim(); if (e.isTrusted && !e.isComposing && e.key === 'Enter' && text) wc.act('go', text.slice(0, 5000)); });
    own.replaceChildren(input, said);
    input.focus();
    input.select();
  }
  function question(page) {
    const title = make('h1', '', 'This site is not on our list. Why do you need it?'), why = make('textarea', 'why'), row = make('div', 'buttons');
    title.id = 'q';
    why.maxLength = 300;
    why.rows = 3;
    why.autocomplete = 'off';
    why.setAttribute('aria-labelledby', 'q');
    const ask = button('ask', 'Ask admin to allow', () => { if (why.value.trim()) wc.act('ask', why.value.trim()); });
    why.addEventListener('input', () => { ask.disabled = !why.value.trim(); });
    row.append(ask, button('other', 'Cancel', () => wc.act('ask_cancel')));
    const said = make('p', 'said');
    said.setAttribute('role', 'status');
    own.replaceChildren(title, make('p', 'url', page.url), why, said, row);
    why.focus();
  }
  const SAID = {sent: 'Sent to your administrator.', never: 'This site is not allowed.', too_many: 'You have asked for many sites today. Try again tomorrow, or talk to your administrator.'};
  function ownPage(page) {
    own.hidden = !page;
    if (!page) { at = 0; own.replaceChildren(); return; }
    if (page.n !== at) { at = page.n; if (page.kind === 'new') box(page); else question(page); }
    if (page.kind === 'new') { const input = own.querySelector('input'); if (page.wrong && page.wrong !== wrong) { wrong = page.wrong; input.setAttribute('aria-invalid', 'true'); own.querySelector('.said').textContent = 'This is not a website address. Check it and try again.'; input.select(); } return; }
    if (SAID[page.state]) {
      const p = make('p', 'said', SAID[page.state]);
      p.setAttribute('role', 'status');
      if (own.querySelector('.why')) {
        own.replaceChildren(p, make('p', 'url', page.url));
        if (page.back) { const row = make('div', 'buttons'); row.append(button('other', 'Back', () => wc.act('ask_cancel'))); own.append(row); }
      }
      return;
    }
    const why = own.querySelector('.why'), waits = !['form', 'failed', 'unanswered'].includes(page.state);
    why.disabled = waits;
    own.querySelector('.ask').disabled = waits || !why.value.trim();
    own.querySelector('.said').textContent = {failed: 'Could not send. Nothing was sent. Please try again.', unanswered: 'No answer yet. It may have been sent. Ask again only if nobody answers.'}[page.state] || '';
  }
  function show(state) {
    const { tabs = [], sites = [], active = '', page = null, covered = false } = state || {};
    ownPage(page);
    grid.parentElement.hidden = !!page || covered;      // a website waits behind this for the name over it
    for (const id of tabsNow.keys()) if (!tabs.some((t) => t.id === id)) tabsNow.delete(id);
    const row = tabs.map((t) => tab(t, active));
    if (row.length !== strip.children.length || row.some((b, i) => b !== strip.children[i])) strip.replaceChildren(...row);
    home.setAttribute('aria-selected', String(!active));
    grid.replaceChildren(...sites.map((s) => {
      const b = make('button', 'tile');
      b.type = 'button';
      b.dataset.open = s.id;
      b.append(letter(s, 'big'), make('span', 'tname', s.name));
      return b;
    }));
  }
  const site = (e) => { const b = e.target.closest('[data-site]'); return b && b.dataset.site; };
  strip.addEventListener('click', (e) => {
    const id = site(e), way = e.target.closest('.ways');
    if (!e.isTrusted || !id) return;
    if (!way) wc.act(e.target.closest('.close') ? 'close_site' : 'show_site', id); else if (e.target.closest('[data-way]')) wc.act(e.target.closest('[data-way]').dataset.way, id);      // beside a grey one: nothing
  });
  strip.addEventListener('auxclick', (e) => { const id = site(e); if (e.isTrusted && id && e.button === 1) wc.act('close_site', id); });
  strip.addEventListener('keydown', (e) => { if (e.isTrusted && e.key === 'Enter' && e.target.matches('.tab')) wc.act('show_site', site(e)); });
  home.addEventListener('click', (e) => { if (e.isTrusted) wc.act('show_site', '-'); });
  document.getElementById('new').addEventListener('click', (e) => {
    if (!e.isTrusted) return;
    const input = own.querySelector('input');      // its box is there already: the keyboard goes back into it
    if (input) { input.focus(); input.select(); }
    wc.act('new_tab');
  });
  grid.addEventListener('click', (e) => { const b = e.target.closest('[data-open]'); if (e.isTrusted && b) wc.act('open_site', b.dataset.open); });
  wc.on('state', show);
  Promise.resolve(wc.state()).then(show);
})();
