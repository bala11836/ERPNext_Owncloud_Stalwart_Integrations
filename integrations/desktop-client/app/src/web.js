// Outside websites (CONTRACT.md 16): which host may be reached, and the filter that is the outside session's only way out.
'use strict';
const http = require('node:http');
const net = require('node:net');
const dns = require('node:dns');
const crypto = require('node:crypto');
const { parseAddress, ipv4, isHostName } = require('./core.js');

const LIMITS = { sites: 100, hosts: 400, siteHosts: 20 };
const GROUPS = ['mail', 'transfer', 'storage', 'social'];
const isHost = h => typeof h === 'string' && isHostName(h) && h.includes('.') && !h.endsWith('.') && !ipv4(h);
// Whether a name stands in a text by itself: no letter or digit of another word touches it.
const has = (text, name, after = '') => new RegExp(`(?<![a-z0-9])${name.replace(/[.\-]/g, '\\$&')}${after || '(?![a-z0-9])'}`).test(text);
const under = (host, entry) => host === entry || host.endsWith('.' + entry);

// Words typed in the + tab go to this page, only while it is on the Desk's list (owner, 27 December 2026).
const SEARCH = 'html.duckduckgo.com', RESULT = ['duckduckgo.com', SEARCH];

// web_never.json -> every host in it; null when it is not exactly in its form. Then nothing opens at all.
function readNever(text) {
  let j;
  try { j = JSON.parse(text); } catch { return null; }
  if (!j || j.version !== 1 || !j.hosts || typeof j.hosts !== 'object' || Object.keys(j.hosts).sort().join() !== [...GROUPS].sort().join()) return null;
  const all = GROUPS.flatMap(g => (Array.isArray(j.hosts[g]) ? j.hosts[g] : [null]));
  return all.every(isHost) ? all : null;
}

// The Desk's list -> clean sites, or null when anything in it is wrong: a list is taken whole or not at all.
function readSites(list) {
  if (!Array.isArray(list) || list.length > LIMITS.sites) return null;
  const out = [], ids = new Set();
  let hosts = 0;
  for (const s of list) {
    if (!s || typeof s !== 'object' || typeof s.id !== 'string' || !/^[A-Za-z0-9_-]{1,140}$/.test(s.id) || ids.has(s.id) || typeof s.name !== 'string' || !s.name || s.name.length > 200) return null;
    if (!Array.isArray(s.hosts) || !s.hosts.length || s.hosts.length > LIMITS.siteHosts || !s.hosts.every(isHost)) return null;
    const a = parseAddress(s.url);
    if (!a || a.scheme !== 'https' || a.port !== 443 || !s.hosts.some(h => under(a.host, h))) return null;
    hosts += s.hosts.length;
    const may = !s.hosts.some(h => under(SEARCH, h) || under(h, SEARCH));      // the search page is for reading
    ids.add(s.id);
    out.push({ id: s.id, name: s.name, url: s.url, hosts: [...s.hosts], media: may && s.media === true, upload: may && s.upload === true, download: may && s.download === true });
  }
  return hosts > LIMITS.hosts ? null : out;
}

class Sites {
  #ours;
  // ours: host names of our own sites; they never open here, whatever the list says.
  constructor(never, ours = []) { this.never = never; this.#ours = ours; this.list = []; }
  set(list) { const sites = readSites(list); if (!sites) return false; this.list = sites; return true; }
  clear() { this.list = []; }
  get(id) { return this.list.find(s => s.id === id) || null; }
  // The site a host belongs to, or null: refused. The list of what is never allowed wins.
  ofHost(host) {
    const h = String(host).toLowerCase().replace(/\.$/, '');
    if (!this.never || this.never.some(n => under(h, n)) || this.#ours.some(o => under(h, o))) return null;
    return this.list.find(s => s.hosts.some(x => under(h, x))) || null;
  }
  of(address) { const a = parseAddress(address); return a && a.scheme === 'https' && a.port === 443 ? this.ofHost(a.host) : null; }
  // The address to load for one that may open, or ''. Plain http is never loaded: the same place by https is.
  listed(address) { const a = parseAddress(address); return a && a.port === (a.scheme === 'https' ? 443 : 80) && this.ofHost(a.host) ? address.replace(/^http:/i, 'https:') : ''; }
  // how: 'exact', the site itself; 'short', also by the first part of its name alone, as in "erp/app"; else it and everything below it.
  // 'in': the text has it somewhere, or its short name before a slash, also with something attached.
  own(host, how) { return this.#ours.some(o => (how === 'exact' ? host === o : how === 'in' ? has(host, o) || has(host, o.split('.')[0], '/') : under(host, o) || (how === 'short' && host === o.split('.')[0]))); }
  // The address that searches for these words, or '': the search page is not on the list.
  search(words) { return this.ofHost(SEARCH) ? `https://${SEARCH}/html/?q=${encodeURIComponent(words)}` : ''; }
  // Whether an administrator could allow it at all: not what is never allowed, our own sites, a bare number, a name of the office, another port.
  mayAsk(address) {
    const a = parseAddress(address), h = a ? a.host.replace(/\.$/, '') : '';
    return !!a && !!this.never && isHost(h) && a.port === (a.scheme === 'https' ? 443 : 80) && !this.never.some(n => under(h, n)) && !this.#ours.some(o => under(h, o));
  }
}

// Where a link leads, or what a person typed -> the address as it is asked for, or ''. Without the part after #, at most 2,000 characters, no name or
// password in it.
const ADDRESS_MOST = 2000;
function askAddress(text) {
  const s = String(text).trim();
  if (!s || s.length > 65536 || /[\s\u0000-\u001f\u007f]/.test(s)) return '';
  let u;
  try { u = new URL(s); } catch { return ''; }
  if (!/^https?:$/.test(u.protocol) || u.username || u.password) return '';
  u.hash = '';
  return u.href.length <= ADDRESS_MOST && parseAddress(u.href) ? u.href : '';
}
// Address or words? What stands in the box of the + tab -> {url}, {own} for an address of our own, {words} for the search page, or {}: neither, and then nothing of it goes anywhere.
// Words that would carry something of ours outside, or a mistake, are no search: another scheme, a name with an @ and a host, a number address, a
// name of ours (own) or of a private network, a path of this PC. tests/unit/typed.json is the table that both clients keep to.
const WORDS_MOST = 200;
// Only after a dot or directly before a slash; by themselves they are everyday words, but for localhost.
const PRIVATE = ['localhost', 'local', 'localdomain', 'internal', 'intranet', 'private', 'lan', 'home', 'corp', 'home.arpa', 'ts.net'];
const MACHINES = ['server', 'nas', 'share', 'fileserver', 'printer', 'router', 'storage', 'backup', 'host', 'pc'];      // only before a slash, also with a number (nas-2/x): alone they are everyday words
const SCHEMES = /^(?:javascript|vbscript|data|file|blob|about|mailto|tel|sms|ftp|ftps|sftp|smb|ssh|ws|wss|chrome|edge|view-source|ms-[a-z-]+|filesystem|jar|res|shell|search-ms|https?):/i;
const QUOTES = /["'`\u00ab\u00bb\u2018-\u201f\u2032\u2033]/g;
const UNSEEN = /[\p{Cf}\p{Default_Ignorable_Code_Point}]/gu;
const V4 = /(?<!\d)(?<!\d\.)(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?!\.?\d)/g, V6 = /(?<![a-z0-9])[0-9a-f:.]*:[0-9a-f:.]*(?![a-z0-9])/g;
// Something of ours or of a private network anywhere in the text.
function hasInside(text, own) {
  const t = text.toLowerCase();
  return own(t, 'in') || PRIVATE.some(p => has(t, p, '/')) || MACHINES.some(m => has(t, m, '-?\\d*/')) || has(t, 'localhost') || PRIVATE.some(p => new RegExp(`[a-z0-9]\\.${p.replace('.', '\\.')}(?![a-z0-9])(?!\\.[a-z0-9])`).test(t)) ||
    [...t.matchAll(V4)].some(m => m.slice(1).every(x => x <= 255)) || [...t.matchAll(V6)].some(([m]) => net.isIPv6(m.replace(/[.]+$/, '')) || net.isIPv6(m.replace(/^:(?!:)|[.]+$/g, '').replace(/(?<!:):$/, '')));
}
function typed(text, own) {
  const s = String(text).replace(UNSEEN, '').normalize('NFKC').replace(UNSEEN, '').replace(/[\u3002\uff61]/g, '.').replace(/\s+/g, ' ').trim(), said = String(text).replace(/\s+/g, ' ').trim();
  if (!s || /[\u0000-\u001f\u007f]/.test(s)) return {};
  const inside = (host, short, path) => { const h = host.toLowerCase().replace(/^\[|\]$/g, '').replace(/\.$/, ''); return !!net.isIP(h) || own(h, short ? 'short' : '') || (path && MACHINES.includes(h)) || PRIVATE.some(p => h.endsWith('.' + p) || (h === p && (path || p === 'localhost' || p.includes('.')))); };
  const hostOf = x => { const h = x.split(/[/?#]/)[0]; return net.isIPv6(h) ? h : h.replace(/:\d*$/, ''); };
  if (!s.includes(' ')) {
    const web = /^https?:\/\//i.test(s), rest = web ? s.replace(/^https?:\/\//i, '') : s, host = hostOf(rest);
    if (web || (host.includes('.') && !/[\\@:]/.test(host) && !/^[/?#]/.test(s))) {
      const url = askAddress(web ? s : 'https://' + s), a = url && parseAddress(url);
      if (a && a.scheme === 'https' && a.port === 443 && own(a.host, 'exact')) return { own: url };
      return a && isHost(a.host.replace(/\.$/, '')) && !inside(a.host) ? { url } : {};
    }
    if (/^[a-z][a-z0-9+.-]*:/i.test(s)) return {};
  }
  if (/^[/\\]/.test(s)) return {};
  // Once as it stands, once without the quotes: "server"/share is the same place.
  const refused = s => {
    if (hasInside(s, own)) return true;
    for (const part of s.split(' ')) {
      const word = part.replace(/^[("'<\u201c\u2018]+|[)"'>,;.!\u201d\u2019]+$/g, '');
      if (/^(?:\/.|[a-z]:\/)/i.test(word) || SCHEMES.test(word) || /[a-z0-9]:\/\//i.test(word) || word.includes('\\') || /[^@]@[^@]/.test(word) || inside(hostOf(word), word.includes('/') || !s.includes(' '), word.includes('/'))) return true;
    }
    return false;
  };
  if ([s, s.replace(QUOTES, '')].some(refused)) return {};
  return said.length <= WORDS_MOST ? { words: said } : {};
}
// A link of the search page leads over its own redirect -> the address behind it; '' when that is none; null: this is no such link.
function resultOf(address, from) {
  const a = parseAddress(address), page = parseAddress(from);
  if (!a || !page || page.host !== SEARCH || a.scheme !== 'https' || a.port !== 443 || !RESULT.includes(a.host)) return null;
  let u;
  try { u = new URL(address); } catch { return null; }
  if (u.pathname !== '/l/') return null;
  const all = u.searchParams.getAll('uddg');      // this decodes it, once
  return all.length === 1 && /^https?:\/\//i.test(all[0]) ? askAddress(all[0]) : '';
}
// The search page takes its style sheet from a host that is not on the list; its own host has the same file. '' for everything else.
function styleOf(address, type, from) {
  const a = parseAddress(address), page = parseAddress(from), at = /^https:\/\/[^/]+(\/dist\/[\w.-]+\.css)$/.exec(address);
  return type === 'stylesheet' && at && a && a.host === RESULT[0] && a.port === 443 && page && page.host === SEARCH ? `https://${SEARCH}${at[1]}` : '';
}
// What people search for is for nobody: an address of the search page's owner is cut to its host.
function noSearch(address) {
  const a = parseAddress(address), h = a ? a.host.replace(/\.$/, '') : '';
  return under(h, RESULT[0]) ? `https://${h}/` : address;
}
// The page whose link led there: without what stands after the ?.
function fromAddress(address) { const a = askAddress(address); return a ? noSearch(a).split('?')[0] : ''; }

// The PC itself, its home or office network, the private network, and everything that is no ordinary internet address.
function isInside(address) {
  const p = ipv4(address);
  if (p) {
    const [a, b, c] = p;
    return a === 0 || a === 10 || a === 127 || a >= 224 || (a === 100 && b >= 64 && b <= 127) || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) ||
      (a === 192 && b === 0 && (c === 0 || c === 2)) || (a === 198 && (b === 18 || b === 19)) || (a === 198 && b === 51 && c === 100) || (a === 203 && b === 0 && c === 113) || (a === 192 && b === 88 && c === 99);
  }
  if (!net.isIPv6(address)) return true;
  // Only 2000::/3 is the internet; out of it, the ways that carry an IPv4 address inside (6to4, Teredo) and the examples' range.
  const [first, second] = new URL(`http://[${address.split('%')[0]}]/`).hostname.slice(1).split(':').map(x => parseInt(x || '0', 16));
  return !(first >= 0x2000 && first <= 0x3fff) || first === 0x2002 || (first === 0x2001 && (second === 0 || second === 0xdb8));
}

// A proxy on 127.0.0.1 with a password of this start. https only, port 443, listed hosts only. It looks the name up itself, connects
// to that same address, and never to one inside: a listed name that leads into the private network goes nowhere.
class Filter {
  #server; #sockets = new Set(); #password = crypto.randomBytes(32).toString('hex');
  static USER = 'wc-web';
  static MOST = 500;
  port = 0;
  constructor(sites, { lookup = dns.promises.lookup, inside = isInside, to = 443, blocked = () => {} } = {}) {
    const refuse = (s, code, more = '') => { s.end(`HTTP/1.1 ${code}\r\n${more}Content-Length: 0\r\nConnection: close\r\n\r\n`); };
    const wanted = Buffer.from('Basic ' + Buffer.from(`${Filter.USER}:${this.#password}`).toString('base64'));
    const known = given => { const g = Buffer.from(String(given || '')); return g.length === wanted.length && crypto.timingSafeEqual(g, wanted); };
    const ASK = 'Proxy-Authenticate: Basic realm="wc-web"\r\n';
    // Never plain http: what comes that way can be changed on the way, and nothing listed needs it.
    this.#server = http.createServer((q, a) => { if (known(q.headers['proxy-authorization'])) a.writeHead(403); else a.writeHead(407, { 'Proxy-Authenticate': 'Basic realm="wc-web"' }); a.end(); });
    this.#server.on('connection', s => { if (this.#sockets.size >= Filter.MOST) { s.destroy(); return; } this.#sockets.add(s); s.on('close', () => this.#sockets.delete(s)); s.on('error', () => {}); });
    this.#server.on('connect', async (q, s, head) => {
      s.on('error', () => s.destroy());
      if (!known(q.headers['proxy-authorization'])) return refuse(s, '407 Proxy Authentication Required', ASK);
      const m = /^([^:[\]]+):([0-9]+)$/.exec(q.url), host = m ? m[1].toLowerCase() : '';
      if (!m || m[2] !== '443' || !sites.ofHost(host)) { blocked(host); return refuse(s, '403 Forbidden'); }
      let found;
      try { found = await lookup(host, { all: true, verbatim: true }); } catch { return refuse(s, '502 Bad Gateway'); }
      const good = found.filter(f => !inside(f.address));
      if (!good.length || good.length !== found.length) { blocked(host); return refuse(s, '403 Forbidden'); }
      let up = null;
      for (const f of good.slice(0, 4)) { up = await reach(f.address, to); if (up || s.destroyed) break; }
      if (!up) return refuse(s, '502 Bad Gateway');
      if (s.destroyed || !sites.ofHost(host)) { up.destroy(); s.destroy(); return; }
      this.#sockets.add(up);
      up.host = s.host = host;
      const end = () => { up.destroy(); s.destroy(); };
      up.on('error', end).on('close', () => { this.#sockets.delete(up); s.destroy(); });
      s.on('close', end);
      s.write('HTTP/1.1 200 Connection Established\r\n\r\n');
      if (head.length) up.write(head);
      up.pipe(s).pipe(up);
    });
    this.#server.on('clientError', (e, s) => s.destroy());
    this.sites = sites;
  }
  start() { return new Promise((yes, no) => { this.#server.once('error', no); this.#server.listen(0, '127.0.0.1', () => { this.port = this.#server.address().port; yes(this.port); }); }); }
  get rules() { return { mode: 'fixed_servers', proxyRules: `http://127.0.0.1:${this.port}`, proxyBypassRules: '<-loopback>' }; }
  answer({ isProxy, host, port, realm, scheme }) {
    return this.port && isProxy && host === '127.0.0.1' && port === this.port && realm === 'wc-web' && String(scheme).toLowerCase() === 'basic' ? { user: Filter.USER, password: this.#password } : null;
  }
  // The list changed: what is open to a host that is no longer on it ends now.
  recheck() { for (const s of this.#sockets) if (s.host && !this.sites.ofHost(s.host)) s.destroy(); }
  closeAll() { for (const s of this.#sockets) s.destroy(); }
  stop() { this.port = 0; this.closeAll(); this.#server.close(); }
}

const reach = (address, port) => new Promise(done => {
  const s = net.connect({ host: address, port, timeout: 15000 });
  s.once('connect', () => { s.setTimeout(0); s.removeAllListeners(); done(s); });
  for (const bad of ['error', 'timeout']) s.once(bad, () => { s.destroy(); done(null); });
});

// What the engine must be told about a page of an outside site: everything a page may do, except downloads (without their tick) and
// "allow-modals". Without that word the engine itself prints nothing, by whatever way a page asks: Windows' print dialog could make a file. Its own
// alert and confirm go with it; src/preload-web.js puts ours in their place. The word "allow-popups-to-escape-sandbox" is missing on purpose: a new
// window has the same limits from its first moment, before any page of its own.
const SANDBOX = 'sandbox allow-scripts allow-same-origin allow-forms allow-popups allow-pointer-lock allow-orientation-lock allow-presentation ' +
  'allow-top-navigation-by-user-activation allow-storage-access-by-user-activation';
const headerOf = (headers, name) => { const k = Object.keys(headers || {}).find(x => x.toLowerCase() === name); return k ? String([].concat(headers[k])[0] || '') : ''; };
const SHOWN = /^(?:text\/(?:html|plain|css|javascript|xml)|application\/(?:xhtml\+xml|xml|json|javascript|pdf)|image\/|audio\/|video\/)/i;
// Whether the answer to a page load is a file: it says so, or the engine could not show it. pdf: an outside website's PDF is one too, because the
// engine's reader has buttons to save and to print.
function isFileAnswer(headers, pdf) {
  if (/^\s*attachment/i.test(headerOf(headers, 'content-disposition'))) return true;
  const type = headerOf(headers, 'content-type').trim();
  return !!type && (!SHOWN.test(type) || (!!pdf && /^application\/(?:x-)?pdf/i.test(type)));
}
// What a request body carries: 'file' (a form's field with a named file), 'blob' (bytes a page made, as page statistics do), or ''. The page itself made
// it; a file of the PC never reaches a page. A file field that was left empty has an empty name, and is nothing.
const PART = /content-disposition:\s*form-data;[^\r\n]*\bfilename\*?=(?:"([^"\r\n]*)"|([^;\r\n]*))[^\r\n]*/ig;
function carried(uploadData) {
  let text = '', blob = false;
  for (const p of uploadData || []) {
    if (p.file) return 'file';
    if (p.bytes) text = (text + Buffer.from(p.bytes).subarray(0, 65536).toString('latin1')).slice(-262144);
    for (const m of text.matchAll(PART)) if (m[1] || m[2]) return 'file';
    if (p.blobUUID) { if (!/filename=""[^\r\n]*\r\n(?:[^\r\n]+\r\n)*\r\n$/i.test(text)) blob = true; text = ''; }
  }
  return blob ? 'blob' : '';
}

// In every frame of an outside website, before anything can use it: no picture leaves the window.
const LOCKS = `(() => {
  delete HTMLVideoElement.prototype.requestPictureInPicture;
  Object.defineProperty(Document.prototype, 'pictureInPictureEnabled', { value: false, enumerable: true });
})()`;

// How often a site may stop the window with a question of its own (alert, confirm): three times, then not before the person has clicked in it.
class Questions {
  static MOST = 3;
  #number = 0;
  get may() { return this.#number < Questions.MOST; }
  asked() { this.#number++; }
  clicked() { this.#number = 0; }
}

module.exports = { typed, MACHINES, PRIVATE, resultOf, noSearch, styleOf, askAddress, fromAddress, Questions, LOCKS, LIMITS, readNever, readSites, Sites, isInside, Filter, SANDBOX, headerOf, isFileAnswer, carried, under };
