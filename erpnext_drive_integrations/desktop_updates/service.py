"""Updates of the Windows client and of the thin client (P198): a finished build waits here until one administrator approves it on their phone.

There is no signing key on this server, on GitHub or on a computer. The administrator starts the approval on their own
signed-in computer in P364's way (`custom_hr.computer_changes`): the QR code, the page and the fingerprint of today's
phone app. What the phone signs, "value", is a text with the version, a short code of the package, any pause and the
SHA-256 of the exact list. The PCs work out the same text and check the signature by themselves (`rules`), so this server
can hold a list back, but cannot make one.

Which phones count is a list too: the owner's, the administrator's who signs updates as well, and the second administrator's,
who signs none (owner, 27 December 2026). The first list is made from the owner's own phone (`first_phones`) and goes into the
config.json of the package; each later one is approved on the owner's phone and travels to the PCs with the updates. The one
other change: the owner's phone is lost, and the other two put in the new one together (`start_owner_phone`); it counts after
24 hours, and each of the three phones of the old list can stop it alone (`stop_owner_phone`). An approval of an update counts for 60 days. The PCs check all of
it again.

Every call names its product, and `products` holds what differs. Each product has its own builds, phones and chain; a row's
`product` decides which, and nothing of one is read for the other. A product that is off is refused everywhere.

`Desktop Release`: the release file of a build. `Desktop Update List`: every list that waited or was approved, with what
the phone sent. Both are written here only, and nothing in them is a right: the PCs check it all again.

Refusal codes: those of P364, and `release_invalid`, `release_trial`, `release_exists`, `release_unknown`,
`release_older`, `release_phones`, `pause_invalid`, `day_invalid`, `product_invalid`, `product_unknown`, `product_off`,
`field_not_possible`, `phones_invalid`, `phones_exist`, `phones_missing`, `phone_not_trusted`, `person_invalid`, `approval_other`, `nothing_to_change`, `owner_only`, `test_site` (a test
site has the owner's phone alone), `admin_needed` (a real one needs two for an update), `recovery_waiting`, `recovery_possible`,
`recovery_not_possible`, `recovery_second`, `recovery_over`, `owner_phone_counts`; `signature_expired` also when the phone's time lies
before the moment from which the owner's phone counts.
Written with AI assistance (Claude).
"""
import datetime
import json
import os
import tempfile

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import access, admin_phone, administrators, ownership, presence
from erpnext_drive_integrations.custom_hr import presence_rules
from erpnext_drive_integrations.desktop_updates import products, rules

RELEASES = 'Desktop Release'
LISTS = 'Desktop Update List'
WAITING, HALF, APPROVED = 'Waiting', 'Approved by one', 'Approved'
KINDS = {rules.RELEASE: 'Update', rules.PHONES: 'Phones', rules.RECOVERY: 'Phones', rules.STOP: 'Phones'}
HALF_DAYS = 3        # so long the first of the two signatures waits for the second
NEWS_DAYS = 30       # so long the owner's notice stands in the Desk's fixed place when it is not read
# The agreed texts for the owner (27 December 2026).
CAN = ("{person}'s phone can now approve updates. {by} approved this on {day} at {time}. If this is not right, open the updates page and "
       'take the phone off the list.')
CANNOT = "{person}'s phone can no longer approve updates. {by} approved this on {day} at {time}."
# To the owner at the first of the two approvals (owner, 27 December 2026).
ONE_OF_TWO = '{by} approved a new phone for you to approve updates. {other} has to approve it too. If this is not right, call {other} now.'
NEW_OWNER = ('{admin} and {helper} put in a new phone for you to approve updates. It counts from {day} at {time}. If this is not right, call '
             '{helper} or {admin} now. Either of them can stop it.')
STOPPED = "{person}'s new phone for updates was stopped. The old one stays on the list."
# What the phone signs lies on a public server afterwards. So the signed request has this for its reason, always the same;
# what the administrator typed stays in `Desktop Update List` and the Activity Log.
REASON = 'Approval of updates'
FOLDER = 'desktop_updates_folder'     # site config: where `write_published` puts the lists; not set: off
NAME = 'desktop_updates_product'      # site config: `product` in the Windows client's config.json; not set: made of its shown name
ROW = ['name', 'product', 'kind', 'reason', 'state', 'serial', 'based_on', 'list_text', 'approval', 'approved_key', 'approved_by', 'approved_on',
       'change_id', 'people', 'second_approval', 'stop_approval', 'notice']


def _refuse(error):
    presence.refuse(_(str(error)), error.code, frappe.ValidationError)


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def _computer():
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = computer_changes.require_admin_computer()
    _may(user)
    return user, record


# ---------- whose phone it is ----------

def _administrators():
    """The administrators who can act now: enabled, still working here and not paused."""
    state = ownership.current()
    if state is not None:
        return administrators.active(state)
    return [user for user in administrators.holders() if access.works_here(user)]


def _may(user):
    """A key in the list gives nothing by itself: the person must be an administrator now, on the computer and on the phone."""
    if administrators.paused(user):
        administrators.refuse('admin_paused', frappe.AuthenticationError)
    if user not in _administrators():
        presence.refuse(_('Only the admin can do this.'), 'not_allowed', frappe.PermissionError)


def _phones_of_administrators():
    """{phone key: person} of everyone who can act now. Someone without a phone is left out; a sign-in service that does not
    answer is a refusal, never "nobody"."""
    found = {}
    for user in _administrators():
        if administrators._phone_ready(user):
            found[_own_key(user)] = user
    return found


def _new_beginning_needed(phones):
    """Refused while the list can still go on: the owner's phone works, or the other two can put in the new one."""
    present = _phones_of_administrators()
    if phones['owner'] in present:
        _refuse(rules.RuleError('There is a list of phones already. Add a phone to it.', 'phones_exist'))
    if _can_help(phones, present):
        _refuse(rules.RuleError('The two administrators can put in the new phone.', 'recovery_possible'))


def _can_help(phones, present):
    """Whether the administrator and the second one can put in the owner's new phone now: both can act, and the three are three people."""
    pair, owners = _pair(phones), ownership.users()
    return bool(pair) and all(key in present for key in pair) and len(owners) == 1 \
        and not _one_person([*owners, *(present[key] for key in pair)])


def _one_person(users):
    """Why these accounts are not as many people: a refusal code, or None. An employee has one account, so whoever has no employee
    record may be anybody's second account, the owner too: an owner without one could be their own administrator."""
    who = [user and presence.employee_of(user) for user in users]
    return 'person_unknown' if not all(who) else 'person_same' if len(set(who)) != len(who) else None


def _two_people(users):
    code = _one_person(users.values())
    if code:
        _refuse(rules.RuleError('Each phone on the list belongs to another person, with an employee record.', code))


def _placed(phones, data):
    """The roles that have another phone in `data`. Only a change that puts somebody in is looked at: a phone can always be taken off."""
    was = rules.phones_of(phones)
    return [role for role, key in rules.phones_of(data).items() if was.get(role) != key]


def _users(people, phones):
    """{role: account} of a list of phones, by the names kept with it."""
    return {role: people.get(rules.phone_code(key)) for role, key in rules.phones_of(phones).items()}


def _pair(phones):
    """The two who can put in the owner's new phone, or None."""
    pair = [phones.get(rules.ADMIN), phones.get(rules.HELPER)]
    return pair if all(pair) else None


def _test_site():
    """A test site's list holds the owner's phone alone (owner, 27 December 2026)."""
    return bool(frappe.conf.get('cloud_test_copy') or frappe.conf.get('onboarding_test_copy')
                or os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test')


def _channel():
    """Whose lists and builds these are. The database of a test site is a copy of the real one and the same phones approve on both, so
    each sees, signs and publishes only its own: a real PC refuses every list of the test channel."""
    return rules.TEST if _test_site() else rules.CHANNEL


def _here(product=None, **more):
    """The filter for this site's own records."""
    return dict(more, channel=_channel(), **({'product': product.key} if product else {}))


def _two_needed(phones, paused):
    """A real site always has two people for the updates. A pause is asked for by whoever is there."""
    if not paused and not phones.get(rules.ADMIN) and not _test_site():
        _refuse(rules.RuleError('Add an administrator\'s phone first. Updates need two people here.', 'admin_needed'))


def _owner():
    """The owner's account: the one whose phone may take the owner's place on the list."""
    found = ownership.users()
    if len(found) != 1:
        _refuse(rules.RuleError('The owner is not known.', 'recovery_not_possible'))
    return found[0]


def _product(key):
    found = products.ALL.get(key) if isinstance(key, str) else None
    if not found:
        _refuse(rules.RuleError('Say which product: ' + ' or '.join(products.ALL) + '.', 'product_unknown'))
    if not found.on:
        _refuse(rules.RuleError('Updates of this product are not switched on yet.', 'product_off'))
    return found


# ---------- what is stored ----------

def _newest(product, key, lock=False):
    """The newest approved list of a product and a kind (the first list of phones counts as approved), or None. `lock`: until this
    request ends, so that two approvals at the same moment cannot both follow the same list."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        name = frappe.db.get_value(LISTS, _here(product, kind=KINDS[key], state=APPROVED), 'name', order_by='serial desc',
                                   for_update=lock)
        return frappe.db.get_value(LISTS, name, ROW, as_dict=True, for_update=lock) if name else None
    except request_log._busy():
        request_log.in_progress()


def _data(row):
    return json.loads(row.list_text) if row else None


def _phones(product, lock=False):
    """The list of phones that counts now: (its row, the list)."""
    if not _newest(product, rules.PHONES, lock):
        _refuse(rules.RuleError('No phone counts for updates yet. The owner adds the first one.', 'phones_missing'))
    row = _counting(product)
    return row, _data(row)


def _counts_from(row):
    """When the owner's new phone of this row counts, as the PCs work it out."""
    return rules.counts_from(*(json.loads(each)['signed'] for each in (row.approval, row.second_approval)))


def _standing(product):
    """(the last list that an owner's phone signed, the row with the owner's new phone after it or None)."""
    last = new = None
    for row in _chain(product, True):
        if row.stop_approval:
            continue
        if row.second_approval:
            last, new = new or last, row
        else:
            last, new = row, None
    return last, new


def _counting(product):
    last, new = _standing(product)
    return new if new and _counts_from(new) <= _utc() else last


def _new_owner(product):
    """The row with the owner's new phone while it does not count yet; None when there is none."""
    new = _standing(product)[1]
    return new if new and _counts_from(new) > _utc() else None


def _none_waits(new):
    if new:
        _refuse(rules.RuleError("The owner's new phone is on its way. Stop it first, or wait until it counts.", 'recovery_waiting'))


def _own_key(user):
    """This person's key phone, as the PCs write it."""
    try:
        return rules.plain_key(presence._key_of(user))
    except rules.RuleError as error:
        _refuse(error)


def _serial(*rows):
    """The clock's seconds, and always more than the last one's: a PC never takes a lower serial."""
    return max([int(_utc().timestamp()), *(int(row.serial) + 1 for row in rows if row)])


def _write(doctype, **values):
    doc = frappe.get_doc(dict(values, doctype=doctype))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    return doc


# ---------- on the computer ----------

def first_phones(product, name=None):
    """The owner's own phone is the first that counts for this product: only the owner, on their own signed-in computer. Answers
    `trusted_phones` for the product's settings and the phone's code. `name`: the Windows client's `product` in config.json;
    without it the one of the list before, of the site config, or made of the shown name. The thin client's is fixed. May be
    made again until the first update is approved; after that another phone needs an approval."""
    user, _record = _computer()
    product = _product(product)
    if not access.is_owner():
        presence.refuse(_('Only the owner can do this.'), 'owner_only', frappe.PermissionError)
    before = _newest(product, rules.PHONES, lock=True)
    name = (name or product.name or (_data(before) or {}).get('product') or frappe.conf.get(NAME)
            or rules.product_name(presence.setting('windows_client_name')))
    if not product.takes_name(name):
        _refuse(rules.RuleError('A product name is needed, as in config.json.', 'product_invalid'))
    if before and (before.approval or _newest(product, rules.RELEASE)):
        _refuse(rules.RuleError('There is a list of phones already. Add a phone to it.', 'phones_exist'))
    try:
        data = rules.phones_list(name, _serial(before), _own_key(user), channel=_channel())
    except rules.RuleError as error:
        _refuse(error)
    _write(LISTS, **_here(product), kind=KINDS[rules.PHONES], state=APPROVED, serial=data['serial'], list_text=rules.written(data).decode(),
           approved_by=user, approved_on=frappe.utils.now_datetime(), people=_named(None, data, {data['owner']: user}))
    admin_phone.record(user, f'first phone for updates of {product.called}: {rules.phone_code(data["owner"])}', '')
    return {'trusted_phones': data, 'code': rules.phone_code(data['owner'])}


def restart_phones(product, reason):
    """The owner's phone is lost and the other two cannot put in the new one: the owner, who is an administrator too, asks for a
    list that begins again with their own phone, and approves it on that phone. Refused while the list can go on without it
    (`phones_exist`, `recovery_possible`). The old lists stay in the records. No PC takes the new list by itself: each needs a new
    setup file with the new `trusted_phones`, which this answers beside P364's code; they count once the phone has approved."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    product = _product(product)
    if not access.is_owner():
        presence.refuse(_('Only the owner can do this.'), 'owner_only', frappe.PermissionError)
    before, phones = _phones(product)
    _new_beginning_needed(phones)
    try:
        data = rules.phones_list(phones['product'], _serial(_newest(product, rules.PHONES), _newest(product, rules.RELEASE)),
                                 _own_key(user), channel=_channel())
    except rules.RuleError as error:
        _refuse(error)
    reason = computer_changes.typed_reason(reason)
    answer = computer_changes.keep(user, record, rules.PAGE, rules.PHONES, _short(rules.shown_phones(phones)),
                                   rules.shown_phones(data), REASON,
                                   lambda change: _wait(product, rules.PHONES, data, before, reason, change,
                                                        _named(None, data, {data['owner']: user})))
    return dict(answer, trusted_phones=data)


def add_release(product, text):
    """The release file of a finished build. It changes nothing on any PC."""
    user, _record = _computer()
    product = _product(product)
    try:
        data = rules.read_release(text, product, _channel())
    except rules.RuleError as error:
        _refuse(error)
    _row, phones = _phones(product)
    if data['product'] != phones['product']:
        _refuse(rules.RuleError('This build is for another product.', 'product_invalid'))
    _known_phones(product, data)
    kept = frappe.db.get_value(RELEASES, _here(product, version=data['version']), ['name', 'release_text'], as_dict=True)
    if kept and json.loads(kept.release_text)['package'] != data['package']:
        _refuse(rules.RuleError('This version is here already, as another package.', 'release_exists'))
    if not kept:
        _write(RELEASES, **_here(product), version=data['version'], code=rules.code(data['package']['sha256']), engine=data['engine'],
               release_text=json.dumps(data, sort_keys=True), added_by=user)
    return {'product': product.key, 'version': data['version'], 'code': rules.code(data['package']['sha256'])}


def _known_phones(product, release):
    if release['phones'] not in _known(product):
        # A PC installed from it would trust phones that nobody here approved.
        _refuse(rules.RuleError('The phones in this build are not the ones known here.', 'release_phones'))


def _known(product):
    """The lists a build may have been made with: each that counts or counted; not one that waits or was stopped."""
    waits = _new_owner(product)
    return [rules.digest(row.list_text.encode()) for row in _chain(product, True)
            if not row.stop_approval and not (waits and row.name == waits.name)]


def start_release(product, version, reason, paused=0, false_alarm=0, too_old_after=None, paused_below=None):
    """Ask for the approval of a version: a new one, the same again before its 60 days end, or a pause (`paused`) and its
    end. `paused_below`: another lowest good version, or `none`. Answers P364's code for the phone."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    product = _product(product)
    _row, phones = _phones(product)
    _require_trusted(user, phones)
    _two_needed(phones, frappe.utils.cint(paused) == 1)
    kept = frappe.db.get_value(RELEASES, _here(product, version=str(version or '')), 'release_text')
    if not kept:
        _refuse(rules.RuleError('This version is not here. Add its release file first.', 'release_unknown'))
    before = _newest(product, rules.RELEASE)
    last, paused, false_alarm = _data(before), frappe.utils.cint(paused) == 1, frappe.utils.cint(false_alarm) == 1
    release = json.loads(kept)
    _known_phones(product, release)     # not one from before a new beginning
    if last and rules.numbers(release['version']) < rules.numbers(last['version']):
        _refuse(rules.RuleError(f'Version {last["version"]} is out. The PCs do not go back.', 'release_older'))
    try:
        if too_old_after:
            too_old_after = datetime.date.fromisoformat(str(too_old_after))
    except ValueError:
        _refuse(rules.RuleError('A day like 2027-01-31 is needed.', 'day_invalid'))
    try:
        below = rules.lowest_good(last, release['version'], paused, false_alarm, paused_below)
        data = rules.release_list(release, _serial(before, _newest(product, rules.PHONES)), _utc(), too_old_after, paused, below)
    except rules.RuleError as error:
        _refuse(error)
    if ({'too_old_after', 'paused', 'paused_below'} & set(data)) - product.fields:
        _refuse(rules.RuleError('This product cannot do that. Its computers would refuse the list.', 'field_not_possible'))
    reason = computer_changes.typed_reason(reason)
    return computer_changes.keep(user, record, rules.PAGE, rules.RELEASE, _short(rules.shown_release(last)) if last else '',
                                 rules.shown_release(data), REASON,
                                 lambda change: _wait(product, rules.RELEASE, data, before, reason, change))


def start_phones(product, reason, add=None, remove=None, helper=None, owner=0):
    """Ask for a change of the phones that count; only the owner's phone approves one. `add`: the administrator who signs updates
    too, in place of the one before; `helper`: the second administrator, who signs none, in place of the one before; `remove`: a
    phone by its code, never the owner's; `owner`: the ownership was passed on, so the new owner's phone takes this one's place."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    product = _product(product)
    before, phones = _phones(product)
    passed_on = frappe.utils.cint(owner) == 1
    if not (passed_on or access.is_owner()):
        presence.refuse(_('Only the owner can change this list.'), 'owner_only', frappe.PermissionError)
    if _own_key(user) != phones['owner']:
        _not_this_phone()
    _none_waits(_new_owner(product))
    keys, new = rules.phones_of(phones), {}
    if remove:
        if str(remove) == rules.phone_code(phones['owner']):
            _refuse(rules.RuleError("The owner's phone stays on the list.", 'phones_invalid'))
        keys = {role: key for role, key in keys.items() if rules.phone_code(key) != str(remove)}
    for role, person in ((rules.ADMIN, add), (rules.HELPER, helper), (rules.OWNER, _owner() if passed_on else None)):
        if not person:
            continue
        if role != rules.OWNER and _test_site():
            _refuse(rules.RuleError("On a test site only the owner's phone counts.", 'test_site'))
        if person not in _administrators():
            _refuse(rules.RuleError('Only an administrator\'s phone can count.', 'person_invalid'))
        key = _own_key(person)
        if key == keys['owner']:
            _refuse(rules.RuleError('This changes nothing.', 'nothing_to_change'))
        keys = {other: kept for other, kept in keys.items() if kept != key}     # a phone stands in one place only
        keys[role], new[key] = key, person
    if keys == rules.phones_of(phones):
        _refuse(rules.RuleError('This changes nothing.', 'nothing_to_change'))
    try:
        data = rules.phones_list(phones['product'], _serial(_newest(product, rules.PHONES)), before=phones, **keys)
    except rules.RuleError as error:
        _refuse(error)
    people = _named(before, data, new)
    if _placed(phones, data):
        _two_people(_users(json.loads(people), data))
    reason = computer_changes.typed_reason(reason)
    return computer_changes.keep(user, record, rules.PAGE, rules.PHONES, _short(rules.shown_phones(phones)),
                                 rules.shown_phones(data), REASON,
                                 lambda change: _wait(product, rules.PHONES, data, before, reason, change, people))


def start_owner_phone(product, reason):
    """The owner's phone is lost: the administrator and the second one put in the owner's new one, nothing else. Each asks and
    approves for themselves; the second within HALF_DAYS. The new phone is the key phone of the owner's account now, which the
    owner got through getting ownership back (`owner_recovery`) or as everybody with a new phone."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    product = _product(product)
    before, phones = _phones(product)
    own = _own_key(user)
    if own not in (phones.get(rules.ADMIN), phones.get(rules.HELPER)):
        _not_this_phone()
    pair = _pair(phones)
    if not pair:
        _refuse(rules.RuleError('Two administrators on the list are needed for this.', 'recovery_not_possible'))
    _none_waits(_new_owner(product))
    owner = _owner()
    _two_people(dict(_users(_people(before), phones), owner=owner))
    if owner not in _administrators():
        _refuse(rules.RuleError('Only an administrator\'s phone can count.', 'person_invalid'))
    key = _own_key(owner)
    if key == phones['owner']:
        _refuse(rules.RuleError("This is the owner's phone on the list already.", 'owner_phone_counts'))
    reason = computer_changes.typed_reason(reason)
    half = _half(product, before, key)
    if half:
        if half.approved_key == own:
            _refuse(rules.RuleError('You approved this. The other administrator has to approve it too.', 'recovery_second'))
        data = _data(half)

        def also(change):
            frappe.db.set_value(LISTS, half.name, dict(change_id=change))
    else:
        try:
            data = rules.phones_list(phones['product'], _serial(_newest(product, rules.PHONES)), key, *pair, phones)
        except rules.RuleError as error:
            _refuse(error)

        def also(change):
            _wait(product, rules.RECOVERY, data, before, reason, change, _named(before, data, {key: owner}))
    return computer_changes.keep(user, record, rules.PAGE, rules.RECOVERY, _short(rules.shown_phones(phones)), rules.shown_recovery(data),
                                 REASON, also)


def _half(product, before, key=None):
    """The owner's new phone that one of the two has approved, for the list that counts now, and still fresh; or None."""
    rows = frappe.get_all(LISTS, filters=_here(product, kind=KINDS[rules.RECOVERY], state=HALF, based_on=before.name),
                          fields=ROW, order_by='serial desc')
    fresh = frappe.utils.now_datetime() - datetime.timedelta(days=HALF_DAYS)
    return next((row for row in rows if frappe.utils.get_datetime(row.approved_on) > fresh and key in (None, _data(row)['owner'])), None)


def stop_owner_phone(product, reason):
    """Before the owner's new phone counts, each of the three on the list stops it alone (owner, 27 December 2026): the old phone,
    whoever is the owner now, the administrator, or the second one. The PCs ask for one of these phones."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    product = _product(product)
    _row, phones = _phones(product)
    new = _new_owner(product)
    if not new:
        _refuse(rules.RuleError('There is no new phone to stop.', 'recovery_over'))
    if _own_key(user) not in rules.phones_of(phones).values():
        _not_this_phone()
    reason = computer_changes.typed_reason(reason)
    # Each request has a record of its own, so nobody can push another one's stop aside by asking again and again.
    return computer_changes.keep(user, record, rules.PAGE, rules.STOP, _short(rules.shown_phones(phones)), rules.shown_stop(_data(new)), REASON,
                                 lambda change: _wait(product, rules.STOP, _data(new), new, reason, change))


def _not_this_phone():
    _refuse(rules.RuleError('Your phone does not count for this.', 'phone_not_trusted'))


def _short(shown):
    """What holds now, for the phone: the same text without its last line, the list's SHA-256, which says nothing there."""
    return shown.rsplit('\n', 1)[0]


def _people(row):
    """{phone code: person} of a list of phones: whose phone each was when it came on. Only for the names people read, also after the
    person has left; it gives no right. It lies in the list's own record, never in what the PCs or the public get."""
    try:
        kept = json.loads((row and row.people) or '{}')
    except ValueError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def _named(before, data, found):
    """The names for a new list: those of the list before and {phone key: person} that are new, for the phones in it."""
    kept = dict(_people(before), **{rules.phone_code(key): user for key, user in found.items()})
    codes = [rules.phone_code(key) for key in rules.phones_of(data).values()]
    return json.dumps({code: kept[code] for code in codes if code in kept}, sort_keys=True)


def _require_trusted(user, phones):
    if _own_key(user) not in rules.signers(phones):
        _refuse(rules.RuleError('Your phone does not count for updates yet. An administrator whose phone counts adds it.',
                                'phone_not_trusted'))


def _wait(product, key, data, before, reason, change, people=None):
    _write(LISTS, **_here(product), kind=KINDS[key], reason=reason, state=WAITING, serial=data['serial'], based_on=before.name if before else None,
           list_text=rules.written(data).decode(), change_id=change, people=people)


def overview(product):
    """For the administrator's computer, one product: the builds, what is out, the phones that count and those that could; the
    PCs and the shown name for the Windows client only."""
    user, _record = _computer()
    product = _product(product)
    phones, now = _counting(product), _out(product)
    data, listed, people, known = _data(now), _data(phones) or {}, _people(phones), _known(product)
    on_list = rules.phones_of(listed)
    try:
        present = _phones_of_administrators()
    except frappe.ValidationError:      # the sign-in service does not answer: whose phone it is is not known now
        frappe.local.response.pop('code', None)
        present = None

    def whose(key):
        return (present or {}).get(key) or people.get(rules.phone_code(key))
    builds = [(json.loads(row.release_text), row) for row in frappe.get_all(
        RELEASES, filters=_here(product), order_by='creation desc', limit=50, fields=['engine', 'creation', 'release_text'])]
    return {
        'product': product.key,
        'you': {'owner': bool(access.is_owner()),
                'phone': next((rules.phone_code(key) for key, who in (present or {}).items() if who == user), None)},
        # no phone that signs belongs to anybody who can act, and the other two cannot help: only the owner can begin again
        'lost': _owner_phone(listed, present) == 'visit' and not any(key in present for key in rules.signers(listed)),
        # the owner's phone on the list: `counts`; `pair`: lost, and the other two can put in the new one; `visit`: lost, and they
        # cannot; None: no list, or not known now
        'owner_phone': _owner_phone(listed, present),
        # who the owner is, and the code of the phone they have now; None: none that could count, or not known
        'owner': _owner_now(present),
        'new_owner_phone': _new_owner_state(product, phones),
        'admin_needed': bool(listed) and not listed.get(rules.ADMIN) and not _test_site(),
        'test_site': _test_site(),
        'name': presence.setting('windows_client_name') if product is products.WINDOWS else None,
        # known: whether it trusts phones known here; `start_release` refuses the others
        # version and code come out of the text that `start_release` makes the list of, so what is shown is what is signed
        'releases': [{'version': build['version'], 'code': rules.code(build['package']['sha256']), 'engine': row.engine,
                      'creation': row.creation, 'known': build['phones'] in known} for build, row in builds],
        'out': now and dict(version=data['version'], code=rules.code(data['package']['sha256']), issued=data['issued'],
                            expires=data['expires'], paused=bool(data.get('paused')), paused_below=data.get('paused_below'),
                            too_old_after=data.get('too_old_after'), approved_on=str(now.approved_on),
                            # approved on a phone that was removed since: the PCs refuse it until it is approved again
                            phone_removed=now.approved_key not in rules.signers(listed), **_ending(data['expires'])),
        # administrator: whether it belongs to an administrator who can act; None: not known now
        # name: None when nobody knows whose it is
        'phones': [{'code': rules.phone_code(key), 'role': role, 'user': whose(key), 'name': whose(key) and ownership.full_name(whose(key)),
                    'administrator': None if present is None else key in present} for role, key in on_list.items()],
        # the administrators whose key phone does not count yet, without the person who asks
        'others': [{'user': who, 'name': ownership.full_name(who), 'code': rules.phone_code(key)}
                   for key, who in (present or {}).items() if key not in on_list.values() and who != user],
        'config': _data(phones),
        'pcs': [dict(row) for row in frappe.get_all('Windows Client', fields=[
            'node_name', 'person', 'update_version', 'update_checked_on', 'update_told_on'], order_by='node_name', limit=500)] if product is products.WINDOWS else []}


def _owner_phone(listed, present):
    if not listed or present is None:
        return None
    if listed['owner'] in present:
        return 'counts'
    return 'pair' if _can_help(listed, present) else 'visit'


def _owner_now(present):
    who = next(iter(ownership.users()), None)
    return {'name': ownership.full_name(who) if who else None,
            'code': next((rules.phone_code(key) for key, user in (present or {}).items() if user == who), None)}


def _new_owner_state(product, phones):
    """How far the owner's new phone is, or None: `one` of the two approved it, and whose approval is missing; or `waits`, until when."""
    if not phones:
        return None
    new = _new_owner(product)
    if new:
        return {'state': 'waits', 'code': rules.phone_code(_data(new)['owner']), 'counts_from': _counts_from(new).strftime('%Y-%m-%dT%H:%M:%SZ')}
    half = _half(product, phones)
    if not half:
        return None
    missing = rules.phone_code(next(key for key in _pair(_data(phones)) if key != half.approved_key))
    who = _people(phones).get(missing)
    return {'state': 'one', 'code': rules.phone_code(_data(half)['owner']), 'by': rules.phone_code(half.approved_key), 'missing': missing,
            'missing_name': ownership.full_name(who) if who else None}


def _ending(expires):
    """Whether the approval is over, and whether it ends within the days of the administrators' setting; by the server's clock."""
    left = datetime.datetime.strptime(expires, '%Y-%m-%dT%H:%M:%S%z') - _utc()
    over = left <= datetime.timedelta(0)
    return {'over': over, 'ending': not over and left <= datetime.timedelta(days=int(presence.setting('update_approval_remind_days')))}


# ---------- the phone, through custom_hr.computer_changes ----------

def _waiting(change):
    return frappe.db.get_value(LISTS, _here(change_id=change), ROW, as_dict=True) if change else None


def about(row):
    """(label, default, range) for the phone's screen. The text itself is the change's value."""
    waiting = _waiting(row.public_id)
    if not waiting:
        admin_phone.refuse_changed()
    return _(_product(waiting.product).label), '', None


def approve(row, user, note):
    """The phone sent its approval of this waiting change; the caller has checked the person, the phone, the signature and
    that it is this change. Looks at it as a PC will, then the list is out."""
    _may(user)
    key, waiting = row.setting_key, _waiting(row.public_id)
    if not waiting or waiting.kind != KINDS.get(key):
        admin_phone.refuse_changed()
    product = _product(waiting.product)
    phones_row, phones = _phones(product, lock=True)
    data, new = _data(waiting), _new_owner(product)
    if data['product'] != phones['product']:
        admin_phone.refuse_changed()
    keys = _may_sign(key, product, phones_row, phones, waiting, data, new)
    signed, _dot, signature = str(frappe.get_request_header(presence_rules.DECISION_HEADER) or '').strip().rpartition('.')
    body = frappe.local.request.get_data()
    shown = rules.SHOWN[key](data)
    try:
        by = rules.check(signed, signature, body, keys, key, shown)
    except rules.RuleError as error:
        _refuse(error)
    said, now = json.dumps(rules.approval(signed, signature, body)), frappe.utils.now_datetime()
    if key != rules.STOP and not _begins(waiting) and rules.serial_ahead(waiting.serial, signed):
        _again()        # every PC would refuse this list; a step of the phones, and with it every later file, for good
    if key == rules.PHONES or waiting.state == HALF:
        _not_too_early(product, waiting, said, signed)
    if key == rules.STOP:
        values = dict(stop_approval=said, notice=_stopped(product, phones_row, phones, new))
    else:
        values = dict(state=APPROVED, approved_key=by, approved_by=user, approved_on=now)
        values['second_approval' if key == rules.RECOVERY and by == phones[rules.HELPER] else 'approval'] = said
        if key == rules.RECOVERY and waiting.state == WAITING:
            values['state'] = HALF
            values['notice'] = _first_notice(product, phones_row, phones, by)
        if key == rules.PHONES and not _begins(waiting):
            values['notice'] = _notice(product, user, phones_row, phones, waiting, data, now)
        if key == rules.RECOVERY and values['state'] == APPROVED:
            values['notice'] = _recovery_notice(product, phones_row, phones, dict(waiting, **values), now)
    if key == rules.STOP:
        frappe.db.set_value(LISTS, new.name, values)
        frappe.db.delete(LISTS, {'name': waiting.name})     # only the request; the Activity Log says who stopped it
    else:
        frappe.db.set_value(LISTS, waiting.name, dict(values, change_id=None))
    what = {rules.RECOVERY: "the owner's new phone, ", rules.STOP: "the owner's new phone stopped, "}.get(key, '')
    admin_phone.record(user, f'approved for {product.called}: {what}' + _short(shown).replace('\n', ', '), waiting.reason, note)
    return {'code': 'done', 'page': row.setting_page, 'key': key, 'value': row.new_value}


def _not_too_early(product, waiting, said, signed):
    """The PCs refuse a step whose signature names a time before the owner's phone counted, and with it every later file, for good. The
    server's clock says that it counts; a phone whose clock is slow, or a late resend, may still say otherwise."""
    if _begins(waiting):
        return
    steps = [dict(waiting, approval=said) if waiting.state == WAITING else dict(
        waiting, approval=waiting.approval or said, second_approval=waiting.second_approval or said)]
    if rules.chain_moment(*_steps([*_chain(product, True), *steps], None))[1]:
        _again()


def _again():
    presence.refuse(presence._expired_sentence(1), 'signature_expired', frappe.ValidationError)


def _steps(rows, now):
    """(the steps after the first list, now, the first list), for `rules.chain_moment`."""
    first, *later = rows
    return [(json.loads(row['list_text']), *(json.loads(row[each]) if row[each] else None for each in (
        'approval', 'second_approval', 'stop_approval'))) for row in later], now, json.loads(first['list_text'])


def _may_sign(key, product, phones_row, phones, waiting, data, new):
    """The phones one of which has to sign this, by the list that counts now; refused when it does not fit any more."""
    if key == rules.STOP:
        if not new or waiting.state != WAITING or new.name != waiting.based_on:
            _refuse(rules.RuleError('There is no new phone to stop.', 'recovery_over'))
        return list(rules.phones_of(phones).values())
    if waiting.state != WAITING and not (key == rules.RECOVERY and waiting.state == HALF):
        admin_phone.refuse_changed()
    before = _newest(product, rules.RELEASE, lock=True) if key == rules.RELEASE else phones_row
    if (waiting.based_on or None) != (before.name if before else None):
        admin_phone.refuse_changed()
    if key == rules.RELEASE:
        if int(waiting.serial) <= _begun(product):
            admin_phone.refuse_changed()
        _two_needed(phones, data.get('paused'))
        return rules.signers(phones)
    _none_waits(new)
    if key == rules.RECOVERY:
        if data['owner'] != _own_key(_owner()):     # the owner has yet another phone meanwhile
            admin_phone.refuse_changed()
        _two_people(dict(_users(_people(phones_row), phones), owner=_owner()))
        return [each for each in _pair(phones) or [] if waiting.state == WAITING or each != waiting.approved_key]
    if not access.is_owner() and (_begins(waiting) or data['owner'] == phones['owner'] or data['owner'] != _own_key(_owner())):
        presence.refuse(_('Only the owner can change this list.'), 'owner_only', frappe.PermissionError)
    if _begins(waiting):
        _new_beginning_needed(phones)
        return [data['owner']]      # the owner's own new phone: it proves that the key in the list is this phone's
    if _placed(phones, data):
        _two_people(_users(_people(waiting), data))
    return [phones['owner']]


# ---------- the owner is told ----------

def _notice(product, by, before_row, before, row, data, now):
    """The owner's notices of this change, by mail and for the Desk's fixed place (`news`): whose phone approves updates now, and whose
    no longer. Answers them for the row."""
    was, signs = rules.signers(before), rules.signers(data)
    names = dict(_people(before_row), **_people(row))

    def whose(key):
        return names.get(rules.phone_code(key))
    on, off = [key for key in signs if key not in was], [key for key in was if key not in signs]
    off = [key for key in off if not whose(key) or whose(key) not in map(whose, on)]      # the same person with a new phone still can
    texts = [text.format(person=ownership.full_name(whose(key)) if whose(key) else rules.phone_code(key), by=ownership.full_name(by),
                         day=_day(now), time=now.strftime('%H:%M')) for text, keys in ((CAN, on), (CANNOT, off)) for key in keys]
    return _tell(product, texts) if texts else None


def _tell(product, texts, others=()):
    """Mails these to the owner and to `others`, and answers them for the row: who else is told, and who has read it."""
    for text in texts:
        _mail(_(product.label), text, others)
    return json.dumps([{'text': text, 'others': list(others), 'seen': []} for text in texts])


def _first_notice(product, before_row, before, by):
    """One of the two has approved: the owner hears it before any hour counts."""
    names = _people(before_row)
    first, other = (names.get(rules.phone_code(key)) for key in (by, next(key for key in _pair(before) if key != by)))
    return _tell(product, [ONE_OF_TWO.format(by=ownership.full_name(first), other=ownership.full_name(other))])


def _recovery_notice(product, before_row, before, row, now):
    """Both have approved: the owner hears it from the two they can call, and until when one of them can stop it."""
    names = _people(before_row)

    def who(role):
        user = names.get(rules.phone_code(before[role]))
        return ownership.full_name(user) if user else rules.phone_code(before[role])
    from_ = now + (_counts_from(frappe._dict(row)) - _utc()) + datetime.timedelta(seconds=59)      # never a minute too early
    return _tell(product, [NEW_OWNER.format(admin=who(rules.ADMIN), helper=who(rules.HELPER), day=_day(from_), time=from_.strftime('%H:%M'))])


def _stopped(product, before_row, before, new):
    """The owner and the two read that it was stopped; what was said about the new phone before is over."""
    code, people = rules.phone_code(_data(new)['owner']), _people(before_row)
    user = _people(new).get(code)
    both = [people.get(rules.phone_code(before[role])) for role in (rules.ADMIN, rules.HELPER)]
    owners = ownership.users()
    return _tell(product, [STOPPED.format(person=ownership.full_name(user) if user else code)], [each for each in both if each and each not in owners])


def _day(moment):
    from erpnext_drive_integrations.desktop_updates import pcs
    return pcs._day(moment)


def _mail(subject, text, others=()):
    """To the owner, and to `others`. A mail that cannot be sent stops nothing: the notice stands in the Desk as well."""
    import html
    for user in [*ownership.users(), *others]:
        try:
            frappe.sendmail(recipients=[user], subject=subject, message=html.escape(text), delayed=True)
        except ownership._busy():
            raise
        except Exception:  # noqa: BLE001
            frappe.log_error(title='A notice about the phones for updates was not sent')


def _told():
    """[(row, its notices)] of the last NEWS_DAYS, oldest first."""
    since = frappe.utils.now_datetime() - datetime.timedelta(days=NEWS_DAYS)
    rows = frappe.get_all(LISTS, filters=_here(kind=KINDS[rules.PHONES], state=['in', [APPROVED, HALF]]), fields=['name', 'notice', 'approved_on'],
                          order_by='serial asc')
    return [(row, json.loads(row.notice)) for row in rows if row.notice and frappe.utils.get_datetime(row.approved_on) > since]


def _for_me(each):
    user = frappe.session.user
    return user not in each['seen'] and (bool(access.is_owner()) or user in each['others'])


def news():
    """What the Desk's fixed place tells the owner, and the two when the owner's new phone was stopped, until each has `seen` it:
    `{ok, news: [{id, event: 'updates_phone', text}]}`. Nothing for anybody else."""
    return {'ok': True, 'news': [{'id': f'{row.name}:{n}', 'event': 'updates_phone', 'text': each['text']}
                                 for row, notices in _told() for n, each in enumerate(notices) if _for_me(each)]}


def seen(notice_id):
    """This person has read one of `news`. Anything else changes nothing; the answer is the same."""
    for row, notices in _told():
        for n, each in enumerate(notices):
            if notice_id == f'{row.name}:{n}' and _for_me(each):
                each['seen'].append(frappe.session.user)
                frappe.db.set_value(LISTS, row.name, dict(notice=json.dumps(notices)))
    return {'ok': True}


# ---------- the PCs ----------

def _chain(product, first=False):
    """The approved lists of phones of a product, oldest first; `first`: with the one that lies in config.json."""
    rows = frappe.get_all(LISTS, filters=_here(product, kind=KINDS[rules.PHONES], state=APPROVED), fields=ROW, order_by='serial asc')
    # Only the last list that follows none begins the chain; those before it lead nowhere.
    begin = max((i for i, row in enumerate(rows) if _begins(row)), default=0)
    return rows[begin if first else begin + 1:]


def _begins(row):
    return row.kind == KINDS[rules.PHONES] and 'prev' not in _data(row)


def _begun(product):
    """The serial of the list of phones that begins the chain."""
    return int(next(iter(_chain(product, True)), {'serial': 0})['serial'])


def _out(product):
    """The approved update that is out, or None; one from before a new beginning was approved by phones that are lost."""
    row = _newest(product, rules.RELEASE)
    return row if row and int(row.serial) > _begun(product) else None


def published(product):
    """The file this product's computers read, or None while nothing is approved, for a product that is off or unknown, or when the PCs
    would refuse its chain (`chain_early`)."""
    product = products.ALL.get(product) if isinstance(product, str) else None
    row = _out(product) if product and product.on else None
    if not row or chain_early(product):
        return None
    return rules.publish(row.list_text.encode(), json.loads(row.approval),
                         [(each.list_text.encode(), *(json.loads(said) if said else None for said in (
                             each.approval, each.second_approval, each.stop_approval))) for each in _chain(product)])


def chain_early(product):
    """Whether a step of the chain was signed before the owner's phone counted. `approve` lets none in; this is the second look, because
    a PC that read such a file takes no later one either."""
    rows = _chain(product, True)
    return bool(rows) and rules.chain_moment(*_steps(rows, _utc()))[1]


def for_administrator(product):
    """`published`, for an administrator's computer only: the file names the approver."""
    _computer()
    return published(product)


def write_published():
    """For the server itself, `bench --site <site> execute erpnext_drive_integrations.desktop_updates.service.write_published`, by
    a timer: puts each product's approved list into `<desktop_updates_folder>/<product>/`, in one step, and only when it
    changed. The folder is the update server's, or is copied there. Off while the site config does not name it. A list is
    never taken away. When the PCs would refuse the chain, the file that is out stays and the administrators get an alert. Answers
    what was done, never what is in a list."""
    from erpnext_drive_integrations.desktop_updates import pcs
    folder = frappe.conf.get(FOLDER)
    if not folder:
        return {'state': 'off'}
    if not os.path.isabs(folder):
        raise ValueError(f'{FOLDER} in the site config needs a whole path')
    if not os.path.isdir(folder):
        raise FileNotFoundError(f'the folder of {FOLDER} in the site config is not there')
    done, early = {'state': 'on'}, {}
    for product in products.ALL.values():
        if product.on:
            if chain_early(product):
                done[product.key], early[pcs.CHAIN_KEY + product.key] = 'kept, a step was signed too early', ''
                continue
            data = published(product.key)
            done[product.key] = _put(os.path.join(folder, product.key), product.file, data) if data else 'nothing approved'
    pcs._tell(pcs.CHAIN_KEY, pcs.TITLE, early)
    return done


def _put(folder, name, data):
    path = os.path.join(folder, name)
    if os.path.exists(path):
        with open(path, 'rb') as file:
            if file.read() == data:
                return 'the same'
    os.makedirs(folder, mode=0o755, exist_ok=True)
    handle, work = tempfile.mkstemp(prefix='.' + name, dir=folder)
    try:
        with os.fdopen(handle, 'wb') as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(work, 0o644)       # the update server reads it as another user
        os.replace(work, path)
    except BaseException:
        os.unlink(work)
        raise
    return 'written'


def approvals_ending():
    """[(product, version, the end as in the list, whether it is over)] of what is out and has to be approved again soon, or had to be."""
    found = []
    for product in products.ALL.values():
        data = _data(_out(product)) if product.on else None
        if data:
            state = _ending(data['expires'])
            if state['ending'] or state['over']:
                found.append((product, data['version'], data['expires'], state['over']))
    return found


def phones_without_administrator():
    """[(product, phone code, role, person or None, why, others, can_help)] of the phones that count and belong to nobody who can act now.
    why: `left` (no administrator any more), `paused`, `replaced` (an administrator with another phone, or none, now), `unknown` (whose it
    was). others: {role: (phone code, person or None)} of the whole list. can_help: the other two can put in the owner's new phone."""
    lists = [(product.key, _counting(product)) for product in products.ALL.values() if product.on]
    if not any(row for _key, row in lists):
        return []
    present, able = _phones_of_administrators(), _administrators()

    def why(user):
        if not user:
            return 'unknown'
        return 'replaced' if user in able else 'paused' if administrators.paused(user) else 'left'
    found = []
    for key, row in lists:
        if not row:
            continue
        phones, people = _data(row), _people(row)
        codes = {role: rules.phone_code(phone) for role, phone in rules.phones_of(phones).items()}
        others = {role: (code, people.get(code)) for role, code in codes.items()}
        gone = [role for role, phone in rules.phones_of(phones).items() if phone not in present]
        found += [(key, codes[role], role, others[role][1], why(others[role][1]), others, _can_help(phones, present)) for role in gone]
    return found


def purge():
    """Daily: a list nobody approved goes after a day, its change on the computer ended long before; one that waits for the second of
    the two after HALF_DAYS."""
    now = frappe.utils.now_datetime()
    frappe.db.delete(LISTS, {'state': WAITING, 'creation': ['<', now - datetime.timedelta(days=1)]})
    frappe.db.delete(LISTS, {'state': HALF, 'approved_on': ['<', now - datetime.timedelta(days=HALF_DAYS)]})
