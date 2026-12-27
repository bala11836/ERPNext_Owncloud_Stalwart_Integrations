// Updates of the Windows client (P198): what is out, and the start of an approval. Nothing here changes anything: only a key
// phone does, and the server checks every call again. What it sends is written as text, never as HTML; nothing is kept in
// the browser's storage. No window is opened and no dialog of the browser is used. Written with AI assistance (Claude).
(function () {
  'use strict';
  const UPDATES = '/api/method/erpnext_drive_integrations.desktop_updates.api.';
  const CHANGES = '/api/method/erpnext_drive_integrations.custom_hr.api.computer_';
  const SIGN_IN = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'; // asks for the passkey again
  const PRODUCT = 'windows', ASK_MS = 4000, ANSWER_MS = 15000;
  const FILE_MAX = 4096; // bytes of a release file, as the server; a real one has about 500
  const NOT_OURS = ['release_invalid', 'release_trial', 'release_channel', 'product_invalid']; // refusals of a file that is no release file of this product
  const LAST_SECOND_MS = 15000; // an approval sent in the code's last second may still be on its way
  const CLOSED = ['computer_only', 'not_allowed', 'sign_in_again', 'admin_paused', 'account_disabled']; // every call would get them
  // The agreed sentences (owner, 26 December 2026).
  const SAY = {
    out: (version) => `All approved. Version ${version} is out.`,
    ready: (version, code) => [`Version ${version} is ready. Code: `, code,
      '. Compare it with the code on the build\'s page on GitHub. If they differ, do not approve.'],
    waiting: 'Open the request on your phone and approve it with your fingerprint.',
    approved: (version) => `Version ${version} is approved. PCs get it at their next check.`,
    ending: (version, day) => `Approve version ${version} again before ${day}. After that, PCs stop getting updates.`,
    notTrusted: 'Your phone cannot approve updates yet. Ask an administrator whose phone can.',
    addName: (name) => `Add ${name}'s phone?`,
    add: 'Call them first and compare the code on their phone.',
    removeName: (name) => `Remove ${name}'s phone?`,
    remove: 'It can no longer approve updates.',
    added: (name) => `${name}'s phone can approve updates now.`,
    removed: (name) => `${name}'s phone can no longer approve updates.`,
    first: 'Use your phone to approve updates? It will be the first one that counts.',
    setUp: 'Your phone can approve updates now. Give this file to the person who builds the setup file.',
    none: 'No version has been approved yet.',
    file: 'Add the release file of a finished build.',
    wrongFile: (name) => `This is not a release file of ${name}. Nothing was changed.`,
    lost: 'No phone on the list can approve any more. Start again with your phone? Every PC then needs a visit with a new setup file.',
    paused: (name) => `${name} is paused. PCs stop at their next check.`,
    end: (version) => `End the pause? Do this only if version ${version} is safe after all.`,
    ended: 'The pause has ended. PCs start again at their next check.',
    pause: (name) => `Pause ${name} on all PCs? People have to stop working in it.`,
    failed: 'It did not work. Nothing was changed. Try again.',
    // The second administrator, and who may do what (owner, 27 December 2026).
    helperAdd: (name, admin, owner) => `If ${owner}'s phone is lost, ${name} and ${admin} can put in the new one together. ${name} cannot approve updates. `
      + `Call ${name} first and compare the code on their phone.`,
    helperAdded: (name) => `${name} can help now if your phone is lost.`,
    helperRemoveName: (name) => `Remove ${name}?`,
    helperRemove: (name, admin) => `Remove ${name}? Then only ${admin} is left if your phone is lost, and every PC needs a visit.`,
    helperRemoved: (name) => `${name} can no longer help if your phone is lost.`,
    adminNeeded: 'Add an administrator\'s phone first. Updates need two people here.',
    ownerOnly: 'Only the owner can change this list.',
    // The owner's lost phone (owner, 27 December 2026).
    ownerPhone: (owner, admin, helper) => `${owner} has a new phone. Call ${owner} first and compare the code on their phone. Then approve it. `
      + `${admin} and ${helper} must both approve.`,
    ownerPhoneOne: (owner, other) => `You approved ${owner}'s new phone. ${other} has to approve it too.`,
    ownerPhoneWaits: (owner, when) => `${owner}'s new phone counts from ${when}. Until then it can be stopped.`,
    stopName: (owner) => `Stop ${owner}'s new phone?`,
    stop: 'The old one stays on the list.',
    stopped: (owner) => `${owner}'s new phone for updates was stopped. The old one stays on the list.`,
    visit: (admin) => `${admin} and a second administrator cannot put in your new phone. Start again with your phone? Every PC then needs a visit with a new setup file.`,
    // The button that chooses the second administrator, taking them off while no administrator is there, and the ownership that was
    // passed on (owner, 27 December 2026).
    helperName: (name) => `Add ${name} as second administrator?`,
    helperAlone: (name) => `Remove ${name}? Every PC needs a visit if your phone is lost.`,
    passOn: (owner) => `${owner} is the owner now. Put ${owner}'s phone in place of yours? Call ${owner} first and compare the code on their phone.`,
    // Agreed for other pages and used here where the table above has no word.
    scan: 'Nothing is saved yet. Open the app on your key phone, go to Admin, tap Confirm a change from the computer, and scan this code.', // /admin-computer
    offline: 'No connection. Look on your phone to see if it was saved. This page looks again by itself.', // /admin-computer
    reason: 'Write why, in at least 5 characters.', // /admin-computer
    noPhones: 'No phone counts for updates yet. The owner adds the first one.', // the server's refusal `phones_missing`
  };

  const main = document.getElementById('ac-main');
  const note = document.getElementById('ac-say');
  let view = '', turn = 0;       // `turn` counts the screens, so a late answer never draws over a newer one
  let seen = null;               // the last overview
  /** What was asked for: {method, args, fits(lines the phone will show), holds(): whether it is so now, done(), mark}. */
  let wanted = null;
  const put = {};                // questions that were answered with Cancel, until the page is opened again
  let change = null;             // the request that waits for the phone: its ID and its end
  let asking = false, sending = false, askAt = 0;
  let asked = [], reasons = [];  // the reason fields of the screen being made, and of the one that is shown

  // ---------- small helpers ----------
  function el(tag, props, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child !== null));
    return node;
  }
  const button = (text, onclick, className) => el('button', {type: 'button', textContent: text, onclick, className: className || ''});
  const list = (...cards) => el('ul', {className: 'ac-cards'}, ...cards.map((card) => el('li', {}, card)));
  const row = (...buttons) => el('div', {className: 'ac-row'}, ...buttons);
  function say(text) { // read aloud by screen readers when it changes, so the same words are not set twice
    if (note.textContent !== (text || '')) note.replaceChildren(...(text ? [el('p', {className: 'ac-line ac-bad', textContent: text})] : []));
  }
  const day = (moment) => new Date(moment).toLocaleDateString('en-GB', {day: 'numeric', month: 'long'});
  function newer(one, other) { // versions as the server compares them: number by number
    const [a, b] = [one, other].map((version) => version.split('.').map(Number));
    for (let i = 0; i < Math.max(a.length, b.length); i++) if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0);
    return false;
  }

  /** The answer, or an error: `code` when the server refused, so nothing was changed; `lost` when nobody knows. */
  async function call(url, args, post) {
    const options = {credentials: 'same-origin', cache: 'no-store', headers: {Accept: 'application/json'},
      signal: AbortSignal.timeout(ANSWER_MS)};
    if (post) {
      options.method = 'POST';
      options.headers['Content-Type'] = 'application/json';
      options.headers['X-Frappe-CSRF-Token'] = document.querySelector('meta[name=csrf-token]').content;
      options.body = JSON.stringify(args);
    } else url += '?' + new URLSearchParams(args);
    let data = null, status = 0;
    try {
      const answer = await fetch(url, options);
      status = answer.status;
      data = await answer.json();
    } catch (e) { /* no connection, no answer in time, or not our server's answer */ }
    if (status === 200 && data && data.message) return data.message;
    const refused = new Error('');
    refused.code = (data && data.code) || (status === 401 && data ? 'sign_in_again' : '');
    refused.lost = !refused.code;
    try { refused.message = JSON.parse(JSON.parse(data._server_messages)[0]).message || ''; } catch (e) { /* none */ }
    throw refused;
  }

  // ---------- screens ----------
  function draw(name, ...children) {
    view = name;
    turn += 1;
    [reasons, asked] = [asked, []];
    say('');
    main.replaceChildren(...children.filter((child) => child !== null));
    window.scrollTo(0, 0);
    return turn;
  }
  /** One sentence of the table and its buttons. */
  function screen(name, text, ...rest) {
    const first = el('p', {className: 'ac-value', textContent: text, tabIndex: -1});
    draw(name, first, ...rest);
    first.focus();
  }

  /** A refusal that every call would get: the server's own sentence, and the way to sign in when that helps. */
  function closed(error) {
    change = wanted = seen = null;
    draw('closed', error.code === 'sign_in_again'
      ? row(el('a', {className: 'ac-button ac-main', href: SIGN_IN, target: '_top', textContent: 'Sign in'})) : null);
    say(error.message);
  }

  async function load() {
    change = wanted = null;
    draw('read');
    await read(() => show());
  }

  /** Read how things are. Without an answer nothing is said about it; `tick` looks again until there is one. */
  async function read(then) {
    const now = turn;
    asking = true;
    try {
      const found = await call(UPDATES + 'overview', {product: PRODUCT});
      if (now !== turn) return;
      seen = found;
      then();
    } catch (error) {
      if (now !== turn) return;
      if (CLOSED.includes(error.code)) closed(error);
      else say(SAY.offline);
    } finally {
      asking = false;
      askAt = Date.now() + ASK_MS;
    }
  }

  function show() {
    const {out, name, you} = seen;
    if (!seen.config && you.owner && !put.first) {
      return draw('ask', el('p', {className: 'ac-value', textContent: SAY.first}),
        row(button('Use my phone', first, 'ac-main'), button('Cancel', () => { put.first = true; show(); })));
    }
    if (seen.lost && you.owner && !put.lost) {
      return draw('ask', list(ask([SAY.lost], again(), () => { put.lost = true; show(); })));
    }
    // Every one: a file with a very high number must not hide the real new version, nor what the version that is out needs.
    const next = seen.releases.filter((each) => each.known && (!out || newer(each.version, out.version)))
      .sort((a, b) => (newer(a.version, b.version) ? -1 : 1));
    const cards = [], forms = [];
    const text = (said) => el('p', {className: 'ac-value', textContent: said});
    if (!seen.config) cards.push(text(SAY.noPhones));
    else cards.push(...ownersPhone());
    if (out && out.paused) cards.push(text(SAY.paused(name)), row(button('End the pause', endPause)));
    // The new list of phones is in no setup file yet, so it is offered until a version is here that knows it.
    // A real site's setup file names two people, or packing and every PC refuse it; so first the administrator, then the file.
    if (seen.config && you.owner && !out && !next.length) cards.push(...(seen.admin_needed ? [text(SAY.adminNeeded)] : [text(SAY.setUp), row(download())]));
    // A real site needs two people: without the second one nothing can be approved but a pause.
    if (seen.admin_needed) {
      if (next.length || out && (out.phone_removed || out.over || out.ending)) cards.push(text(SAY.adminNeeded));
    } else next.forEach((each) => forms.push(ready(each.version, each.code, {version: each.version})));
    // PCs take this list no more (its phone was removed, or its days are over), so it needs an approval like a new one.
    const refused = out && (out.phone_removed || out.over);
    if (refused && !seen.admin_needed) forms.push(ready(out.version, out.code, same()));
    if (out && out.ending && !out.phone_removed && !seen.admin_needed) {
      forms.push(ask([SAY.ending(out.version, day(out.expires))], release(same(), out.code)));
    }
    if (forms.length) cards.push(list(...forms));
    if (out && !out.paused) {
      if (!forms.length && !refused && !next.length) cards.push(text(SAY.out(out.version)));
      cards.push(row(button('Pause', pause)));
    }
    if (seen.config) {
      cards.push(text(out || next.length ? SAY.file : SAY.none), choose(out || next.length ? '' : 'ac-main'));
      const people = changes();
      if (people.length) cards.push(row(...people));
      else if (!you.owner && !mine('owner') && !seen.test_site && !coming()) cards.push(text(SAY.ownerOnly));
    }
    return draw('main', ...cards);
  }
  const role = (what) => seen.phones.find((phone) => phone.role === what);
  const mine = (what) => Boolean(seen.you.phone && role(what) && role(what).code === seen.you.phone);
  const named = (what) => (role(what) ? whose(role(what)) : '');

  const coming = () => Boolean(seen.new_owner_phone && seen.new_owner_phone.state === 'waits');
  const is = (person, phone) => Boolean(phone && phone.user === person.user);

  /** The buttons that change the list. Only the owner's phone on the list approves one, and none while a new one is on its way. */
  function changes() {
    if (!seen.you.owner || !mine('owner') || coming() || seen.test_site) return [];
    const {others} = seen, admin = role('admin'), helper = role('helper');
    // Nobody is offered in both places, and another second administrator only when the one before is off: no sentence says that one leaves.
    return [...others.filter((each) => !is(each, helper)).map((each) => button(SAY.addName(each.name), () => add(each))),
      ...(admin ? others.filter((each) => !is(each, admin) && (!helper || is(each, helper))).map((each) => button(SAY.helperName(each.name), () => addHelper(each))) : []),
      ...(helper ? [button(SAY.helperRemoveName(whose(helper)), () => removeHelper(helper), 'ac-danger')] : [])];
  }

  /** The owner's phone was lost or changed: what each of the three can do about it now. */
  function ownersPhone() {
    const {you, owner, owner_phone: how, new_owner_phone: on, test_site: test} = seen;
    const text = (said) => el('p', {className: 'ac-value', textContent: said});
    if (on && on.state === 'waits') {
      return [text(SAY.ownerPhoneWaits(owner.name, moment(on.counts_from))),
        mine('owner') || mine('admin') || mine('helper') ? row(button(SAY.stopName(owner.name), stop)) : null].filter(Boolean);
    }
    if (how === 'counts' && !you.owner && mine('owner') && owner.code) { // the ownership was passed on, this phone still stands there
      return [list(ask([SAY.passOn(owner.name)], {method: 'start_phones', args: {owner: 1}, done: () => closing(SAY.added(owner.name)),
        fits: (lines) => lines.includes('Owner ' + owner.code), holds: () => role('owner').code === owner.code}, null, code(owner.code)))];
    }
    if (how === 'pair' && (mine('admin') || mine('helper')) && owner.code) {
      if (on && on.by === you.phone) return [text(SAY.ownerPhoneOne(owner.name, on.missing_name || on.missing))];
      return [list(ask([SAY.ownerPhone(owner.name, named('admin'), named('helper'))], {method: 'start_owner_phone', args: {}, done: load,
        fits: (lines) => lines[0] === 'New phone of the owner, counts after 24 hours' && lines.includes('Owner ' + owner.code),
        holds: () => Boolean(seen.new_owner_phone && (seen.new_owner_phone.state === 'waits' || seen.new_owner_phone.by === you.phone))},
      null, code(owner.code)))];
    }
    if (how === 'visit' && you.owner && !put.lost && !test) {
      return [list(ask([SAY.visit(named('admin'))], again(), () => { put.lost = true; show(); }))];
    }
    return [];
  }
  /** A list that begins again with this phone. */
  const again = () => ({method: 'restart_phones', args: {}, done: load,
    fits: (lines) => lines.includes('Owner ' + seen.you.phone) && !lines.some((line) => /^(Administrator|Second) /.test(line)),
    holds: () => mine('owner')});
  /** Shown to each phone on the list. The owner's old phone can only where its person still signs in with it, so no text promises that. */
  function stop() {
    const until = seen.new_owner_phone, name = seen.owner.name;
    draw('ask', list(ask([SAY.stopName(name) + ' ' + SAY.stop], {method: 'stop_owner_phone', args: {}, done: () => closing(SAY.stopped(name)),
      fits: (lines) => lines[0] === "Stop the owner's new phone" && lines.includes('Owner ' + until.code),
      holds: () => !seen.new_owner_phone && role('owner').code !== until.code}, load, code(until.code))));
  }
  const code = (text) => el('p', {className: 'ac-value', textContent: text});
  /** To the next full minute, so nothing is promised too early. */
  const moment = (when) => {
    const whole = new Date(Math.ceil(Date.parse(when) / 60000) * 60000);
    return day(whole) + ' at ' + whole.toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'});
  };

  /** The version that is out once more: a pause and a last day of older versions stay as they are. */
  const same = () => Object.assign({version: seen.out.version, paused: seen.out.paused ? 1 : 0},
    seen.out.too_old_after ? {too_old_after: seen.out.too_old_after} : {});

  /** The request for one version. What the phone will sign has to say what this page showed: version, code, paused or not. */
  function release(args, code) {
    const paused = Boolean(args.paused);
    return {method: 'start_release', args,
      fits: (lines) => lines[0].endsWith(' ' + args.version) && lines.includes('Code ' + code)
        && lines.some((line) => /^Pause: every version(,|$)/.test(line)) === paused,
      holds: () => seen.out && seen.out.version === args.version && seen.out.paused === paused,
      done: () => (paused ? load() : closing(SAY.approved(args.version)))};
  }
  function ready(version, code, args) {
    const [before, shown, after] = SAY.ready(version, code);
    return ask([before, el('strong', {textContent: shown}), after], release(args, code));
  }
  function pause() {
    draw('ask', list(ask([SAY.pause(seen.name)], release(Object.assign(same(), {paused: 1}), seen.out.code), load)));
  }
  /** Only for the version that is paused: the server refuses another one, and leaves older ones paused. */
  function endPause() {
    const what = release(Object.assign(same(), {paused: 0, false_alarm: 1}), seen.out.code);
    draw('ask', list(ask([SAY.end(seen.out.version)], Object.assign(what, {done: () => closing(SAY.ended)}), load)));
  }
  const whose = (phone) => phone.name || phone.code; // a code where nobody knows whose phone it is
  const counts = (key, what) => seen.phones.some((phone) => phone.code === key && phone.role === what);
  /** The administrator who signs updates too. There is one, always: a new one takes the place of the one before, and the page says both. */
  function add(person) {
    const before = role('admin'), leaves = before && !is(person, before) ? before : null;
    draw('ask', list(ask([[SAY.addName(person.name), SAY.add, ...(leaves ? [SAY.removeName(whose(leaves)), SAY.remove] : [])].join(' ')],
      {method: 'start_phones', args: {add: person.user},
        fits: (lines) => lines.includes('Administrator ' + person.code) && lines.includes('Owner ' + role('owner').code) && !(before && lines.some((line) => line.endsWith(' ' + before.code))),
        holds: () => counts(person.code, 'admin'),
        done: () => closing([SAY.added(person.name), ...(leaves ? [SAY.removed(whose(leaves))] : [])].join(' '))}, load, code(person.code))));
  }
  function addHelper(person) {
    const before = role('helper');
    draw('ask', list(ask([SAY.helperAdd(person.name, named('admin'), named('owner'))], {method: 'start_phones', args: {helper: person.user},
      fits: (lines) => lines.includes('Second administrator, signs no updates ' + person.code) && lines.includes('Administrator ' + role('admin').code)
        && lines.includes('Owner ' + role('owner').code) && !(before && !without(lines, before)),
      holds: () => counts(person.code, 'helper'), done: () => closing(SAY.helperAdded(person.name))}, load, code(person.code))));
  }
  function removeHelper(phone) {
    draw('ask', list(ask([role('admin') ? SAY.helperRemove(whose(phone), named('admin')) : SAY.helperAlone(whose(phone))], {method: 'start_phones', args: {remove: phone.code},
      fits: (lines) => without(lines, phone), holds: () => !counts(phone.code, 'helper'), done: () => closing(SAY.helperRemoved(whose(phone)))},
    load, code(phone.code))));
  }
  /** The phone is off the list that will be signed, and the owner is on it as before. */
  const without = (lines, phone) => !lines.some((line) => line.endsWith(' ' + phone.code)) && lines.includes('Owner ' + role('owner').code);
  /** One sentence at the end of a request. */
  const closing = (text) => screen('end', text, row(button('Close', load, 'ac-main')));

  // ---------- without the phone: the first list of phones, and a build's release file ----------
  const download = () => el('a', {className: 'ac-button ac-main', download: 'trusted_phones.json', textContent: 'Download',
    href: 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(seen.config, null, 2) + '\n')});

  /** The button and the hidden field behind it. */
  function choose(className) {
    const field = el('input', {type: 'file', accept: '.json', hidden: true, onchange: () => addFile(field.files[0])});
    return row(button('Choose file', () => { field.value = ''; field.click(); }, className), field);
  }
  const first = () => simple('first_phones', {}, first);
  async function addFile(file) {
    if (!file) return;
    const now = turn;
    let text = null;
    try { if (file.size <= FILE_MAX) text = await file.text(); } catch (e) { /* it cannot be read */ }
    if (now !== turn) return;
    if (text === null) wrongFile();
    else simple('add_release', {release: text}, () => addFile(file));
  }
  const wrongFile = () => screen('end', SAY.wrongFile(seen.name), choose('ac-main'));

  /** A call that needs no phone. An answer that is lost is not guessed: the page reads how things are. */
  async function simple(method, args, again) {
    if (sending) return;
    sending = true;
    const now = turn;
    try {
      await call(UPDATES + method, Object.assign({product: PRODUCT}, args), true);
      if (now === turn) load();
    } catch (error) {
      if (now !== turn) return;
      if (CLOSED.includes(error.code)) closed(error);
      else if (NOT_OURS.includes(error.code) && method === 'add_release') wrongFile();
      else if (error.lost) load();
      else failed(again);
    } finally { sending = false; }
  }

  /** A question of the table: its sentence, the reason the server asks for, and its buttons; `cancel`: what its Cancel does. */
  function ask(text, what, cancel, more = null) {
    const reason = el('textarea', {maxLength: 1000, rows: 2, autocomplete: 'off'});
    asked.push(reason);
    const all = el('fieldset', {}, el('label', {}, 'Reason (5 to 1,000 characters)', reason),
      row(...[el('button', {className: 'ac-main', textContent: 'Approve on my phone'}), cancel ? button('Cancel', cancel) : null].filter(Boolean)));
    return el('form', {onsubmit: async (event) => {
      event.preventDefault();
      if ([...reason.value.trim()].length < 5) { say(SAY.reason); reason.focus(); return; }
      all.disabled = true;
      await start(Object.assign({}, what, {args: Object.assign({}, what.args, {reason: reason.value.trim()})}));
      all.disabled = false;
    }}, el('p', {className: 'ac-value'}, ...text), more, all);
  }

  // Asked by the Desk before signing out: is something here not sent yet? (session.js asks it)
  window.cloudUnsaved = () => reasons.some((reason) => reason.value.trim() !== '');

  // ---------- one request to the phone ----------
  /** What an approval changes: when these are the same as before, nothing was changed. */
  const mark = () => JSON.stringify([seen.out && seen.out.issued, seen.phones.map((phone) => [phone.role, phone.code]),
    seen.new_owner_phone]);

  async function start(what) {
    if (sending) return;
    sending = true;
    const now = turn;
    wanted = Object.assign({}, what, {mark: mark()});
    try {
      const made = await call(UPDATES + what.method, Object.assign({product: PRODUCT}, what.args), true);
      if (now !== turn) return;
      change = {id: made.change, qr: made.qr, until: Date.now() + made.expires_in_s * 1000};
      if (what.fits(String(made.value).split('\n'))) { waiting(); return; }
      // The phone would be given something else than this page said (somebody changed it meanwhile): it is not even shown.
      try { await call(CHANGES + 'change_cancel', {change: change.id}, true); } catch (e) { /* it ends by itself, and nobody has its code */ }
      if (now === turn) failed();
    } catch (error) {
      if (now !== turn) return;
      if (CLOSED.includes(error.code)) closed(error);
      else if (error.code === 'phone_not_trusted') screen('end', SAY.notTrusted, row(button('Close', load, 'ac-main')));
      else if (error.code === 'owner_only' || error.code === 'admin_needed') {
        screen('end', error.code === 'owner_only' ? SAY.ownerOnly : SAY.adminNeeded, row(button('Close', load, 'ac-main')));
      } else if (error.code === 'text_not_allowed' && view !== 'end') say(error.message); // hidden characters: what was typed stays
      else if (error.lost) settle();
      else failed();
    } finally { sending = false; }
  }

  function waiting() {
    screen('waiting', SAY.waiting,
      // A picture, so nothing in the drawing can run.
      el('img', {className: 'ac-qr', alt: 'Code for your key phone', src: 'data:image/svg+xml,' + encodeURIComponent(change.qr)}),
      el('p', {}, SAY.scan + ' ', el('strong', {id: 'ac-left'})), row(button('Cancel', () => look('change_cancel', true))));
    askAt = Date.now() + ASK_MS;
    left();
  }
  function left() {
    const seconds = Math.max(0, Math.ceil((change.until - Date.now()) / 1000));
    document.getElementById('ac-left').textContent = 'Time left: ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
  }

  /** The request's state by the server. */
  async function look(method, post) {
    const now = turn;
    asking = true;
    try {
      const found = await call(CHANGES + method, {change: change.id}, post);
      if (now !== turn) return;
      say('');
      if (found.state === 'waiting' || (found.state === 'expired' && Date.now() < change.until + LAST_SECOND_MS)) return;
      if (found.state === 'done') approved();
      else if (found.because === 'cancelled') load();
      else settle();
    } catch (error) {
      if (now !== turn) return;
      if (CLOSED.includes(error.code)) closed(error);
      else if (error.lost || error.code === 'in_progress') say(SAY.offline);
      else settle();
    } finally {
      asking = false;
      askAt = Date.now() + ASK_MS;
    }
  }

  const approved = () => wanted.done();
  function failed(again) {
    const what = wanted;
    screen('end', SAY.failed, row(button('Try again', again || (() => start(what)), 'ac-main'), button('Close', load)));
  }

  /** It did not end with a clear answer: see how things are before saying anything. */
  function settle() {
    draw('settle');
    return read(judge);
  }
  function judge() {
    if (mark() === wanted.mark) failed();
    else if (wanted.holds()) approved();
    else show(); // somebody changed something else meanwhile: what holds now
  }

  function tick() {
    if (view === 'waiting') left();
    if (asking || Date.now() < askAt) return;
    if (view === 'waiting') look('change_status');
    else if (view === 'read') read(show);
    else if (view === 'settle') read(judge);
  }
  document.addEventListener('visibilitychange', tick);
  load();
  setInterval(tick, 1000);
}());
