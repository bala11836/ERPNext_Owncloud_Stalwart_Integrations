"""Updates of the Windows client and the thin client (`products`), approved on an administrator's phone (P198): the lists, the text the phone shows, and
the check of the phone's approval. No Frappe here.

The PC trusts nothing the ERP says. It works out the same text from the list by itself, and takes the list only when a
phone it knows signed exactly that text. The same rules in Go: integrations/desktop-client/update/internal/wcu
(`list.go`, `approval.go`). Change both or neither: both tests read
integrations/desktop-client/update/internal/wcu/testdata/approvals.json. Written with AI assistance (Claude).
"""
import base64
import datetime
import hashlib
import json
import math
import re

from erpnext_drive_integrations.custom_hr import presence_rules

HEAD = 'wc-update-v2'
CALL = 'erpnext_drive_integrations.custom_hr.api.admin_setting_set'
PAGE = 'desktop_updates'
RELEASE, PHONES = 'release', 'phones'
RECOVERY, STOP = 'recovery', 'recovery_stop'      # the owner's new phone, put in by the other two; and its stop
OWNER, ADMIN, HELPER = 'owner', 'admin', 'helper'
ROLES = {OWNER: 'Owner', ADMIN: 'Administrator', HELPER: 'Second administrator, signs no updates'}   # on the phone
RECOVERY_HOURS = 24      # as in Go: so long after the later of the two signatures the owner's new phone counts
CHANNEL = 'stable'       # trial builds are approved with a throw-away key and never come here
TEST = 'test'             # a test site's: the same phones approve there, so no real PC may ever take what they sign for it
DAYS = 60                # as in Go: an approval counts for so long
ENGINE = re.compile(r'(?:[0-9.]{1,20}/)?[0-9.]{1,24}')      # "45.8.2/156.0.8078.159": Electron's version, then Chromium's
RELEASE_MAX = 4096       # characters of a release file; a real one has about 500
SERIAL_AHEAD_S = 86400
VERSION = re.compile(r'(0|[1-9]\d{0,4})(\.(0|[1-9]\d{0,4})){1,3}', re.ASCII)
PRODUCT = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9._-]{0,38}[A-Za-z0-9])')
SUM = re.compile(r'[0-9a-f]{64}')
LETTERS = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'


class RuleError(ValueError):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def written(data):
    """The one form in which a list counts: no spaces, the fields in this order (as Go writes them)."""
    return json.dumps(data, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def code(sum_hex):
    """The first 80 bits of a SHA-256 as a person compares them: 7F3K-92QM-4T6P-XW2H."""
    number = int(sum_hex[:20], 16)
    text = ''.join(LETTERS[number >> shift & 31] for shift in range(75, -1, -5))
    return '-'.join(text[i:i + 4] for i in range(0, 16, 4))


def phone_code(spki):
    return code(digest(base64.b64decode(spki)))


def _time(moment):
    return moment.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def numbers(version):
    parts = [int(n) for n in version.split('.')]
    return tuple(parts + [0] * (4 - len(parts)))


# ---------- a build that is ready ----------

def read_release(text, product, channel=CHANNEL):
    """The release file of a finished build of this product, strictly read: it comes from a person's computer."""
    try:
        if not isinstance(text, str) or len(text) > RELEASE_MAX:
            raise ValueError
        data = json.loads(text, object_pairs_hook=_once)
        package = data['package']
        good = (type(data['v']) is int and data['v'] == 1 and set(data) == {'v', 'product', 'channel', 'version', 'engine', 'phones', 'package'}
                and set(package) == {'name', 'size', 'sha256'} and PRODUCT.fullmatch(data['product'])
                and VERSION.fullmatch(data['version']) and product.package.fullmatch(package['name'])
                and type(package['size']) is int and 0 < package['size'] <= product.size_max and SUM.fullmatch(package['sha256'])
                and SUM.fullmatch(data['phones']) and ENGINE.fullmatch(data['engine']))
    except (ValueError, KeyError, TypeError, RecursionError):
        good = False
    if not good:
        raise RuleError('This is not the release file of a finished build.', 'release_invalid')
    if data['channel'] != channel:
        if data['channel'] in (CHANNEL, TEST):
            raise RuleError('This build is for the other site: a test site and a real one have their own.', 'release_channel')
        raise RuleError('This is a trial build. It is not for the PCs in use.', 'release_trial')
    if not product.takes_name(data['product']):
        raise RuleError('This build is for another product.', 'product_invalid')
    return data


def _once(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError('a name twice')
    return found


# ---------- the lists ----------

def release_list(release, serial, now, too_old_after=None, paused=False, paused_below=None):
    data = {'v': 2, 'product': release['product'], 'channel': release['channel'], 'serial': serial, 'version': release['version'],
            'issued': _time(now), 'expires': _time(now + datetime.timedelta(days=DAYS))}
    if too_old_after:
        data['too_old_after'] = datetime.date.fromisoformat(str(too_old_after)).isoformat()
    if paused:
        data['paused'] = True
    if paused_below:
        data['paused_below'] = paused_below
    data['package'] = {name: release['package'][name] for name in ('name', 'size', 'sha256')}
    return data


def shown_release(data):
    """What the phone shows and signs. All that the list can do to a PC is in it."""
    below, pause = data.get('paused_below'), 'none'
    if data.get('paused') and below:
        pause = f'every version, and later still every version older than {below}'
    elif data.get('paused'):
        pause = 'every version'
    elif below:
        pause = f'every version older than {below}'
    lines = [f'{data["product"]} {data["version"]}', f'Code {code(data["package"]["sha256"])}',
             f'Channel {data["channel"]}', f'Pause: {pause}']
    if data.get('too_old_after'):
        lines.append(f'Older versions stop after {data["too_old_after"]}')
    return '\n'.join([*lines, f'List {digest(written(data))}'])


def phones_list(product, serial, owner, admin=None, helper=None, before=None, channel=CHANNEL):
    """Whose approval counts, and for what: the owner's phone, the administrator's who signs updates too, and the second
    administrator's, who signs none. `before`: the list it follows; none for the first one, which lies in the package's
    config.json. No phone stands in two places."""
    if not PRODUCT.fullmatch(product or ''):
        raise RuleError('A product name is needed, as in config.json.', 'product_invalid')
    keys = {role: plain_key(key) for role, key in ((OWNER, owner), (ADMIN, admin), (HELPER, helper)) if key}
    if OWNER not in keys or len(set(keys.values())) != len(keys):
        raise RuleError('The list needs the owner\'s phone, and no phone can stand twice on it.', 'phones_invalid')
    if before:
        channel = before['channel']
        if before.get(ADMIN) and ADMIN not in keys:
            raise RuleError('Two people stay on the list. Put another administrator in this place.', 'admin_needed')
    data = {'v': 2, 'product': product, 'channel': channel, 'serial': serial}
    if before:
        data['prev'] = digest(written(before))
    return dict(data, **keys)


def phones_of(data):
    """{role: key} of a list of phones."""
    return {role: data[role] for role in ROLES if data.get(role)}


def signers(data):
    """The phones that approve updates; either one alone."""
    return [data[role] for role in (OWNER, ADMIN) if data.get(role)]


def product_name(shown):
    """A product name made of the shown one ("ERP Desktop": ERPDesktop), for a deployment that has none yet; None when nothing is left."""
    name = re.sub(r'[^A-Za-z0-9._-]+', '', str(shown or ''))[:40].strip('._-')
    return name if PRODUCT.fullmatch(name) else None


def plain_key(spki):
    """A phone's public key in its one spelling, as the PCs want it; also from the sign-in service's form (a dict)."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    try:
        key = presence_rules._public_key(spki if isinstance(spki, dict) else {'spki': spki})
    except presence_rules.RuleError:
        raise RuleError('A phone key could not be read.', 'phones_invalid')
    return base64.b64encode(key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).decode()


def shown_phones(data, first='Phones that approve updates of {product}'):
    return '\n'.join([first.format(product=data['product']), f'Channel {data["channel"]}',
                      *(f'{ROLES[role]} {phone_code(key)}' for role, key in phones_of(data).items()), f'List {digest(written(data))}'])


def shown_recovery(data):
    """What `admin` and `helper` both sign: this list, and that it is the owner's new phone."""
    return shown_phones(data, f'New phone of the owner, counts after {RECOVERY_HOURS} hours')


def shown_stop(data):
    """What one of the three phones on the list before signs to stop the list `data`."""
    return shown_phones(data, "Stop the owner's new phone")


SHOWN = {RELEASE: shown_release, PHONES: shown_phones, RECOVERY: shown_recovery, STOP: shown_stop}


def lowest_good(last, version, paused, false_alarm=False, told=None):
    """`paused_below` of a new list: the last one's lives on, and a version that ends a pause raises it, because those
    before it are not good. Only a false alarm frees the paused version itself. `told`: another one, by hand, for example
    when a flaw is found late, or `none`; the phone shows it."""
    last = last or {}
    lowest, was = last.get('paused_below'), last.get('version')
    if false_alarm and (not last.get('paused') or paused or version != was):
        raise RuleError('Only the paused version itself can be a false alarm.', 'pause_invalid')
    if false_alarm and told:    # it frees this one version; the older ones that were paused for a flaw stay so
        raise RuleError('A false alarm does not change which older versions are paused.', 'pause_invalid')
    if last.get('paused'):
        if numbers(version) < numbers(was):
            raise RuleError(f'Version {was} is paused. An older one cannot end that.', 'pause_invalid')
        if numbers(version) == numbers(was) and not paused and not false_alarm:
            raise RuleError(f'Version {was} is paused. A newer one ends that, or a false alarm.', 'pause_invalid')
        if numbers(version) > numbers(was) and (not lowest or numbers(version) > numbers(lowest)):
            lowest = version
    if told:
        if told != 'none' and not VERSION.fullmatch(str(told)):
            raise RuleError('A version like 1.2.3 is needed, or none.', 'pause_invalid')
        lowest = None if told == 'none' else told
    if lowest and numbers(version) < numbers(lowest):
        raise RuleError(f'Versions older than {lowest} are paused.', 'pause_invalid')
    return lowest


# ---------- the phone's approval ----------

MARK = re.compile(r'[0-9a-f]{64}')


def key_mark(key):
    """The neutral mark of a phone: SHA-256 of its public key (DER, SubjectPublicKeyInfo) as 64 small hexadecimal digits. The
    app may sign it in place of the sign-in name, because the list lies on a public server."""
    return digest(base64.b64decode(plain_key(key)))


def page_of(body):
    """The settings page a request names, strictly read; None for anything else."""
    try:
        return json.loads(body.decode('utf-8'), object_pairs_hook=_once)['page']
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


# As the PCs' reader takes a time (RFC 3339) and as the phone app writes it, 2027-01-10T17:30:00+05:30. Python alone would also take a space for the T, or +0530.
SIGNED_AT = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](?:\.[0-9]{1,9})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])')
SERIAL_AHEAD_HOURS = 24     # the reader's `serialAhead`


def _times(signed):
    """(the phone's own clock, the same corrected by what it was told of the server's), in UTC."""
    document = json.loads(presence_rules.signed_document(signed)[0])
    at = datetime.datetime.fromisoformat(document['signed_at'].replace('Z', '+00:00')).astimezone(datetime.timezone.utc)
    return at, at + datetime.timedelta(seconds=document.get('clock_offset_s') or 0)


def serial_ahead(serial, signed):
    """Whether the PCs would call this list invalid for good: its serial, the seconds of the server's clock, lies more than a day after the
    time in the signature (the reader's `inTime`). For `check`ed documents only."""
    return int(serial) > math.floor((_times(signed)[1] + datetime.timedelta(hours=SERIAL_AHEAD_HOURS)).timestamp())


def moments(signed):
    """(the earlier, the later) of the two times a signed document may mean: the phone's own clock, and the same corrected by what
    the phone was told of the server's. For `check`ed documents only."""
    at, other = _times(signed)
    return min(at, other), max(at, other)


def counts_from(*signed):
    """When the owner's new phone counts: after RECOVERY_HOURS from the later signature. The PCs work it out alike."""
    return max(moments(each)[1] for each in signed) + datetime.timedelta(hours=RECOVERY_HOURS)


def _near(data, signed, now):
    """Whether the PCs take the time of this signature at all (the reader's `inTime`): not more than a day ahead of now, nor behind the serial."""
    return _times(signed)[1] <= now + datetime.timedelta(hours=SERIAL_AHEAD_HOURS) and not serial_ahead(data['serial'], signed)


def chain_moment(chain, now, first=None):
    """(since when the owner's phone at the end of the chain counts, whether a step was signed too early), as the PCs' `follow` judges.
    chain: [(list, approval, second approval or None, stop or None)], oldest first; first: the list before them. The moment begins with
    an owner's new phone that the two put in, and stays while the same phone is the owner's; None: it always counted, or the step names a
    time that no PC takes now. now: None while a signature is taken in, so that a step dated ahead counts already, not only on its day."""
    since, owner, early, last = None, first and first[OWNER], False, 0
    lists = {digest(written(first)): first} if first else {}
    for data, said, second, stop in chain:
        if data['serial'] <= last:
            continue        # a reader takes the first link with a list, and nothing older after it
        last, before = data['serial'], lists.get(data.get('prev'))
        lists[digest(written(data))] = data
        # Over a list that the owner's phone had brought the two change nothing.
        if second and (not before or before[OWNER] != data[OWNER] and all(before.get(each) == data.get(each) for each in (ADMIN, HELPER))):
            counts = counts_from(said['signed'], second['signed'])
            early |= bool(since) and counts - datetime.timedelta(hours=RECOVERY_HOURS) < since
            if not stop:
                near = now is None or all(_near(data, each['signed'], now) for each in (said, second))
                since, owner = counts if near else None, data[OWNER]
            continue
        early |= not second and bool(since) and moments(said['signed'])[1] < since
        if data[OWNER] != owner:
            since, owner = None, data[OWNER]
    return since, early


BODY_MAX = 32 << 10     # the reader's `bodyMax`


def _flat(raw):
    """One JSON object as the PCs' reader takes it (its `flat`): no name twice, no object or list inside, nothing behind it, and no NaN."""
    def none(word):
        raise ValueError(word)
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=_once, parse_constant=none)
    if not isinstance(data, dict) or raw[-1:] != b'}' or any(isinstance(value, (dict, list)) for value in data.values()):
        raise ValueError('not one plain object')
    return data


def _plain_base64(text):
    """Whether this is the one spelling of its bytes: Python skips a strange sign, the reader refuses it."""
    return base64.urlsafe_b64encode(presence_rules.b64(text)).decode().rstrip('=') == text.rstrip('=')


def check(signed, signature, body, keys, key, shown):
    """The key (its SPKI) of the trusted phone that approved exactly this text with this very request, or a refusal. The
    PCs check the same again; this keeps the ERP from publishing what they would refuse."""
    try:
        raw, _document = presence_rules.signed_document(signed)
        by = next((spki for spki in keys if presence_rules.verify_signature({'spki': spki}, presence_rules.DECISION, raw,
                                                                            signature)), None)
    except presence_rules.RuleError:
        by = None
    if by is None:
        raise RuleError('This phone does not count for updates.', 'phone_not_trusted')
    try:
        document, sent = _flat(raw), _flat(body)
        offset = document.get('clock_offset_s')
        if not SIGNED_AT.fullmatch(document['signed_at']):
            raise ValueError
        datetime.datetime.fromisoformat(document['signed_at'].replace('Z', '+00:00'))     # a day there is
        good = (len(body) <= BODY_MAX and _plain_base64(signed) and _plain_base64(signature) and document['method'] == CALL and document['body_sha256'] == digest(body) and sent['page'] == PAGE
                and sent['key'] == key and sent['value'] == shown
                and all(isinstance(sent[each], str) and sent[each] for each in ('computer_request', 'request_id'))
                and sent['request_id'] == document['request_id']
                and (offset is None or type(offset) in (int, float) and abs(offset) <= 86400)
                # a sign-in name, or the mark of this very phone
                and document['user'] and isinstance(document['user'], str)
                and (not MARK.fullmatch(document['user']) or document['user'] == key_mark({'spki': by})))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        good = False
    if not good:
        raise RuleError('The phone approved something else.', 'approval_other')
    return by


def approval(signed, signature, body):
    return {'body': base64.b64encode(body).decode(), 'signed': signed.rstrip('='), 'signature': signature.rstrip('=')}


def publish(list_bytes, approved, chain):
    """The file the PCs read. `chain`: every later list of phones, oldest first: (list bytes, approval), and for the owner's new
    phone also the second approval and the stop, or None."""
    steps = []
    for data, *approvals in chain:
        step = zip(('approval', 'second', 'stop'), approvals)
        steps.append(dict({'list': base64.b64encode(data).decode()}, **{name: each for name, each in step if each}))
    return b'\n'.join([HEAD.encode(), written({'chain': steps, 'approval': approved}), list_bytes])
