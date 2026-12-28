// "Full rights for a short time" (P398, P28): an administrator asks the owner for full rights in the sign-in service, takes the question back or
// ends them; the owner refuses here, and says yes with the key phone. The server checks every call, and the words of this matter come from it
// (full_rights_texts.py). What it sends is written as text, never as HTML; nothing is kept in the browser's storage. Written with AI assistance (Claude).
(function () {
  'use strict';
  const HR = '/api/method/erpnext_drive_integrations.custom_hr.';
  const SIGN_IN = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'; // asks for the passkey again
  const ASK_MS = 4000, LOOK_MS = 10000, ANSWER_MS = 15000;
  // Agreed by the owner for /data-window and /admin-computer (22 to 27 December 2026).
  const SAY = {
    code: 'Nothing is open yet. Open the app on your key phone, go to Admin, tap Confirm a change from the computer, and scan this code.',
    expired: 'The time is over. Nothing was changed.',
    cancelled: 'Cancelled. Nothing was changed.',
    replaced: 'You started another change, so this one was cancelled. Nothing was changed here.',
    not_me: 'This change was stopped on your phone. Nothing was changed.',
    offline: 'No connection. Look on your phone to see if it was saved. This page looks again by itself.',
    reason: 'Write why, in at least 5 characters.',
    noAnswer: 'No answer. Nothing was changed. Try again.',
    silent: 'The company system could not answer just now. Try again later.', // where something may have been changed
  };
  const main = document.getElementById('ac-main'), note = document.getElementById('ac-say');
  const who = main.getAttribute('data-for').split(' '), administers = who.includes('administrator'), owns = who.includes('owner');
  // Our own window and the thin client. In the Desk's place the sign-in service counts there as a sign-out, which wipes what the person has open:
  // so only a Windows client that has a space of its own for it opens it (`space`). What cannot be told counts as one of them.
  const oneWindow = (() => { try { return Boolean(window.top.__cloudDeskKeys); } catch (e) { return true; } })();
  const space = (() => { try { return window.top.cloudFullRights?.can() ? window.top.cloudFullRights : null; } catch (e) { return null; } })();
  const LIMIT = 'limit_reached';   // our code, but Frappe's words
  const NOT_HERE = ['sign_in_again', 'computer_only', 'not_allowed', 'owner_only', 'administrator_unknown'];   // this person, or this sign-in, gets nothing here
  let words = {}, own = null, theirs = null;   // what the server said last
  let seen = '', readAt = 0;                   // what is drawn, and when it was read
  let why = null;                              // the field for the reason, while it is open: it stays through every look
  let change = null;                           // the owner's question whose code is shown
  let turn = 0, busy = false, looking = false, lost = false, away = '', askAt = 0, lookAt = 0;

  function el(tag, props, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child !== null));
    return node;
  }
  const button = (text, onclick, className) => el('button', {type: 'button', textContent: text, onclick, className: className || ''});
  const row = (...buttons) => el('div', {className: 'ac-row'}, ...buttons);
  function say(text, tone) { // read aloud when it changes, so the same words are not set twice
    if (note.textContent !== (text || '')) note.replaceChildren(...(text ? [el('p', {className: 'ac-line ' + (tone || ''), textContent: text})] : []));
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
    let data = null, ok = false, turnedAway = false;
    try {
      const answer = await fetch(url, options);
      ok = answer.ok;
      turnedAway = answer.status === 401 || answer.status === 403;   // also signed out, which has no code of ours
      data = await answer.json();
    } catch (e) { /* no connection, no answer in time, or not our server's answer */ }
    if (ok && data && data.message) return data.message;
    const refused = new Error(data && data.code && data.code !== LIMIT ? SAY.noAnswer : SAY.silent);
    refused.code = data && data.code;
    refused.turnedAway = turnedAway;
    try {
      const said = JSON.parse(JSON.parse(data._server_messages)[0]).message;
      // A sentence of ours, which always comes with a code; never a bare code, and never Frappe's own words, for example after the session ended.
      if (refused.code && refused.code !== LIMIT && said && /\s/.test(said.trim())) refused.message = said;
    } catch (e) { /* keep */ }
    throw refused;
  }

  // ---------- the lists ----------

  /** `quiet`: a look by itself, which leaves what is said above alone. */
  async function look(quiet) {
    if (looking) return;
    looking = true;
    const now = turn;
    try {
      const mineNow = administers ? await call('full_rights_api.mine', {}) : null;
      let theirsNow = null, no = null;
      if (owns) {
        try { theirsNow = await call('full_rights_api.waiting', {}); } catch (error) {
          // An owner who is an administrator too keeps their own part, and with it the way to end their rights.
          if (!mineNow || !NOT_HERE.includes(error.code)) throw error;
          no = error;
        }
      }
      if (now !== turn) return;
      const found = [mineNow, theirsNow, no && no.code];
      [own, theirs] = found;
      words = (own || theirs).texts;
      readAt = Date.now();
      // The seconds change at every look: they alone draw nothing anew, so nobody loses the button they are about to press.
      const drawn = JSON.stringify(found, (key, value) => (key === 'left_s' ? value !== null : value));
      if (lost || away && !no) say('');
      if (no && (no.code !== away || !quiet)) say(no.message, 'ac-bad');
      lost = false;
      away = no ? no.code : '';
      if (drawn !== seen || !quiet) show();
      seen = drawn;
      left();
    } catch (error) {
      if (now === turn) failed(error);
    } finally {
      looking = false;
      lookAt = Date.now() + LOOK_MS;
    }
  }

  /** Nothing of before stays: no reason, no time, no way to the sign-in service. Without an answer the page goes on looking, and what somebody typed comes
      back with it; who was turned away loses that too. */
  function failed(error) {
    turn += 1;
    change = null;
    seen = '';
    own = theirs = null;
    away = '';
    lost = !error.code && !error.turnedAway;
    if (!lost) why = null;
    main.replaceChildren(error.code === 'sign_in_again' ? signIn()
      : button('Read again', again, 'ac-main'));
    say(error.message, 'ac-bad');
  }
  const signIn = () => el('a', {className: 'ac-button ac-main', href: SIGN_IN, target: '_top', textContent: 'Sign in'});
  function again() { say(''); look(); }

  function show() {
    main.replaceChildren(...(own ? [mine()] : []), ...(theirs ? answers() : []), ...(away === 'sign_in_again' ? [row(signIn())] : []));
  }

  const clock = (window) => (window.left_s === null ? null : el('p', {className: 'fr-left', until: readAt + window.left_s * 1000}));
  const because = (window) => (window.reason ? el('p', {className: 'ac-soft', textContent: words.why.replace('{reason}', () => window.reason)}) : null);

  function mine() {
    const last = own.cases[0], now = own.cases.find((each) => each.state === 'Waiting' || each.state === 'Open');
    if (now && now.state === 'Waiting') {
      why = null;
      return el('section', {className: 'ac-box'}, el('p', {textContent: now.line}), because(now), row(button(words.take_back, () => act('finish', {case: now.name}))));
    }
    if (now) {
      why = null;
      return el('section', {className: 'ac-box'}, now.line && el('p', {textContent: now.line}), clock(now), because(now), row(
        // Never in this frame: the sign-in service lets nobody show it inside another page.
        now.line && own.address && !oneWindow ? el('a', {className: 'ac-button ac-main', href: own.address, target: '_blank', rel: 'noopener noreferrer', textContent: words.open}) : null,
        now.line && own.address && space ? button(words.open, () => inside(now.name), 'ac-main') : null,
        button(words.end, () => act('finish', {case: now.name}))));
    }
    if (why) return why.form;
    return el('section', {className: 'ac-box'}, last && last.line ? el('p', {textContent: last.line}) : null, row(button(words.ask, form, 'ac-main')));
  }

  /** In the Windows client's own window. The sentence is agreed, its place here not yet. */
  async function inside(name) {
    say('');
    if (!await space.open(name).catch(() => false)) say(SAY.noAnswer, 'ac-bad');
  }

  function form() {
    say('');
    const text = el('textarea', {maxLength: 1000, rows: 3});
    why = {text, form: el('form', {className: 'ac-box', onsubmit: (event) => {
      event.preventDefault();
      const typed = text.value.trim();
      if ([...typed].length < 5) { say(typed ? SAY.reason : words.no_reason, 'ac-bad'); text.focus(); return; }
      act('ask', {reason: typed});
    }}, el('p', {textContent: words.before}), el('label', {}, words.reason, text),
    row(el('button', {className: 'ac-main', textContent: words.ask}), button(words.cancel, () => { why = null; say(''); show(); })))};
    show();
    text.focus();
  }

  function answers() {
    const mineToo = (each) => own && each.own; // it stands above already, with what its administrator can do
    return [
      ...theirs.waiting.map((each) => el('section', {className: 'ac-box'}, el('p', {textContent: each.question}), because(each), each.line ? el('p', {className: 'ac-line ac-bad', textContent: each.line}) : null,
        row(button(words.approve, () => approve(each), 'ac-main'), mineToo(each) ? null : button(words.refuse, () => act('finish', {case: each.name}))))),
      ...theirs.open.filter((each) => !mineToo(each)).map((each) => el('section', {className: 'ac-box'}, el('p', {textContent: each.line}), clock(each), because(each),
        row(button(words.end, () => act('finish', {case: each.name}))))),
    ];
  }

  /** Ask, take back, refuse or end. What stands on the page afterwards is what the server says, also when its answer was lost. */
  async function act(method, args) {
    if (busy) return;
    busy = true;
    turn += 1; // a look that is under way knows less
    let text = '', unanswered = false;
    const before = seen;
    try {
      await call('full_rights_api.' + method, args, true);
      if (method === 'ask') why = null;
      else space?.ended(args.case);
    } catch (error) {
      text = error.message;
      unanswered = !error.code;
      if (error.code === 'case_waits_already') why = null;
      if (NOT_HERE.includes(error.code)) { failed(error); return; }
    } finally { busy = false; }
    const now = turn;
    say(text, 'ac-bad');
    looking = false;
    await look();
    if (now === turn && text) say(unanswered && seen !== before ? '' : text, 'ac-bad'); // it did arrive: the page shows it
  }

  // ---------- the owner's yes ----------

  async function approve(asked) {
    if (busy) return;
    busy = true;
    turn += 1;
    try {
      const made = await call('full_rights_api.question', {case: asked.name}, true);
      change = {id: made.change, window: asked.name, until: Date.now() + made.expires_in_s * 1000};
      say('');
      main.replaceChildren(el('p', {textContent: asked.question}), because(asked), el('p', {}, SAY.code + ' ', el('strong', {id: 'ac-left'})),
        // A picture, so nothing in the drawing can run.
        el('img', {className: 'ac-qr', alt: 'Code for your key phone', src: 'data:image/svg+xml,' + encodeURIComponent(made.qr)}),
        row(button(words.cancel, () => ask('api.computer_change_cancel', true))));
      askAt = Date.now() + ASK_MS;
      left();
    } catch (error) {
      if (NOT_HERE.includes(error.code)) failed(error);
      else { looking = false; await look(); say(error.message, 'ac-bad'); }
    } finally { busy = false; }
  }

  const minutes = (until) => {
    const seconds = Math.max(0, Math.ceil((until - Date.now()) / 1000));
    return 'Time left: ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
  };
  function left() {
    if (change) document.getElementById('ac-left').textContent = minutes(change.until);
    else for (const each of main.querySelectorAll('.fr-left')) each.textContent = minutes(each.until);
  }

  let asking = false;
  /** The server alone says how it ended. */
  async function ask(method, post) {
    if (asking && !post) return; // Cancel goes at once
    const now = turn;
    asking = true;
    try {
      const found = await call(method, {change: change.id}, post);
      if (now !== turn || !change) return;
      const window = change.window;
      if (found.state === 'waiting') { say(''); return; }
      change = null;
      turn += 1;
      looking = false;
      await look();
      // After a yes the window itself stands in the list, also after one signed in the code's last second.
      if (theirs && theirs.open.some((each) => each.name === window)) return;
      // Whether anything was changed is not known then: the question itself says so.
      if (theirs && theirs.waiting.some((each) => each.name === window && each.line)) return;
      if (found.state === 'expired') say(SAY.expired, 'ac-bad');
      else if (found.state !== 'done') say(SAY[found.because] || SAY.cancelled, found.because === 'cancelled' ? '' : 'ac-bad');
    } catch (error) {
      if (now !== turn) return;
      if (error.code && error.code !== 'in_progress') failed(error);
      else say(SAY.offline, 'ac-bad');
    } finally {
      asking = false;
      askAt = Date.now() + ASK_MS;
    }
  }

  // Asked by the Desk before signing out: is something here not sent yet? (session.js asks it)
  window.cloudUnsaved = () => Boolean(why && why.text.value.trim());
  setInterval(() => {
    left();
    if (change) { if (Date.now() >= askAt) ask('api.computer_change_status'); } else if (!busy && (own || theirs || lost) && !document.hidden && Date.now() >= lookAt) look(true);
  }, 1000);
  look();
}());
