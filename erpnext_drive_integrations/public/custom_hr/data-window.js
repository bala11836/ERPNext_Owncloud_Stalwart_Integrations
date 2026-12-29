// "Open a window for data moving" (P398): the owner chooses the administrator, the kinds of records and the days; only their key phone
// opens it. The server checks the owner again at every call. What it sends is written as text, never as HTML; nothing is kept in the
// browser's storage. Written with AI assistance (Claude).
(function () {
  'use strict';
  const HR = '/api/method/erpnext_drive_integrations.custom_hr.';
  const SIGN_IN = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'; // asks for the passkey again
  const ASK_MS = 4000, ANSWER_MS = 15000;
  const KINDS = {employees: 'Employees', leave: 'Leave and attendance', pay: 'Pay'};
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  // Agreed by the owner, 27 December 2026; from `reason` on: as on /admin-computer (22 and 25 December 2026).
  const SAY = {
    code: 'Nothing is open yet. Open the app on your key phone, go to Admin, tap Confirm a change from the computer, and scan this code.',
    expired: 'The time is over. Nothing was changed.',
    cancelled: 'Cancelled. Nothing was changed.',
    reason: 'Write why, in at least 5 characters.',
    replaced: 'You started another change, so this one was cancelled. Nothing was changed here.',
    not_me: 'This change was stopped on your phone. Nothing was changed.',
    offline: 'No connection. Look on your phone to see if it was saved. This page looks again by itself.',
    noAnswer: 'No answer. Nothing was changed. Try again.',
  };
  // After these what was chosen still stands. After any other refusal the lists on the form may be old: they are read again.
  const LIMIT = 'limit_reached';   // our code, but Frappe's words
  const STANDS = ['window_open_already', 'reason_needed', 'text_not_allowed', 'in_progress', LIMIT, 'signature_needed', 'qr_unavailable'];
  const main = document.getElementById('ac-main'), note = document.getElementById('ac-say');
  let turn = 0;            // counts the screens, so a late answer never draws over a newer one
  let change = null;       // the question whose code is shown
  let sending = false, asking = false, askAt = 0, draft = null;

  function el(tag, props, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child !== null));
    return node;
  }
  const button = (text, onclick, className) => el('button', {type: 'button', textContent: text, onclick, className: className || ''});
  function say(text, tone) { // read aloud when it changes, so the same words are not set twice
    if (note.textContent !== (text || '')) note.replaceChildren(...(text ? [el('p', {className: 'ac-line ' + (tone || ''), textContent: text})] : []));
  }
  function draw(...children) {
    draft = null;
    main.replaceChildren(...children);
    turn += 1;
    return turn;
  }

  async function call(method, args, post) {
    const options = {credentials: 'same-origin', cache: 'no-store', headers: {Accept: 'application/json'}, signal: AbortSignal.timeout(ANSWER_MS)};
    let url = HR + method;
    if (post) {
      options.method = 'POST';
      options.headers['Content-Type'] = 'application/json';
      options.headers['X-Frappe-CSRF-Token'] = document.querySelector('meta[name=csrf-token]').content;
      options.body = JSON.stringify(args);
    } else url += '?' + new URLSearchParams(args);
    let data = null, ok = false;
    try {
      const answer = await fetch(url, options);
      ok = answer.ok;
      data = await answer.json();
    } catch (e) { /* no connection, no answer in time, or not our server's answer */ }
    if (ok && data && data.message) return data.message;
    const refused = new Error(SAY.noAnswer);
    refused.code = data && data.code;
    try {
      const said = JSON.parse(JSON.parse(data._server_messages)[0]).message;
      // A sentence of ours, which always comes with a code; never a bare code, and never Frappe's own words, for example after the session ended.
      if (refused.code && refused.code !== LIMIT && said && /\s/.test(said.trim())) refused.message = said;
    } catch (e) { /* keep */ }
    throw refused;
  }

  function failed(error) {
    change = null;
    draw(error.code === 'sign_in_again' ? el('a', {className: 'ac-button ac-main', href: SIGN_IN, target: '_top', textContent: 'Sign in'})
      : button('Read again', () => load(), 'ac-main'));
    say(error.message, 'ac-bad');
  }

  /** `kept`: what was typed, and `text`, why the lists are read again. */
  async function load(kept, text) {
    change = null;
    const now = draw();
    say(text || '', 'ac-bad');
    try {
      const found = await call('personal_api.window_choices', {});
      if (now === turn) form(found, kept);
    } catch (error) { if (now === turn) failed(error); }
  }

  function form(found, kept) {
    const names = found.administrators.map((each) => each.full_name);
    const label = (each) => (names.filter((name) => name === each.full_name).length > 1 ? `${each.full_name} (${each.user})` : each.full_name);
    const who = el('select', {required: true}, el('option', {value: '', textContent: ''}),
      ...found.administrators.map((each) => el('option', {value: each.user, textContent: label(each)})));
    const what = Object.keys(KINDS).filter((kind) => found.kinds.includes(kind)).map((kind) => el('input', {type: 'checkbox', value: kind}));
    const days = el('select', {}, ...Array.from({length: found.most_days}, (_, i) => el('option', {value: String(i + 1), textContent: String(i + 1)})));
    days.value = String(found.days);
    const why = el('textarea', {maxLength: 1000, rows: 3});
    if (kept) {
      if (found.administrators.some((each) => each.user === kept.user)) who.value = kept.user;
      for (const box of what) box.checked = kept.kinds.split(',').includes(box.value);
      if (Number(kept.days) <= found.most_days) days.value = kept.days;
      why.value = kept.reason;
    }
    const all = el('fieldset', {},
      el('label', {}, 'Who', who),
      el('fieldset', {className: 'dw-what'}, el('legend', {textContent: 'What'}), ...what.map((box) => el('label', {}, box, KINDS[box.value]))),
      el('label', {}, 'Days', days), el('p', {className: 'ac-soft', textContent: found.most_days + ' at most'}),
      el('label', {}, 'Why', why),
      el('div', {className: 'ac-row'}, el('button', {className: 'ac-main', textContent: 'Continue on your phone'})));
    draw(el('form', {onsubmit: async (event) => {
      event.preventDefault();
      const person = found.administrators.find((each) => each.user === who.value), kinds = what.filter((box) => box.checked).map((box) => box.value);
      if (!person) { who.focus(); return; }
      if (!kinds.length) { say(`Choose what ${person.full_name} needs.`, 'ac-bad'); return; }
      if ([...why.value.trim()].length < 5) { say(SAY.reason, 'ac-bad'); why.focus(); return; }
      all.disabled = true;
      await start({name: person.full_name, kinds, args: {user: person.user, kinds: kinds.join(','), days: days.value, reason: why.value.trim()}});
      all.disabled = false;
    }}, all));
    draft = () => why.value.trim() !== '' || what.some((box) => box.checked);
  }

  const already = (name) => `${name} already has an open window. Nothing was changed.`;

  async function start(wanted) {
    if (sending) return;
    sending = true;
    const now = turn;
    try {
      const made = await call('personal_api.question', wanted.args, true);
      if (now !== turn) return;
      change = Object.assign({}, wanted, {id: made.change, window: made.key, until: Date.now() + made.expires_in_s * 1000});
      say('');
      draw(el('p', {}, SAY.code + ' ', el('strong', {id: 'ac-left'})),
        // A picture, so nothing in the drawing can run.
        el('img', {className: 'ac-qr', alt: 'Code for your key phone', src: 'data:image/svg+xml,' + encodeURIComponent(made.qr)}),
        el('div', {className: 'ac-row'}, button('Cancel', () => ask('api.computer_change_cancel', true))));
      askAt = Date.now() + ASK_MS;
      left();
    } catch (error) {
      if (now !== turn) return;
      if (['sign_in_again', 'computer_only', 'not_allowed', 'owner_only'].includes(error.code)) failed(error);
      else if (error.code && !STANDS.includes(error.code)) load(wanted.args, error.message);
      else say(error.code === 'window_open_already' ? already(wanted.name) : error.message, 'ac-bad'); // what was typed stays
    } finally { sending = false; }
  }

  function left() {
    const seconds = Math.max(0, Math.ceil((change.until - Date.now()) / 1000));
    document.getElementById('ac-left').textContent = 'Time left: ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
  }

  /** The server alone says how it ended. A code that ran out may have been signed in its last second: then the window is there. */
  async function ask(method, post) {
    if (asking && !post) return; // Cancel goes at once
    const now = turn;
    asking = true;
    try {
      const found = await call(method, {change: change.id}, post);
      if (now !== turn) return;
      if (found.state === 'waiting') { say(''); return; }
      const open = found.state === 'cancelled' ? null : (await call('personal_api.window_choices', {})).open.find((each) => each.case === change.window);
      if (now !== turn) return;
      if (found.state === 'done' && !open) load(); // opened and ended again meanwhile
      else if (open) {
        const [, month, day] = open.until.slice(0, 10).split('-').map(Number);
        ended(`The window is open for ${change.name} until ${day} ${MONTHS[month - 1]}: ${change.kinds.map((kind) => KINDS[kind]).join(', ')}.`, 'ac-ok');
      } else if (found.state === 'expired') ended(SAY.expired, 'ac-bad');
      else ended(SAY[found.because] || SAY.cancelled, found.because === 'cancelled' ? '' : 'ac-bad');
    } catch (error) {
      if (now !== turn) return;
      if (error.code && error.code !== 'in_progress') failed(error);
      else say(SAY.offline, 'ac-bad');
    } finally {
      asking = false;
      askAt = Date.now() + ASK_MS;
    }
  }

  function ended(text, tone) {
    change = null;
    draw(el('div', {className: 'ac-row'}, button('Back', () => load(), 'ac-main')));
    say(text, tone);
  }

  // Asked by the Desk before signing out: is something here not sent yet? (session.js asks it)
  window.cloudUnsaved = () => Boolean(draft && draft());
  setInterval(() => {
    if (!change) return;
    left();
    if (Date.now() >= askAt) ask('api.computer_change_status');
  }, 1000);
  load();
}());
