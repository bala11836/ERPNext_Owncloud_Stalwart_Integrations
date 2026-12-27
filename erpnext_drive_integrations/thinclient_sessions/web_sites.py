"""The list of outside websites in the admin panel, the rules with no Frappe (P374; owner, 23 December 2026: "make
the allow-list in admin configuration. so they can hand managed. and make the change quicker. like almost
immediately"; 24 December 2026: "sites need to be added because of dependance will be shown beneath the main site with
an indent", "if the site is blocked on user for want of dependent site, its captured and shown on admin panel so admin
can add it", then "go").

The page "Websites" (System Manager) keeps one row per site (its name, its address and the ticks "Upload files",
"Download files" and "Camera and microphone") and beneath it the other addresses the site needs. A save is checked here, stored, and sent to the
settings publisher next to the settings server (integrations/thinclient/settings_publisher.py), which signs and
publishes the thin clients' settings and tells them at once. Addresses a listed site's own page asked for and the
thin client refused come back with the Work session's ticket (`web_sites_api.blocked`); they are shown beneath the
site, indented and marked "Blocked", with Add and Ignore, and each new one gives one line in the alert inbox. Only
the address, the site, how many times and when are kept: never a person's name.

Since 26 December 2026 the list is the same for the thin client and the Windows client (P374, P397;
integrations/desktop-client/CONTRACT.md, section 16): a person asks for a site, an administrator answers three questions
and approves or refuses; an approval against a guideline needs a written reason and goes to the other administrators; an
address in web_never.json (private mail, file transfer, personal storage, social media) can never be approved and wins
over every listed site. Written with AI assistance (Claude).
"""
import functools
import hashlib
import ipaddress
import json
import re
import unicodedata
import urllib.parse
from pathlib import Path

FORMER_LIMITS = (20, 100)      # sites, hosts together: what a thin client with the former image takes
NEW_LIMITS = (100, 400)        # the same with the image that knows the ticks; only once every thin client has it
HOSTS_PER_SITE_MAX = 20        # tcsettings LIMITS['web.site_hosts']: the site's own address and the ones beneath it
REASON_MAX = 300
URL_MAX = 2000                 # a full address in a request, as typed or clicked
ADDRESS_DAYS = 30              # it is deleted this long after the answer, or after the question when nobody answers; the part after its "?" with the answer
CLIENTS = ('windows', 'thin')
# The settings on the record type "Thin Client Web Sites" (System Manager): default, lowest, highest.
SETTINGS = {'asks_per_day': (20, 1, 200), 'log_days': (365, 180, 3650)}
BLOCKED_PER_SITE_MAX = 50      # blocked addresses kept beneath one site; more are not recorded
BLOCKED_ITEMS_MAX = 200        # entries in one report from a thin client (tcblocked.ITEMS_MAX)
COUNT_MAX = 1000000
# The search of the outside window (owner, 27 December 2026): on the list from the start, put in once, removable like any site.
SEARCH = {'name': 'DuckDuckGo', 'address': 'https://html.duckduckgo.com/'}
SEARCHES = 'duckduckgo.com'    # what people search for is never received, kept or told: such an address is cut to its host
SITE_ID = re.compile(r'^[a-z][a-z0-9-]{0,31}$')
SITE_NAME = re.compile(r'^[\w][\w .,()&/-]{0,39}$')          # tcsettings.SITE_NAME
HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$')
PRIVATE_SUFFIXES = ('.local', '.lan', '.internal', '.home.arpa', '.ts.net', '.localhost')
STATES = ('Address', 'Blocked', 'Ignored')
ALERT_SOURCE = 'thinclient-web'
PAGE = '/thin-client-web-sites'
GROUPS = ('mail', 'transfer', 'storage', 'social')
NEVER_FILE = Path(__file__).with_name('web_never.json')
# The Public Suffix List (publicsuffix.org, MPL-2.0), both its sections, unchanged; docs/guides/thin-client-web.md says
# how to renew it. Version 2026-12-23_14-22-00_UTC.
SUFFIX_FILE = Path(__file__).with_name('public_suffix_list.txt')
SUFFIX_SHA256 = '1e517643606d13f3eff2f0b10e76e2617a257784f0737cd1e75e11134b6b52c7'
TURNS = set('\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069')   # change the direction of a text
GUIDELINES = ('not_work', 'personal_send_out')
ANSWERS = ('work', 'personal', 'send_out')
TICKS = ('media', 'upload', 'download')
CHECKED = object()             # the mark our own code puts on a record it saves; nothing sent to the server can hold it

# The page's texts (agreed by the owner, 24 December 2026; the screens table, section 4; and 26 December 2026).
TEXT_TITLE = 'Websites'
TEXT_SAVED = 'Saved. Thin clients use it within a minute.'
TEXT_NOT_SAVED = 'Not saved. Nothing was changed. Try again.'
TEXT_NOT_ADDRESS = 'This is not a web address: {text}.'
TEXT_NEVER = 'This site cannot be approved. It is for private mail, file sharing or social media.'
TEXT_OWN = 'This is our own site. It does not need to be on this list.'       # this and the next two: 27 December 2026
TEXT_ENDING = '{text} is not one website. It would allow thousands of sites. Enter the full address.'
TEXT_ENTRY = 'The list of websites has an entry that is not allowed: {host}. Remove it, so that the list works again.'
TEXT_ERROR = 'The list of websites has an error: {address}. It still works, but nobody can change it until this is fixed.'
TEXT_ENDING_LISTED = '{host} is on the list of websites. It opens thousands of sites. Remove it.'
TEXT_UPLOAD_TOO = 'People will be able to upload files to {host} too.'                          # on the page: Add / Cancel
TEXT_REQUEST = '{person} asks for {host}.'
TEXT_REASON = 'Reason: {reason}'
TEXT_GUIDELINE = {'not_work': 'This does not follow the guidelines: it is not for our work.',
                  'personal_send_out': 'This does not follow the guidelines: people can send files out with a personal '
                                       'account.'}
TEXT_ALERT = '{site} needed an address that is not allowed: {host}.'


class Invalid(ValueError):
    """A save the page refuses. code: not_address (text: what the admin typed), never, own_site,
    whole_ending (text: the address) or
    not_saved."""

    def __init__(self, code, text=''):
        super().__init__({'not_address': TEXT_NOT_ADDRESS.format(text=text), 'never': TEXT_NEVER, 'own_site': TEXT_OWN,
                          'whole_ending': TEXT_ENDING.format(text=text)}.get(
            code, TEXT_NOT_SAVED))
        self.code, self.text = code, text


class Asks(Exception):
    """A site (its place in the list) needs something from the administrator first. code: needs_answers (the three
    questions), needs_why (broken: the guidelines it does not follow) or needs_confirm (hosts: the addresses beneath it that
    files could be uploaded to as well)."""

    def __init__(self, code, index, broken=(), hosts=()):
        super().__init__(code)
        self.code, self.index, self.broken, self.hosts = code, index, list(broken), list(hosts)


def limits(all_new):
    return NEW_LIMITS if all_new else FORMER_LIMITS


def settings(values):
    """The settings in force: an empty box, 0 or a value out of range counts as the default."""
    out = {}
    for key, (default, low, high) in SETTINGS.items():
        try:
            value = int(values.get(key) or 0)
        except (TypeError, ValueError):
            value = 0
        out[key] = value if low <= value <= high else default
    return out


def host_ok(host):
    """A public host name: lower case, with a domain, no address in any form, no private name."""
    if not isinstance(host, str) or not HOST.fullmatch(host):
        return False
    labels = host.split('.')
    # A last part that is a number makes the whole an address for a browser (10.1, 0x7f.1, 1.2.3.4).
    if re.fullmatch(r'\d+|0x[0-9a-f]*', labels[-1]):
        return False
    for label in labels:
        if label.startswith('xn--'):     # punycode must stand for letters that need it
            try:
                if label[4:].encode().decode('punycode').isascii():
                    return False
            except (UnicodeError, ValueError):
                return False
    return not (host == 'localhost' or host.endswith(PRIVATE_SUFFIXES))


def _parts(text):
    """(host, the address' parts, the address as shown): https only, a host name with a domain, no address, no user name or
    port. Invalid('not_address', text) otherwise."""
    raw = (text or '').strip() if isinstance(text, str) else ''
    shown = raw[:200]
    if not raw or len(raw) > 300 or any(c.isspace() or not c.isprintable() or c == '\\' for c in raw):
        raise Invalid('not_address', shown)
    try:
        parts = urllib.parse.urlsplit(raw if '://' in raw else 'https://' + raw)
    except ValueError:
        raise Invalid('not_address', shown) from None
    host = parts.netloc.lower()
    host = host[:-1] if host.endswith('.') else host
    # A user name, a port or a bracketed address leaves a sign in the host that no host name has.
    if parts.scheme.lower() != 'https' or not host_ok(host):
        raise Invalid('not_address', shown)
    return host, parts, shown


def parse_address(text):
    """What the admin typed ("zoom.us", "https://zoom.us/signin") as (url, host). The path is one the thin client takes
    (tcsettings.plain_url: no question mark, no fragment, no quote or dollar sign): one site it refuses makes the settings
    publisher refuse the whole list (tests/test_thinclient_web_sites.py holds the two together)."""
    host, parts, shown = _parts(text)
    path = parts.path or '/'
    if not re.fullmatch(r'/[A-Za-z0-9._~!&()*+,;=:@%/-]{0,200}', path) or parts.query or parts.fragment:
        raise Invalid('not_address', shown)
    return f'https://{host}{path}', host


# ---------- the never list ----------

def read_never(text):
    """{group: (hosts)} of web_never.json's text; ValueError when it is not exactly in its form: a list that cannot be
    read must stop us, not let everything through."""
    data = json.loads(text)
    if not isinstance(data, dict) or set(data) != {'version', 'hosts'} or data['version'] != 1 \
            or not isinstance(data['hosts'], dict) or set(data['hosts']) != set(GROUPS):
        raise ValueError('web_never.json: version 1 with the four groups')
    for group, hosts in data['hosts'].items():
        if not isinstance(hosts, list) or not all(host_ok(h) for h in hosts) or len(set(hosts)) != len(hosts):
            raise ValueError(f'web_never.json: {group} is a list of host names, each once')
    return {group: tuple(data['hosts'][group]) for group in GROUPS}


@functools.lru_cache(maxsize=1)
def never_list():
    return read_never(NEVER_FILE.read_text(encoding='utf-8'))


def never(host):
    """The host, or a domain it is under, is never allowed, whatever the list says."""
    return any(_under(host, entry) for hosts in never_list().values() for entry in hosts)


# ---------- the public suffixes ----------

@functools.lru_cache(maxsize=1)
def suffix_rules():
    """The rules of the pinned Public Suffix List, in the form of a host name (punycode). ValueError when the file is not
    the pinned one: a list that cannot be trusted must stop us, not let everything through."""
    data = SUFFIX_FILE.read_bytes().replace(b'\r\n', b'\n')
    if hashlib.sha256(data).hexdigest() != SUFFIX_SHA256:
        raise ValueError('public_suffix_list.txt is not the pinned version')
    rules = (line.split()[0] for line in data.decode().splitlines() if line.strip() and not line.startswith('//'))
    return frozenset('.'.join(p if p.isascii() else 'xn--' + p.encode('punycode').decode() for p in rule.split('.'))
                     for rule in rules)


def public_suffix(host):
    """Anybody can have a name below this host (co.in, github.io): listed, it would open all of them. Also the host of a
    rule like `*.kawasaki.jp`, below which every name is such a suffix."""
    rules = suffix_rules()
    if '!' + host in rules:
        return False
    return host in rules or '*.' + host in rules or '*.' + host.partition('.')[2] in rules


def own_domain(host):
    """The domain a host is registered under (files.example.co.in: example.co.in)."""
    labels = host.split('.')
    for n in range(1, len(labels)):
        if public_suffix('.'.join(labels[n:])):
            return '.'.join(labels[n - 1:])
    return '.'.join(labels[-2:])


def ours(host, own, addresses):
    """One of our own hosts: below the domain this site is registered under, or below a host of our other applications."""
    named = [(urllib.parse.urlsplit(a if '://' in a else 'https://' + a).hostname or '') for a in addresses if isinstance(a, str) and a]
    return host_ok(own) and _under(host, own_domain(own)) or any(_under(host, h) for h in named if host_ok(h))


def refused_hosts(words, hosts, own):
    """The hosts a refusal of the settings publisher is about. Everything else it checks is checked here first, so what is
    left is the Desk's own domains (the company's profile, allowed_hosts), which only it knows: the hosts its answer names,
    else the ones under this site's own domain."""
    named = set(re.findall(r'[a-z0-9.-]+', words or ''))
    return [h for h in hosts if h in named] or [h for h in hosts if own and _under(h, own_domain(own))]


def parse_host(text):
    """An address beneath a site: a host name (a typed or pasted https:// address gives its host, whatever follows it)."""
    return _parts(text)[0]


def parse_url(text):
    """A full address in a request as (url, host): https or http, no name or password, no port of its own; without the part
    after "#". It is only read by the administrators, never opened from here. Invalid('not_address') otherwise."""
    raw = text.strip() if isinstance(text, str) else ''
    try:
        if not raw or len(raw) > URL_MAX or any(c.isspace() or not c.isprintable() or c == '\\' for c in raw):
            raise ValueError
        parts = urllib.parse.urlsplit(raw)
        host = parts.netloc.lower().removesuffix({'https': ':443', 'http': ':80'}[parts.scheme.lower()])
    except (ValueError, KeyError):
        raise Invalid('not_address') from None
    host = host[:-1] if host.endswith('.') else host
    if not host_ok(host):
        raise Invalid('not_address')
    url = raw.partition('#')[0]
    for sign, code in (('<', '%3C'), ('>', '%3E'), ('"', '%22')):      # as a browser sends them; Frappe would clean them out as markup
        url = url.replace(sign, code)
    return url, host


def asked_address(url, host):
    """(url, host) of a request: the host comes out of the address itself, and one sent beside it must be the same. A host
    alone still works."""
    if url in (None, ''):
        return '', parse_host(host)
    url, found = parse_url(url)
    url = without_search(url, found)
    if host not in (None, '') and parse_host(host) != found:
        raise Invalid('not_address')
    return url, found


def without_search(url, host):
    return f'https://{host}/' if _under(host, SEARCHES) else url


def before_query(url):
    return (url or '').partition('?')[0]


def page_before(text):
    """The page whose link led to an address, without the part after "?"; empty when it is no web address."""
    try:
        return before_query(without_search(*parse_url(text)))
    except Invalid:
        return ''


def hosts_only(text):
    """Somebody's own words with everything in them that may be an address cut to its host, for a log and an alert. When in
    doubt more is cut, not less: "GST/TDS" becomes "GST…"."""
    return re.sub(r'\S+', lambda word: _host_of_word(word[0]), text)


def _host_of_word(word):
    plain = unicodedata.normalize('NFKC', word)
    for _ in range(5):                       # %2F, and %252F
        plain = urllib.parse.unquote(plain)
    if not re.search(r'[/\\?#=@]\S', plain) and '%' not in word.rstrip('%.,;:!?)'):
        return word
    found = re.search(r'[/\\]{2,}([^\s/\\?#]*)', plain)
    host = (found[1] if found else re.split(r'[\s/\\?#=]', plain, maxsplit=1)[0]).rpartition('@')[2].partition(':')[0].strip('.,;()<>"\'')
    return host if found and host or '.' in host else host + '…'


def make_id(name, host, taken):
    """A short id for a new site, from its name (else its host), unique in `taken`."""
    base = re.sub(r'[^a-z0-9]+', '-', (name or '').lower()).strip('-') or re.sub(r'[^a-z0-9]+', '-', host).strip('-')
    if not base or not base[0].isalpha():
        base = 'site-' + base
    base = base[:28].strip('-') or 'site'
    out, n = base, 2
    while out in taken:
        out, n = f'{base[:28]}-{n}', n + 1
    return out


def _under(host, domain):
    return host == domain or host.endswith('.' + domain)


def clean(sites, most=FORMER_LIMITS, had=(), own='', had_own=()):
    """The page's list, checked: [{id (optional for a new site), name, address, media, upload, download, addresses:
    [host]}] -> rows as they are stored ({id, name, url, host, media, upload, download, addresses}). Invalid otherwise.
    had: addresses listed before; one of them that came on the never list later does not stop a save (`listing` leaves it
    out everywhere), nor does a public suffix (it stays, and the administrators are told). own: this site's own host name,
    never an outside website. had_own: the sites' own addresses before; two sites with the same one are refused, unless
    they stood there already: the second would have other answers and ticks."""
    if not isinstance(sites, list) or len(sites) > most[0]:
        raise Invalid('not_saved')
    # An id that is given stays with its site, whatever stands above it in the list.
    given = [s.get('id') for s in sites if isinstance(s, dict) and isinstance(s.get('id'), str)
             and SITE_ID.fullmatch(s['id'])]
    rows, taken, total, own_hosts = [], set(), 0, []
    for site in sites:
        if not isinstance(site, dict):
            raise Invalid('not_saved')
        name = (site.get('name') or '').strip() if isinstance(site.get('name'), str) else ''
        if not SITE_NAME.fullmatch(name):
            raise Invalid('not_saved')
        url, host = parse_address(site.get('address'))
        sid = site.get('id') if site.get('id') in given else ''
        if not sid or sid in taken:
            sid = make_id(name, host, taken | set(given))
        taken.add(sid)
        hosts = [host]
        own_hosts.append(host)
        if own_hosts.count(host) > max(1, list(had_own).count(host)):
            raise Invalid('not_saved')
        extras = site.get('addresses') or []
        if not isinstance(extras, list) or len(extras) > HOSTS_PER_SITE_MAX * 2:
            raise Invalid('not_saved')
        for text in extras:
            extra = parse_host(text)
            if never(extra) and extra not in had:      # also one the site covers: it would not open
                raise Invalid('never', extra)
            if not any(_under(extra, h) for h in hosts):
                hosts.append(extra)
        for h in hosts:
            if never(h) and h not in had:
                raise Invalid('never', h)
            if public_suffix(h) and h not in had:
                raise Invalid('whole_ending', h)
            if own and (_under(h, own) or _under(own, h)):
                raise Invalid('own_site', h)
        if len(hosts) > HOSTS_PER_SITE_MAX:
            raise Invalid('not_saved')
        total += len(hosts)
        rows.append({'id': sid, 'name': name, 'url': url, 'host': host, **{t: site.get(t) is True for t in TICKS},
                     'addresses': hosts[1:]})
    if total > most[1]:
        raise Invalid('not_saved')
    return rows


def searches(rows):
    """The hosts on the list that are the search site's."""
    return {h for r in rows for h in [r['host'], *r['addresses']] if _under(h, SEARCHES)}


def with_search(rows, most, own=''):
    """The list with SEARCH at its end, or as it is when the host is covered already. Invalid while there is no room."""
    host = parse_address(SEARCH['address'])[1]
    if allowed(host, rows):
        return rows
    new = clean([*map(as_page, rows), dict(SEARCH)], most, had={h for r in rows for h in [r['host'], *r['addresses']]}, own=own,
                had_own=[r['host'] for r in rows])[-1]
    return [*rows, {**new, 'answers': None, 'broken': [], 'why': ''}]


def listing(rows):
    """The sites a client may open, as the calls give them: {id, name, url, hosts, media, upload, download}. An address
    on the never list is left out, and a site whose own address is on it."""
    return [{'id': r['id'], 'name': r['name'], 'url': r['url'],
             'hosts': [r['host']] + [h for h in r['addresses'] if not never(h)], **{t: bool(r[t]) for t in TICKS}}
            for r in rows if not never(r['host'])]


def signed(rows):
    """What the publisher signs for the thin clients: the sites, and the ids of the sites with each tick. All three lists
    are always there, also empty: without `upload_sites` or `download_sites` a thin client lets every listed site upload
    or download (CONTRACT.md, section 16)."""
    sites = listing(rows)
    return {'sites': [{k: s[k] for k in ('id', 'name', 'url', 'hosts')} for s in sites],
            **{f'{tick}_sites': [s['id'] for s in sites if s[tick]] for tick in TICKS}}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def version(rows):
    """Which list a page shows: a save made from an older one is refused, so it never undoes a decision made since."""
    return digest([{k: r[k] for k in ('id', 'name', 'url', 'addresses', *TICKS)} for r in rows])[:16]


def as_page(row):
    """A stored row as the page sends it."""
    return {'id': row['id'], 'name': row['name'], 'address': row['url'], 'addresses': list(row['addresses']),
            **{t: row[t] for t in TICKS}}


# ---------- the guidelines ----------

def yes(value):
    """True or False of an answer as JSON or a form sends it; None when it is no answer."""
    if value is True or value is False:
        return value
    return {'1': True, 'true': True, '0': False, 'false': False}.get(str(value).strip().lower())


def answers(given):
    """The three answers {work, personal, send_out}, or None when one is missing."""
    got = {k: yes(given.get(k)) for k in ANSWERS} if isinstance(given, dict) else {}
    return got if got and None not in got.values() else None


def reason(text):
    """A written reason, 1 to REASON_MAX characters, else ''. Without control characters and the ones that turn the
    direction of a text: another person reads it, and it must read as it was written."""
    text = ''.join(c for c in text if c.isspace() or not (c in TURNS or unicodedata.category(c) in ('Cc', 'Cs'))) \
        if isinstance(text, str) else ''
    text = ' '.join(text.split())
    return text if len(text) <= REASON_MAX else ''


def broken(given, upload):
    """The guidelines a site does not follow. With the upload tick files can be sent out, whatever was answered."""
    out = [] if given['work'] else ['not_work']
    return out + (['personal_send_out'] if given['personal'] and (given['send_out'] or upload) else [])


def stricter(one, other):
    """Two answers to the same three questions, made one: whatever speaks against the site counts."""
    return {'work': one['work'] and other['work'], 'personal': one['personal'] or other['personal'],
            'send_out': one['send_out'] or other['send_out']}


def review(rows, old, given, earlier=()):
    """Nothing gets on the list without the questions. rows: the new list (`clean`), old: the stored one, given: for each
    row what the page sent ({work, personal, send_out, why}). A new site, one whose own address became another, and one
    that gets the upload tick are judged; Asks when an answer or a written reason is missing. earlier: [(host, answers)]
    of sites removed before: taking a site off and adding it again does not make its answers milder. Puts `answers`, `broken`
    and `why` into the rows; returns the rows approved against a guideline just now."""
    before = {r['id']: r for r in old}
    earlier = [*earlier, *((r['host'], r['answers']) for r in old if r.get('answers'))]
    against = []
    for index, (row, said) in enumerate(zip(rows, given)):
        was = before.get(row['id'])
        was = was if was and was['host'] == row['host'] else None
        for key, empty in (('answers', None), ('broken', []), ('why', '')):
            row[key] = was.get(key, empty) if was else empty
        if was and (was['upload'] or not row['upload']):
            continue
        # An answer given before stands: it cannot be answered another way to get the tick.
        if row['answers'] is None:
            row['answers'] = answers(said)
            if row['answers'] is None:
                raise Asks('needs_answers', index)
            for host, kept in earlier:
                if host == row['host']:
                    row['answers'] = stricter(row['answers'], kept)
        codes = broken(row['answers'], row['upload'])
        if set(codes) - set(row['broken']):
            why = reason(said.get('why'))
            if not why:
                raise Asks('needs_why', index, codes)
            row['why'] = why
            against.append(row)
        row['broken'] = codes
    return against


def confirm(rows, old, given):
    """Beneath a site with the upload tick an address gets the files too, so the administrator says yes to each that does not
    get them yet: a new address, and all of them when the tick is new (given: `confirmed`, a list of addresses). Asks
    needs_confirm otherwise."""
    before = {r['id']: r for r in old}
    for index, (row, sent) in enumerate(zip(rows, given)):
        was = before.get(row['id'])
        had = was['addresses'] if was and was['upload'] and was['host'] == row['host'] else []
        listed = sent.get('confirmed') if isinstance(sent.get('confirmed'), list) else []
        yes_to = {h for text in listed for h in _host(text)}
        missing = [h for h in row['addresses'] if h not in had and h not in yes_to] if row['upload'] else []
        if missing:
            raise Asks('needs_confirm', index, hosts=missing)


def changes(old, new):
    """[(action, site id, host, detail)]: what a save changed, for the log."""
    before, after, out = {r['id']: r for r in old}, {r['id']: r for r in new}, []

    def gone(r):       # with the answers given for it: `review` reads them when the address comes back
        return [('site_removed', r['id'], r['host'], r['name'])] + (
            [('answers', r['id'], r['host'], ' '.join(k for k in ANSWERS if r['answers'][k]))] if r.get('answers') else [])
    for sid, r in after.items():
        was = before.get(sid)
        if was and was['host'] != r['host']:
            out += gone(was)
            was = None
        if not was:
            out.append(('site_added', sid, r['host'], r['name']))
            was = {**r, 'addresses': [], **{t: False for t in TICKS}}
        if (was['name'], was['url']) != (r['name'], r['url']):
            out.append(('site_changed', sid, r['host'], f"{was['name']} {was['url']} -> {r['name']} {r['url']}"))
        out += [(f'{t}_{"on" if r[t] else "off"}', sid, r['host'], '') for t in TICKS if was[t] != r[t]]
        out += [('address_added', sid, h, 'upload' if r['upload'] else '') for h in r['addresses'] if h not in was['addresses']]
        out += [('address_removed', sid, h, '') for h in was['addresses'] if h not in r['addresses']]
    return out + [line for sid, r in before.items() if sid not in after for line in gone(r)]


def said(detail):
    """The answers in the log's line `answers`."""
    return {k: k in (detail or '').split() for k in ANSWERS}


def from_signed(got):
    """The publisher's list in force (GET /sites) as rows: the first host is the site's own. As on a thin client, a list
    from before the ticks (no `upload_sites` or `download_sites` in it) means that every site has them. Invalid when one
    site cannot be taken as it is: none may drop out of the list unseen."""
    rows, got = [], got or {}
    if not isinstance(got.get('sites'), list):
        raise Invalid('not_saved')
    for site in got['sites']:
        if not isinstance(site, dict) or not isinstance(site.get('hosts'), list) or not site['hosts']:
            raise Invalid('not_saved')
        try:
            own = parse_host(site.get('url'))
        except Invalid:
            own = ''
        rows.append({'id': site.get('id'), 'name': site.get('name'), 'address': site.get('url'),
                     'media': site.get('id') in (got.get('media_sites') or []), 
                     **{t: f'{t}_sites' not in got or site.get('id') in (got[f'{t}_sites'] or [])
                        for t in ('upload', 'download')},
                     'addresses': [h for h in site['hosts'] if h != own]})
    own = [h for r in rows for h in _host(r['address'])]
    return clean(rows, NEW_LIMITS, had={*own, *(h for r in rows for h in r['addresses'])}, had_own=own)


def _host(address):
    try:
        return [parse_host(address)]
    except Invalid:
        return []


def allowed(host, rows):
    return not never(host) and any(covered(host, rows, r['id']) for r in rows)


def covered(host, rows, site_id):
    """The host is already one of the site's own addresses (with its subdomains)."""
    for r in rows:
        if r['id'] == site_id:
            return any(_under(host, h) for h in [r['host']] + list(r['addresses']))
    return False


def merge_blocked(blocked, items, rows, now):
    """A thin client's report, added to the blocked rows ({(site_id, host): {state, times, last_seen}}, state Blocked or
    Ignored). Entries for a site that is not listed, for the search site, or an address the site already has, are left out. Returns the
    (site_id, host) pairs that are new (one alert line each). Ignored ones are counted, never shown again."""
    ids = {r['id'] for r in rows if not searches([r])}       # where a search led says what was searched for
    new = []
    per_site = {}
    for (sid, _host) in blocked:
        per_site[sid] = per_site.get(sid, 0) + 1
    for item in (items if isinstance(items, list) else [])[:BLOCKED_ITEMS_MAX]:
        if not isinstance(item, dict):
            continue
        sid, host, count = item.get('site'), item.get('host'), item.get('count')
        if sid not in ids or not host_ok(host) or never(host) or public_suffix(host) \
                or covered(host, rows, sid):
            continue
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            continue
        key = (sid, host)
        got = blocked.get(key)
        if got is None:
            if per_site.get(sid, 0) >= BLOCKED_PER_SITE_MAX:
                continue
            per_site[sid] = per_site.get(sid, 0) + 1
            got = blocked[key] = {'state': 'Blocked', 'times': 0, 'last_seen': now}
            new.append(key)
        got['times'] = min(got['times'] + count, COUNT_MAX)
        got['last_seen'] = max(got['last_seen'], now)
    return new


def alert(site_name, host):
    """The alert inbox's line for a new blocked address (once per address)."""
    key = 'web-blocked:' + hashlib.sha256(f'{site_name}\n{host}'.encode()).hexdigest()[:24]
    return {'key': key, 'severity': 'info', 'state': 'open', 'title': TEXT_ALERT.format(site=site_name, host=host)[:140],
            'detail': '', 'host': '', 'link': PAGE}


def code_alert(code, subject='', detail='', state='open'):
    """The alert inbox's line for something no agreed text says yet: its code, and what it is about."""
    return {'key': 'web-code:' + hashlib.sha256(f'{code}\n{subject}'.encode()).hexdigest()[:24], 'severity': 'warning',
            'state': state, 'title': f'{TEXT_TITLE}: {code} {subject}'.strip()[:140], 'detail': detail, 'host': '', 'link': PAGE}


def text_alert(code, subject, text, link=PAGE):
    """The same line with its agreed text; code_alert closes it. A text too long for a title stands whole in the detail."""
    return {**code_alert(code, subject, text if len(text) > 140 else ''), 'title': text[:140], 'link': link}


def entry_alert(host):
    """The alert inbox's line for a stored list the publisher refuses because of this entry: the clients go on with the
    list before it until the entry is gone."""
    return text_alert('list_refused', '', TEXT_ENTRY.format(host=host), PAGE + '#ws-sites')


def request_alert(person, host, why, state='open'):
    """The alert inbox's line for a request (one per address), closed when it is decided."""
    return {'key': 'web-asked:' + hashlib.sha256(host.encode()).hexdigest()[:24], 'severity': 'info', 'state': state,
            'title': TEXT_REQUEST.format(person=person, host=host)[:140],
            'detail': TEXT_REASON.format(reason=why) if why else '', 'host': '', 'link': PAGE}


def guideline_alert(row, person, now):
    """The alert inbox's line for the other administrators: approved against a guideline, by whom and why."""
    said = ' '.join(TEXT_GUIDELINE[code] for code in row['broken'])
    return {'key': 'web-against:' + hashlib.sha256(f"{row['host']}\n{now}".encode()).hexdigest()[:24],
            'severity': 'warning', 'state': 'open', 'title': f"{row['host']}: {said}"[:140],
            'detail': f"{row['host']}: {said}\n{person}: {row['why']}", 'host': '', 'link': PAGE}


def publisher_config(raw):
    """Site config `cloud_thinclient_settings_publisher` {"url": "http://<private address>:8088", "token": "..."},
    checked; None when it is not set (the page then cannot save). Errors name no secret."""
    if not isinstance(raw, dict) or raw.get('enabled') is False:
        return None
    parts = urllib.parse.urlsplit(raw.get('url') or '')
    host = parts.hostname or ''
    ok = False
    if not (parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/')):
        if parts.scheme == 'https' and re.fullmatch(r'[a-z0-9.-]+', host):
            ok = True
        elif parts.scheme == 'http':
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                address = None
            ok = bool(address and not address.is_loopback and (
                address.is_private or address in ipaddress.ip_network('100.64.0.0/10')))
    token = raw.get('token') or ''
    if not ok or not re.fullmatch(r'[A-Za-z0-9._~-]{32,200}', token):
        return None
    return {'url': f'{parts.scheme}://{parts.netloc}', 'token': token}
