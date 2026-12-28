"""Writes the example files of the update list v2 (P198; integrations/desktop-client/CONTRACT.md, section 11), for every program that
reads such lists: the Windows client's updater (Go, `vectors_test.go`) and the thin client. Its keys are made of
fixed words and good for nothing else, so the same rules always write the same file; `test_desktop_updates.py` compares it.

    python tests/desktop_update_vectors.py   ->  integrations/desktop-client/update/internal/wcu/testdata/list-roles.json

`list-v2.json` beside it holds the examples of the older form without roles. The thin client's reader (switched off) still
reads that one, so it stays as it is until that reader learns the roles.

Each case breaks one rule only, so the order of a reader's checks does not matter. Written with AI assistance (Claude)."""
import base64
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_desktop_updates import BUILD, NOW, ROOT, SERIAL, Phone  # noqa: E402

from erpnext_drive_integrations.desktop_updates import rules  # noqa: E402

OUT = ROOT / 'integrations/desktop-client/update/internal/wcu/testdata/list-roles.json'
HOUR, DAY = datetime.timedelta(hours=1), datetime.timedelta(days=1)
A, B, C, STRANGE, FRESH = (Phone(word) for word in ('owner', 'admin', 'helper', 'strange', 'fresh'))     # A the owner, B the administrator, C the second one
FIRST = rules.phones_list('stand-in', SERIAL - 400000, A.spki)
BOTH = rules.phones_list('stand-in', SERIAL - 300000, A.spki, B.spki, before=FIRST)
ONLY_B = rules.phones_list('stand-in', SERIAL - 1800, B.spki, C.spki, before=BOTH)      # the ownership passed on
ALL = rules.phones_list('stand-in', SERIAL - 200000, A.spki, B.spki, C.spki, BOTH)
NEW = rules.phones_list('stand-in', SERIAL - 100000, FRESH.spki, B.spki, C.spki, ALL)
CASES = []


def text_of(data, key=None):
    return rules.SHOWN[key or (rules.PHONES if rules.OWNER in data else rules.RELEASE)](data)


def approve(phone, data, key=None, **more):
    key = key or (rules.PHONES if rules.OWNER in data else rules.RELEASE)
    more.setdefault('at', NOW if key == rules.RELEASE else NOW - HOUR)
    return rules.approval(*phone.send(key, more.pop('value', text_of(data, key)), **more))


def offer(**more):
    data = rules.release_list(BUILD, SERIAL, NOW)
    package = more.pop('package', {})
    data.update(more)
    data['package'] = dict(data['package'], **package)
    order = ['v', 'product', 'channel', 'serial', 'version', 'issued', 'expires', 'too_old_after', 'paused', 'paused_below', 'package']
    return {name: data[name] for name in order if name in data}


def link(data, phone, raw=None, **more):
    return raw or rules.written(data), approve(phone, data, **more)


def new_owner(data=NEW, one=B, two=C, stop=None, at=NOW - DAY - 2 * HOUR / 60):
    """The owner's new phone, signed by the administrator and the second one a little over a day ago, so it counts from now."""
    return rules.written(data), approve(one, data, rules.RECOVERY, at=at - HOUR), approve(two, data, rules.RECOVERY, at=at), stop


def stop(phone=A, data=NEW, at=NOW - 2 * HOUR):
    return approve(phone, data, rules.STOP, at=at)


def step_of(link_):
    return json.loads(rules.publish(b'', None, [link_]).split(b'\n')[1])['chain'][0]


def case(name, want, file, now=NOW, known=FIRST, last_serial=0, phones=None, counts=None, recovery=None, waited=0, **reader):
    """`phones`: the list of phones the reader keeps afterwards, also when the update list is refused; `counts`: the one that
    counts then, when it is the one with the owner's new phone; `recovery`: such a step the reader knows already, for `waited` seconds by its own count: it waits 24 hours from its own first reading."""
    entry = {'name': name, 'want': want, 'now': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'last_serial': last_serial,
             'product': 'stand-in', 'channel': 'stable', 'known_phones': known,
             'phones_after': rules.digest(rules.written(phones or known)), 'counts_after': rules.digest(rules.written(counts or phones or known))}
    if recovery:
        entry['known_recovery'], entry['known_waited_s'] = step_of(recovery), waited
    entry.update(reader)
    if isinstance(file, int):
        entry['zero_bytes'] = file      # a file of so many zero bytes, not written out here
    else:
        entry['file'] = base64.b64encode(file).decode()
    CASES.append(entry)


def file(data=None, approval=None, chain=(), phone=A, raw=None, **more):
    data = data or offer()
    return rules.publish(raw or rules.written(data), approval or approve(phone, data, **more), chain)


def signed_bytes(phone, body, document):
    """Any bytes, with a good signature."""
    made = phone.sign(b'unformat-decision-v1\n' + document)
    return rules.approval(base64.urlsafe_b64encode(document).decode(), base64.urlsafe_b64encode(made).decode(), body)


def unpack(approval):
    pad = approval['signed'] + '=' * (-len(approval['signed']) % 4)
    return base64.b64decode(approval['body']), base64.urlsafe_b64decode(pad)


def made():
    """The file's text."""
    CASES.clear()
    good = file()
    case('good: DER signature', 'ok', good)
    case('good: signature as r and s, 64 bytes', 'ok', file(pair=True))
    case('good: every field, paused', 'ok', file(offer(too_old_after='2027-01-31', paused=True, paused_below='1.1.0')))
    case('good: two steps of the chain', 'ok', file(phone=B, chain=[link(BOTH, A), link(ONLY_B, A)]), phones=ONLY_B)
    case('good: the reader knows a later list than the chain begins with', 'ok', file(phone=B, chain=[link(BOTH, A), link(ONLY_B, A)]),
         known=BOTH, phones=ONLY_B)
    case('good: the same serial again', 'ok', good, last_serial=SERIAL)
    case('good: the last second of the 60 days', 'ok', good, now=NOW + 60 * DAY)
    case('good: the mark of the phone instead of a name', 'ok', file(document={'user': rules.key_mark({'spki': A.spki})}))
    case('good: an unknown field in the signed request', 'ok', file(later='x'))

    case('too large', 'list_too_large', 2 * 1024 * 1024 + 1)
    head, line, data = good.split(b'\n')
    for name, bad in {
            'an empty file': b'', 'another first line': b'\n'.join([b'wc-update-v3', line, data]),
            'no approval': b'\n'.join([head, data]), 'a line break at the end': good + b'\n', 'cut off': good[:-1],
            'CR LF': good.replace(b'\n', b'\r\n'), 'a space in the second line': b'\n'.join([head, line.replace(b':', b': ', 1), data]),
            'chain is null': b'\n'.join([head, line.replace(b'"chain":[]', b'"chain":null'), data]),
            'a name twice in the list': b'\n'.join([head, line, b'{"v":2,' + data[1:]]),
            'an unknown field in the list': b'\n'.join([head, line, data[:-1] + b',"more":1}']),
            'paused written as false': b'\n'.join([head, line, data.replace(b'"package"', b'"paused":false,"package"')])}.items():
        case(name, 'list_damaged', bad)
    case('another v', 'list_damaged', file(offer(v=3)))

    for name, reader in {'another product': 'thinclient', 'the product in other letters': 'Stand-In'}.items():
        other = dict(FIRST, product=reader)
        case(name, 'list_product', good, known=other, product=reader)
    case('another channel', 'list_channel', good, known=dict(FIRST, channel='trial'), channel='trial')

    for name, change in {
            'serial zero': dict(serial=0), 'a version with a zero in front': dict(version='1.02'), 'one number is no version': dict(version='1'),
            'a date with an offset': dict(issued='2027-01-10T17:30:00+05:30'), 'a date with a fraction': dict(issued='2027-01-10T12:00:00.5Z'),
            'expires before issued': dict(expires='2027-01-09T12:00:00Z'), 'a last day that is none': dict(too_old_after='2027-02-30'),
            'paused_below is no version': dict(paused_below='all'), 'a path as package name': dict(package={'name': '../wc.zip'}),
            'size zero': dict(package={'size': 0}), 'a short sha256': dict(package={'sha256': 'ab' * 31 + 'a'}),
            'sha256 in capitals': dict(package={'sha256': 'AB' * 32}), 'a serial 2 days after the approval': dict(serial=SERIAL + 2 * 86400)}.items():
        changed = offer(**change)
        try:
            shown = text_of(changed)
        except ValueError:
            shown = 'x'
        case(name, 'list_invalid', file(changed, value=shown))

    case('past 60 days', 'list_expired', good, now=NOW + 60 * DAY + datetime.timedelta(seconds=1))
    case('the list says 90 days, the approval counts 60', 'list_expired', file(offer(expires='2027-04-10T12:00:00Z')), now=NOW + 61 * DAY)
    case('its own date is over', 'list_expired', file(offer(expires='2027-01-11T12:00:00Z')), now=NOW + 2 * DAY)
    case('approved 25 hours from now', 'list_not_yet', good, now=NOW - 25 * HOUR)
    case('issued 25 hours from now, approved today', 'list_not_yet', file(offer(issued='2027-01-11T13:00:00Z')))
    case('older than one already read', 'list_serial', good, last_serial=SERIAL + 1)

    case('a phone nobody trusts', 'approval_unknown', file(phone=STRANGE))
    case('a phone that was removed', 'approval_unknown', file(chain=[link(BOTH, A), link(ONLY_B, A)]), phones=ONLY_B)
    case('a phone that no link brings in', 'approval_unknown', file(phone=B))
    broken = approve(A, offer())
    flipped = base64.b64decode(broken['signature'] + '=' * (-len(broken['signature']) % 4), b'-_')
    broken['signature'] = base64.urlsafe_b64encode(flipped[:-1] + bytes([flipped[-1] ^ 1])).decode().rstrip('=')
    case('a changed signature', 'approval_unknown', file(approval=broken))

    case('approved for another list', 'approval_other', file(approval=approve(A, offer(serial=SERIAL - 1))))
    thin = dict(offer(), product='thinclient')
    case('approved for the thin client, same version and package', 'approval_other', file(approval=approve(A, thin)))
    for name, more in {
            'another call': dict(document={'method': 'erpnext_drive_integrations.custom_hr.api.leave_decide'}),
            'another settings page': dict(page='app'), 'the key of the phones': dict(key_='phones'),
            'not started on a computer': dict(computer_request=None), 'another request ID': dict(request_id='r-2'), 'the request of the computer as a number': dict(computer_request=5),
            'body_sha256 of another body': dict(document={'body_sha256': '0' * 64}), 'no user': dict(document={'user': ''}), "another phone's mark": dict(document={'user': rules.key_mark({'spki': B.spki})}),
            'the text and a line more': dict(value=text_of(offer()) + '\nmore')}.items():
        if 'key_' in more:
            case(name, 'approval_other', file(approval=rules.approval(*A.send(rules.PHONES, text_of(offer())))))
        else:
            case(name, 'approval_other', file(**more))

    good_one = approve(A, offer())
    body, document = unpack(good_one)

    def resigned(new):
        return signed_bytes(A, new, document.replace(rules.digest(body).encode(), rules.digest(new).encode()))
    for name, approval in {
            'a name twice in the request': resigned(b'{"page":"app",' + body[1:]), 'bytes behind the request': resigned(body + b' '),
            'an object inside the request': resigned(body[:-1] + b',"x":{}}'), 'a list inside the request': resigned(body[:-1] + b',"x":[]}'),
            'a list inside the signed document': signed_bytes(A, body, document[:-1] + b',"x":[1]}'),
            'a word that is no JSON in the signed document': signed_bytes(A, body, document[:-1] + b',"x":NaN}'),
            'a line break in the signature': dict(good_one, signature=good_one['signature'][:8] + '\n' + good_one['signature'][8:]), 'broken UTF-8 in the request': resigned(body.replace('ö'.encode(), b'\xff')),
            'a name twice in the signed document': signed_bytes(A, body, b'{"method":"x",' + document[1:]),
            'a signing time without a zone': approve(A, offer(), document={'signed_at': '2027-01-10T12:00:00'}),
            'a signing time with a space for the T': approve(A, offer(), document={'signed_at': '2027-01-10 17:30:00+05:30'}),
            'a signing time whose zone has no colon': approve(A, offer(), document={'signed_at': '2027-01-10T17:30:00+0530'}),
            'a request over 32 KiB': approve(A, offer(), reason='x' * 33000),
            'body is no base64': dict(approve(A, offer()), body='*')}.items():
        case(name, 'approval_damaged', file(approval=approval))
    case('the phone says its clock is over a day wrong', 'approval_clock', file(document={'clock_offset_s': 86401}))
    for name, value in {'the clock difference as an empty text': '', 'the clock difference as false': False}.items():
        case(name, 'approval_clock', file(document={'clock_offset_s': value}))
    case('good: no clock difference known', 'ok', file(document={'clock_offset_s': None}))
    case('the clock difference as text', 'approval_clock', file(document={'clock_offset_s': '2'}))

    case('a step of the chain is missing', 'chain_broken', file(phone=B, chain=[link(ONLY_B, A)]))
    for name, change in {
            'phones for another product': dict(product='thinclient'), 'phones for another channel': dict(channel='trial'),
            'the older form': dict(v=1), 'the same phone twice': dict(admin=A.spki), 'no owner': dict(owner=''),
            'a key that is none': dict(admin='AAAA')}.items():
        changed = dict(BOTH, **change)
        case(name, 'chain_broken', file(chain=[link(changed, A, value='x' if name == 'a key that is none' else text_of(changed))]))
    signed = datetime.datetime.fromtimestamp(BOTH['serial'], datetime.timezone.utc) - DAY - 2 * HOUR / 3600      # the phone says 2 seconds more
    case('phones whose serial is 24 hours after the approval', 'ok', file(chain=[link(BOTH, A, at=signed)]), phones=BOTH)
    case('phones whose serial is a second later than that', 'list_invalid', file(chain=[link(BOTH, A, at=signed - HOUR / 3600)]))
    case('a space in a list of phones', 'chain_broken', file(chain=[link(BOTH, A, raw=rules.written(BOTH) + b' ')]))
    with_thief = rules.phones_list('stand-in', SERIAL - 3600, A.spki, STRANGE.spki, before=FIRST)
    by_b = rules.phones_list('stand-in', SERIAL - 1800, A.spki, B.spki, STRANGE.spki, BOTH)
    case('the administrator changes the list', 'approval_unknown', file(chain=[link(BOTH, A), link(by_b, B)]), phones=BOTH)
    start = [link(BOTH, A), link(ALL, A)]
    case('the second administrator approves an update', 'approval_unknown', file(phone=C, chain=start), phones=ALL)
    minute = datetime.timedelta(minutes=1)
    day_s, new = 86400, new_owner()
    known = dict(known=ALL, recovery=new)
    case("the owner's new phone after 24 hours", 'ok', file(phone=FRESH, chain=[*start, new]), phones=NEW, waited=day_s, **known)
    case("the owner's new phone, signed a day ago and read now", 'approval_unknown', file(phone=FRESH, chain=[*start, new]), phones=ALL)
    case("the owner's new phone, a second less than 24 hours here", 'approval_unknown', file(phone=FRESH, chain=[*start, new]), waited=day_s - 1, **known)
    fresh = new_owner(at=NOW - DAY + minute)
    case("the owner's new phone a minute before", 'approval_unknown', file(phone=FRESH, chain=[*start, fresh]), known=ALL, recovery=fresh, waited=day_s)
    gone_on = rules.phones_list('stand-in', SERIAL - 60, FRESH.spki, STRANGE.spki, C.spki, NEW)
    follows = link(gone_on, FRESH, at=NOW - minute)
    case("the new phone's own list, before it counts here", 'list_not_yet', file(phone=FRESH, chain=[*start, new, follows]), phones=ALL)
    case("the same, approved by the administrator of before", 'ok', file(phone=B, chain=[*start, new, follows]), phones=ALL)
    case("the new phone's own list, once it counts here", 'ok', file(phone=FRESH, chain=[*start, new, follows]), phones=gone_on, waited=day_s, **known)
    hasty = link(gone_on, FRESH, at=NOW - DAY)      # two minutes after the two signed, a day before it counts
    case("the new phone's own list, signed before it counted and read after", 'chain_broken', file(phone=FRESH, chain=[*start, new, hasty]), phones=NEW, waited=day_s, **known)
    second = rules.phones_list('stand-in', SERIAL - 60, STRANGE.spki, B.spki, C.spki, NEW)
    case('a second new phone, signed by the two before the first one counted', 'chain_broken', file(phone=B, chain=[*start, new, new_owner(second, at=NOW - 3 * minute)]),
         phones=NEW, waited=day_s, **known)
    case('a second new phone, signed by the two once the first one counted', 'ok', file(phone=B, chain=[*start, new, new_owner(second, at=NOW - minute)]),
         phones=NEW, waited=day_s, **known)
    # A reader that has the new phone's list without its time (from a setup file) learns the time from the file.
    early, tomorrow = new_owner(second, at=NOW - 3 * minute), NOW + DAY
    held = dict(known=NEW, recovery=early, waited=day_s, now=tomorrow)
    case('a second new phone that the reader holds, signed before the first one counted', 'chain_broken', file(phone=STRANGE, chain=[*start, new, early]), **held)
    case('the same, in a file without that step', 'ok', file(phone=FRESH, chain=[*start, new]), **held)
    held['recovery'] = new_owner(second, at=NOW - 3 * minute, stop=stop(FRESH, second))
    case('the same, and the reader holds its stop too', 'chain_broken', file(phone=FRESH, chain=[*start, new, held['recovery']]), **held)
    later = rules.phones_list('stand-in', SERIAL - 30, FRESH.spki, B.spki, C.spki, gone_on)
    case('the reader knows a later list of the new phone, and one more signed before it counted', 'chain_broken',
         file(phone=FRESH, chain=[*start, new, follows, link(later, FRESH, at=NOW - DAY)]), known=gone_on)
    case('the same, signed once it counted', 'ok', file(phone=FRESH, chain=[*start, new, follows, link(later, FRESH, at=NOW - minute)]), known=gone_on, phones=later)
    handed = rules.phones_list('stand-in', SERIAL - 60, STRANGE.spki, B.spki, C.spki, NEW)
    by_him = rules.phones_list('stand-in', SERIAL - 30, STRANGE.spki, FRESH.spki, C.spki, handed)
    case('the new phone passed the ownership on: whoever got it so always counted', 'ok',
         file(phone=STRANGE, chain=[*start, new, link(handed, FRESH, at=NOW - minute), link(by_him, STRANGE, at=NOW - DAY)]), known=handed, phones=by_him)
    case("the new phone's step is dated a month ahead: it teaches no time", 'ok',
         file(phone=FRESH, chain=[*start, new_owner(at=NOW + 30 * DAY), follows]), known=NEW, phones=gone_on)
    # The two sign a replacement over a list that the owner's phone had brought: it changes nothing, so it teaches no time either.
    case('the two sign over the list that is known already, brought by the phone before', 'ok',
         file(phone=STRANGE, chain=[*start, new, link(handed, FRESH, at=NOW - minute), new_owner(handed, at=NOW - minute), link(by_him, STRANGE, at=NOW - DAY)]),
         known=handed, phones=by_him)
    # Known limit: with that step first, or alone, the file says that the two brought the phone. No reader can tell; a newer setup file helps.
    two, his = new_owner(handed, at=NOW - minute), link(by_him, STRANGE, at=NOW - DAY)
    case('the same with the step of the two first: a file alone cannot tell', 'chain_broken',
         file(phone=STRANGE, chain=[*start, new, two, link(handed, FRESH, at=NOW - minute), his]), known=handed)
    case('the same with the step of the two alone: a file alone cannot tell', 'chain_broken',
         file(phone=STRANGE, chain=[*start, new, two, his]), known=handed)
    last = rules.phones_list('stand-in', SERIAL - 10, FRESH.spki, STRANGE.spki, C.spki, later)
    case('the two sign over a list of the same owner in the place of the owner', 'ok',
         file(phone=FRESH, chain=[*start, new, follows, new_owner(later, at=NOW - minute), link(last, FRESH, at=NOW - minute / 2)]), known=later, phones=last)
    alone = dict(rules.phones_list('stand-in', SERIAL - 1800, A.spki), prev=rules.digest(rules.written(BOTH)))     # the server makes none
    alone = {name: alone[name] for name in ('v', 'product', 'channel', 'serial', 'prev', 'owner')}
    case('a list without an administrator after one with', 'chain_broken', file(chain=[link(BOTH, A), link(alone, A)]), phones=BOTH)
    case('the administrator goes on in the 24 hours', 'ok', file(phone=B, chain=[*start, new_owner(at=NOW - HOUR)]), phones=ALL)
    case("the owner's new phone, stopped", 'approval_unknown', file(phone=FRESH, chain=[*start, new_owner(stop=stop())]), phones=ALL)
    case('a stop that was read before and is left out now', 'approval_unknown', file(phone=FRESH, chain=[*start, new_owner()]), known=ALL,
         recovery=new_owner(stop=stop()))
    case('a stop that comes late', 'ok', file(phone=A, chain=[*start, new_owner(stop=stop())]), known=ALL, recovery=new_owner())
    case('a stop after the 24 hours', 'chain_broken', file(phone=B, chain=[*start, (*new[:3], stop(at=NOW))]), counts=NEW, waited=day_s, **known)
    case('a stop by the administrator', 'ok', file(phone=A, chain=[*start, new_owner(stop=stop(B))]), phones=ALL)
    case('a stop by the second administrator', 'ok', file(phone=A, chain=[*start, new_owner(stop=stop(C))]), phones=ALL)
    case('a stop by the administrator that comes late', 'ok', file(phone=A, chain=[*start, new_owner(stop=stop(B))]), known=ALL, recovery=new_owner())
    case('a stop by the new phone', 'approval_unknown', file(phone=B, chain=[*start, new_owner(stop=stop(FRESH))]), phones=ALL)
    case('a stop by the administrator after the 24 hours', 'chain_broken', file(phone=B, chain=[*start, (*new[:3], stop(B, at=NOW))]), counts=NEW, waited=day_s, **known)
    case('a stop after the hours of the phones, but within those of this reader', 'ok', file(phone=A, chain=[*start, (*new[:3], stop(at=NOW))]), waited=3600, **known)
    stopped = (*new[:3], stop(at=NOW - DAY))
    thiefs = rules.phones_list('stand-in', SERIAL - 60, A.spki, STRANGE.spki, C.spki, ALL)
    case('a stop once the change is final, by a clock that was set back', 'ok', file(phone=FRESH, chain=[*start, stopped]), known=NEW)
    case('the same, approved by the phone that was lost', 'approval_unknown', file(phone=A, chain=[*start, stopped]), known=NEW)
    case('the same, and a list of the phone that was lost', 'chain_broken', file(phone=A, chain=[*start, stopped, link(thiefs, A, at=NOW - minute)]), known=NEW)
    case('the first file after the hours of this reader brings the stop', 'ok', file(phone=A, chain=[*start, stopped]), waited=day_s, **known)
    case("the owner's new phone by the administrator twice", 'approval_unknown', file(phone=B, chain=[*start, new_owner(two=B)]), phones=ALL)
    more_changed = rules.phones_list('stand-in', SERIAL - 100000, FRESH.spki, B.spki, STRANGE.spki, ALL)
    case("the owner's new phone and another helper", 'chain_broken', file(phone=B, chain=[*start, new_owner(more_changed)]), phones=ALL)
    case('a phone lets itself in', 'approval_unknown', file(phone=STRANGE, chain=[link(with_thief, STRANGE)]))
    case('approved for other phones', 'approval_other', file(chain=[(rules.written(with_thief), approve(A, BOTH))]))
    case('a good chain, and then an expired list', 'list_expired', file(phone=B, chain=[link(BOTH, A)]), now=NOW + 61 * DAY, phones=BOTH)

    return json.dumps({'about': 'CONTRACT.md, section 11. Made by tests/desktop_update_vectors.py.', 'cases': CASES}, indent=1) + '\n'


def main():
    OUT.write_text(made(), 'utf-8', newline='\n')
    print(len(CASES), 'cases:', ' '.join(sorted({c['want'] for c in CASES})))


if __name__ == '__main__':
    main()
