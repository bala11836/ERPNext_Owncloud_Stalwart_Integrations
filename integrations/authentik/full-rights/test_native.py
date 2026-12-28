"""The full rights on a REAL authentik of the release we run. Only on a throwaway one: it makes accounts and moves the rights.

    FULL_RIGHTS_THROWAWAY=yes ak shell -c "PART = 1; exec(open('/full-rights/test_native.py').read())"
    FULL_RIGHTS_THROWAWAY=yes ak shell -c "PART = 2; exec(open('/full-rights/test_native.py').read())"

Part 1 signs in through authentik's own flow executor, its own passkey check (a passkey made here in software) and its own session
store, and asks for each way in which a fixed end could move: working on, a changed session, a second sign-in, a recovery link, the
clock. It also does what somebody with the rights could do to keep them: rewrite the record, give roles, hide in the list. Part 2 runs in a new process and shows that the end holds after a restart. `.github/workflows/full-rights-real.yml` runs both
with the pinned image. The clock is authentik's own (`django.utils.timezone.now`), moved by the test.
"""
import base64
import contextlib
import hashlib
import json
import os
import struct
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from unittest import mock
from uuid import uuid4

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.conf import settings
from django.test import Client
from django.utils import timezone
from guardian.models import RoleModelPermission, RoleObjectPermission

from authentik.blueprints.models import BlueprintInstance
from authentik.brands.models import Brand
from authentik.core.models import Application, Group, Session, Token, TokenIntents, User
from authentik.events import tasks
from authentik.events.models import Event, NotificationTransport
from authentik.flows.models import Flow, FlowStageBinding, FlowToken
from authentik.policies.expression.models import ExpressionPolicy
from authentik.providers.oauth2.models import ScopeMapping
from authentik.rbac.models import InitialPermissions, Role
from authentik.root.middleware import SessionMiddleware
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice, WebAuthnDeviceType
from authentik.stages.invitation.models import Invitation

if os.environ.get('FULL_RIGHTS_THROWAWAY') != 'yes':
    raise SystemExit('only on a throwaway authentik: FULL_RIGHTS_THROWAWAY=yes')

HERE = Path(globals().get('FULL_RIGHTS_DIR', '/full-rights'))
SAVED = HERE.parent / 'tmp' / 'full-rights-part-2.json'
BASE = 'https://sso.example.com'
os.environ['AUTHENTIK_WEB__BASE_URL'] = BASE
EXECUTOR = '/api/v3/flows/executor/{}/?query='
module = {'__name__': 'full_rights'}
exec(compile((HERE / 'full_rights.py').read_text(), 'full_rights.py', 'exec'), module)
REAL_NOW = timezone.now
passed = []


def check(condition, name):
    assert condition, name
    passed.append(name)
    print('ok', name, flush=True)


@contextlib.contextmanager
def later(**delta):
    with mock.patch.object(timezone, 'now', side_effect=lambda: REAL_NOW() + timedelta(**delta)):
        yield


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


class Passkey:
    """A passkey in software: authentik checks its real signature."""

    def __init__(self, user, aaguid):
        self.key, self.id, self.count = ec.generate_private_key(ec.SECP256R1()), os.urandom(16), 0
        point = self.key.public_key().public_numbers()
        cose = bytes.fromhex('a5010203262001215820') + point.x.to_bytes(32, 'big') + bytes.fromhex('225820') + point.y.to_bytes(32, 'big')
        self.row = WebAuthnDevice.objects.create(user=user, name='test', confirmed=True, credential_id=b64(self.id), public_key=b64(cose),
                                                 rp_id='testserver', aaguid=aaguid, device_type=WebAuthnDeviceType.objects.get(aaguid=aaguid))

    def answer(self, challenge):
        self.count += 1
        client = json.dumps({'type': 'webauthn.get', 'challenge': challenge, 'origin': 'http://testserver', 'crossOrigin': False}).encode()
        data = hashlib.sha256(b'testserver').digest() + b'\x05' + struct.pack('>I', self.count)
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {'id': b64(self.id), 'rawId': b64(self.id), 'type': 'public-key', 'clientExtensionResults': {},
                'response': {'authenticatorData': b64(data), 'clientDataJSON': b64(client), 'signature': b64(signature), 'userHandle': None}}


def browser(user):
    """A browser in which this person is signed in as themselves: the cookie in the form authentik's own middleware writes."""
    client = Client()
    client.force_login(user)
    name = settings.SESSION_COOKIE_NAME
    client.cookies[name] = SessionMiddleware.encode_session(client.cookies[name].value, user)
    return client


def step(client, flow=module['FLOW'], data=None):
    url = EXECUTOR.format(flow)
    answer = client.get(url, follow=True) if data is None else client.post(url, json.dumps(data), content_type='application/json', follow=True)
    return answer.json()


def sign_in(client, passkey):
    """The whole flow in this browser; the last answer."""
    first = step(client)
    if first.get('component') != 'ak-stage-authenticator-validate':
        return first
    challenge = first['device_challenges'][0]['challenge']['challenge']
    return step(client, data={'component': first['component'], 'webauthn': passkey.answer(challenge)})


def me(client):
    """Who this browser is. Asked with a copy of its cookies: an answer after the end would delete the cookie of the original."""
    copy = Client()
    for name, morsel in client.cookies.items():
        copy.cookies[name] = morsel.value
    answer = copy.get('/api/v3/core/users/me/')
    return answer.json()['user'] if answer.status_code == 200 else None


def row_of(client):
    """The stored session of this browser."""
    key = SessionMiddleware.decode_session_key(client.cookies[settings.SESSION_COOKIE_NAME].value)
    return Session.objects.including_expired().get(session_key=key)


def full_rights():
    return User.objects.get(username=module['ACCOUNT'])


def standing():
    return full_rights().attributes.get('unformat_full_rights') or {}


def fresh(user):
    return User.objects.get(pk=user.pk)


def at_event(action='login', user=None):
    """What authentik's worker does for an event, here at once."""
    from authentik.events import tasks
    event = Event.new(action)
    event.set_user(user or full_rights())
    event.save()
    with mock.patch.object(tasks, 'CurrentTask'):
        tasks.event_trigger_handler.fn(event.event_uuid, module['END_RULE'])


def after_restart():
    client = Client()
    for name, value in json.loads(SAVED.read_text()).items():
        client.cookies[name] = value
    check(me(client)['username'] == module['ACCOUNT'], 'after a restart the window is still open')
    end = row_of(client).expires
    with later(minutes=5):
        check(me(client)['username'] == module['ACCOUNT'] and row_of(client).expires == end, 'later too, and its end did not move')
    with later(minutes=10, seconds=5):
        check(me(client) is None, 'the end holds after a restart, without the business system and without a job')
    with later(minutes=11):
        at_event('system_task_execution')
        check(standing()['state'] == 'closed' and not full_rights().is_active, 'the first event after the end cleans up')


def everything():
    # ---------- people, as they are today ----------
    providers, other_provider = [str(uuid4()), str(uuid4())], str(uuid4())
    for aaguid in (*providers, other_provider):
        WebAuthnDeviceType.objects.create(aaguid=aaguid, description='test')
    admins, _ = Group.objects.update_or_create(name='authentik Admins', defaults={'is_superuser': True})
    staff, callers = Group.objects.create(name='Test staff'), Group.objects.create(name='Test callers')
    alarm = Group.objects.create(name='Test alarm')
    NotificationTransport.objects.get_or_create(name='default-email-transport', defaults={'mode': 'email'})

    def person(name, *groups, kind='internal'):
        user = User(username=f'{name}@example.invalid', email=f'{name}@example.invalid', name=name.title(), type=kind)
        user.set_unusable_password()
        user.save()
        user.groups.add(*groups)
        return fresh(user)

    priya, ravi, plain = person('priya', admins, staff), person('ravi', admins, staff), person('plain', staff)
    erp = person('erp', callers, kind='service_account')
    User.objects.filter(username='akadmin').update(is_active=False)
    caller = Token.objects.create(identifier='erp-caller', user=erp, intent=TokenIntents.INTENT_API, expiring=False)
    old_flow = Flow.objects.create(slug='old-flow', name='old-flow', title='As it was', designation='enrollment')
    Role.objects.create(name='Old role').assign_perms('authentik_core.view_user')
    old_program = Token.objects.create(identifier='old-program', user=person('robot', kind='service_account'), intent=TokenIntents.INTENT_API, expiring=False)
    links_flow = Flow.objects.create(slug='links', name='links', title='x', designation='stage_configuration')
    Brand.objects.update_or_create(domain='testserver', defaults={'flow_recovery': links_flow})
    keys = {u.pk: Passkey(u, providers[0]) for u in (priya, ravi)}
    signer = Ed25519PrivateKey.generate()
    public = base64.b64encode(signer.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    profile = {'site': 'erp.example.com', 'expect_base_url': BASE, 'public_key': public, 'caller_group': callers.name, 'staff_group': staff.name, 'passkey_providers': providers,
               'admin_group': admins.name, 'alert_group': alarm.name,
               'texts': {'title': 'T', 'refused': 'R', 'name': '{name} (full rights)', 'alert': '{name} opened full rights'}}
    counter = [int(time.time())]

    def call(kind, number, who=None, minutes=0, issued=None, client=None, header=None, proof=None, given=None):
        if issued is None:
            counter[0] += 1
            issued = counter[0]
        uuid = str(who.uuid) if who else ''
        text = json.dumps(['unformat-full-rights-2', given or 'erp.example.com', kind, number, uuid, minutes, issued], separators=(',', ':')).encode()
        query = {'kind': kind, 'id': number, 'person': uuid, 'minutes': minutes, 'issued': issued,
                 'proof': proof or base64.b64encode(signer.sign(text)).decode()}
        extra = {} if header is False else {'HTTP_AUTHORIZATION': 'Bearer ' + (header or caller.key)}
        answer = (client or Client()).get(f'/api/v3/core/applications/{module["APP"]}/check_access/', query, **extra)
        return answer.status_code == 200 and answer.json().get('passing') is True

    # ---------- beside today's setup ----------
    folder = Path(tempfile.mkdtemp())
    receipt = str(folder / 'receipt.json')
    leaky = ExpressionPolicy.objects.create(name='leaky', expression='password = "not-for-every-eye"\nreturn True')
    found = module['plan'](profile)['problems']
    check(len(found) == 1 and "'leaky'" in found[0] and 'not-for-every-eye' not in found[0], f'a policy that holds a secret stops it: its name, never the value {found}')
    leaky.delete()
    found = module['plan'](profile)['problems']
    check(found == [], f'the plan has no problem {found or ""}')
    module['apply'](profile, receipt)
    check(module['check'](profile) == [], 'apply, then check is empty')
    check(module['apply'](profile, receipt) == [], 'a second apply changes nothing')
    check(fresh(priya).is_superuser and not full_rights().is_active and full_rights().is_superuser,
          'today\'s administrators keep their rights; the account is off')
    check(any('no window opened by the business system' in p for p in module['ready'](profile)), 'the move is refused before a window was used')

    check(any('has not agreed the texts' in p for p in module['ready'](profile)), 'and before the owner agreed the texts')

    # ---------- nothing opens without an approval ----------
    at_priya = browser(priya)
    check(sign_in(at_priya, keys[priya.pk])['component'] == 'ak-stage-access-denied', 'no window: refused')
    check(me(at_priya)['username'] == priya.username and not full_rights().is_active, 'and the browser stays who it was')
    check(not call('open', 'c1', priya, 30, proof=base64.b64encode(b'0' * 64).decode()), 'a wrong signature opens nothing')
    check(not call('open', 'c1', priya, 30, given='test.example.com'), 'a test site with the same key opens nothing')
    check(not call('open', 'c1', priya, 61) and not call('open', 'c1', priya, 9), 'more than 60 and less than 10 minutes are refused')
    check(not call('open', 'c1', plain, 30), 'a person without a passkey is refused')
    for_plain = Passkey(plain, providers[0])
    check(not call('open', 'c1', plain, 30), 'and one who is no administrator, also with a valid signature')
    for_plain.row.delete()
    check(not call('open', 'c1', priya, 30, issued=int(time.time()) - 400), 'an old approval is refused')
    check(not call('open', 'c1', priya, 30, header=False, client=browser(erp)), 'the account\'s cookie alone is no call')
    admin_key = Token.objects.create(identifier='admin-key', user=ravi, intent=TokenIntents.INTENT_API)
    check(not call('open', 'c1', priya, 30, header=admin_key.key), 'an administrator\'s token cannot call')
    check(standing().get('state') is None, 'and nothing is open')

    # ---------- the Windows client's way in: a browser that knows nobody, first the ordinary sign-in, then this flow ----------
    door, word, by_door = person('door', staff), b64(os.urandom(24)), Client()
    door.set_password(word)
    door.save()
    # This server has no worker, so none of authentik's own flows: the smallest ordinary sign-in, named by the brand as in life.
    from authentik.stages.identification.models import IdentificationStage, UserFields
    from authentik.stages.password import BACKEND_INBUILT
    from authentik.stages.password.models import PasswordStage
    from authentik.stages.user_login.models import UserLoginStage
    ordinary = Flow.objects.create(slug='ordinary-rights', name='ordinary-rights', title='x', designation='authentication')
    for order, stage in enumerate((IdentificationStage.objects.create(name='who', user_fields=[UserFields.USERNAME]), PasswordStage.objects.create(name='word', backends=[BACKEND_INBUILT]), UserLoginStage.objects.create(name='in'))):
        FlowStageBinding.objects.create(target=ordinary, stage=stage, order=order)
    Brand.objects.filter(domain='testserver').update(flow_authentication=ordinary)
    way = by_door.get('/flows/-/default/authentication/?next=%2Fif%2Fflow%2Ffull-rights%2F')
    check(way.status_code == 302 and '/if/flow/' in way['Location'] and 'next=%2Fif%2Fflow%2Ffull-rights%2F' in way['Location'], f'the ordinary sign-in keeps where it leads next {way.get("Location")}')
    flow = way['Location'].split('/if/flow/')[1].split('/')[0]
    url = EXECUTOR.format(flow) + 'next%3D%252Fif%252Fflow%252Ffull-rights%252F'
    now = by_door.get(url, follow=True).json()
    for _ in range(4):
        if now['component'] == 'xak-flow-redirect':
            break
        now = by_door.post(url, json.dumps({'component': now['component'], 'uid_field': door.username, 'password': word}), content_type='application/json', follow=True).json()
    check(now['component'] == 'xak-flow-redirect' and now['to'].endswith('/if/flow/full-rights/'), f'and after it comes the page for full rights {now.get("component")} {now.get("to")}')
    check(me(by_door)['username'] == door.username and step(by_door)['component'] == 'ak-stage-access-denied', 'which gives nothing without an approval')

    # ---------- a window ----------
    counter[0] += 1
    issued = counter[0]
    check(call('open', 'c1', priya, 10, issued=issued), 'the signed approval opens it')
    event = Event.objects.filter(action='custom_full_rights_open').order_by('-created').first()
    alarm.users.add(ravi)
    with mock.patch.object(tasks, 'CurrentTask'), mock.patch.object(tasks, 'notification_transport') as sent:
        tasks.event_trigger_handler.fn(event.event_uuid, module['ALERT_RULE'])
        tasks.event_trigger_handler.fn(Event.objects.exclude(action='custom_full_rights_open').first().event_uuid, module['ALERT_RULE'])
    check(event.summary == 'Priya opened full rights' and [c.kwargs['args'][2] for c in sent.send_with_options.call_args_list] == [ravi.pk],
          'authentik itself sends its alert, for this event only')
    check(not call('open', 'c1', priya, 10, issued=issued), 'the same approval again is refused')
    check(not call('open', 'c2', ravi, 10), 'a second window at the same time is refused')
    check(not full_rights().is_active, 'the account is still off')
    at_ravi = browser(ravi)
    check(sign_in(at_ravi, keys[ravi.pk])['component'] == 'ak-stage-access-denied', 'another administrator cannot use it')
    check('response_errors' in sign_in(at_priya, keys[ravi.pk]) and me(at_priya)['username'] == priya.username, 'another person\'s passkey is refused')
    stranger = Passkey(priya, other_provider)
    check('response_errors' in sign_in(at_priya, stranger), 'a passkey of a provider that is not allowed is refused')
    stranger.row.delete()
    began = REAL_NOW()
    done = sign_in(at_priya, keys[priya.pk])
    who = me(at_priya)
    check(done['component'] == 'xak-flow-redirect' and who['username'] == module['ACCOUNT'] and who['is_superuser'],
          'with the own passkey the browser has full rights')
    check(who['name'] == 'Priya (full rights)' and who['settings']['full_rights']['mail'] == priya.email, 'the name says who it is')
    end = row_of(at_priya).expires
    check(timedelta(minutes=10) <= end - began < timedelta(minutes=10, seconds=30), 'the session ends after the approved minutes')
    check(abs(end - module['_core']()['moment'](standing()['until'])) < timedelta(seconds=30), 'as the record says')

    # ---------- the fixed end ----------
    for minute in (3, 6, 9):
        with later(minutes=minute):
            check(me(at_priya)['username'] == module['ACCOUNT'] and row_of(at_priya).expires == end, f'minute {minute}: open, and working on does not move the end')
    with later(minutes=9):
        old = bytes(row_of(at_priya).session_data)
        check(step(at_priya)['component'] == 'ak-stage-access-denied', 'the flow again, inside the window: refused')
        check(bytes(row_of(at_priya).session_data) != old and row_of(at_priya).expires == end, 'a changed session is stored with the same end')
    check(step(browser(priya))['component'] == 'ak-stage-access-denied', 'a second sign-in with the same approval is refused')
    with later(minutes=10, seconds=5):
        check(me(at_priya) is None, 'after the end the browser has nothing, with no job and no call')
    with later(hours=3):
        check(me(at_priya) is None, 'a clock that jumps ahead ends it too')
    with later(hours=-1):
        check(row_of(at_priya).expires == end, 'a clock set back does not move the end; it only comes later (named in the guide)')
    recovery = Token.objects.create(identifier='recovery-x', user=full_rights(), intent=TokenIntents.INTENT_RECOVERY)
    by_link = Client()
    by_link.get(f'/recovery/use-token/{recovery.key}/')
    check((me(by_link) or {}).get('username') == module['ACCOUNT'] and row_of(by_link).expires > end + timedelta(hours=1),
          'a recovery link gives a session without our end')
    at_event()
    check(me(by_link) is None and me(at_priya)['username'] == module['ACCOUNT'], 'which its own sign-in event ends; the window goes on')

    # ---------- what somebody with the rights writes on the account ----------
    honest, forged = standing(), full_rights()
    far = '2099-01-01T00:00:00+00:00'
    core = module['_core']()
    for odd in ({'state': 'open', 'opened': far, 'start_by': far, 'minutes': 525600}, {'until': far}, {'minutes': 525600, 'until': far}, {'start_by': far}):
        check(core['over']({**honest, **odd}, REAL_NOW()), f'times outside the limits are over {sorted(odd)}')
    forged.attributes = {**forged.attributes, 'unformat_full_rights': {**honest, 'id': 'server-made-up', 'state': 'open', 'opened': far, 'start_by': far, 'minutes': 525600}}
    forged.save()
    check(step(browser(priya))['component'] == 'ak-stage-access-denied', 'a made-up window signs nobody in')
    forged.attributes = {**forged.attributes, 'unformat_full_rights': honest}
    forged.save()

    # ---------- what is left behind ----------
    mallory, friends, below = person('mallory', staff), Group.objects.create(name='Friends', is_superuser=True), Group.objects.create(name='Below')
    friends.users.add(mallory)
    below.parents.add(admins)
    helper, staffer = person('helper', admins, staff), person('staffer', staff)
    # authentik's own roles: a new one, an old one given more, an old one given to somebody, and rights for whatever somebody makes later.
    new_role, old_role = Role.objects.create(name='New role'), Role.objects.get(name='Old role')
    new_role.assign_perms('authentik_core.reset_user_password')
    fresh(mallory).roles.add(new_role, old_role)
    staff.roles.add(old_role)
    old_role.assign_perms('authentik_core.view_token_key')
    old_role.assign_perms('authentik_core.change_user', fresh(priya))
    fresh(mallory).assign_perms_to_managed_role('authentik_core.impersonate')
    InitialPermissions.objects.create(name='For later', role=old_role)
    # Nothing wrong: a person who makes an access key of their own in the same half hour may see it again.
    phone = Token.objects.create(identifier='mail-program', user=plain, intent=TokenIntents.INTENT_APP_PASSWORD)
    fresh(plain).assign_perms_to_managed_role('authentik_core.view_token_key', phone)
    ScopeMapping.objects.create(name='Sly mapping', scope_name='sly', expression='return {}')
    old_flow.title = 'Changed'
    old_flow.save()
    Invitation.objects.create(name='for-ravi', flow=old_flow, created_by=full_rights(), expires=REAL_NOW() + timedelta(hours=1), fixed_data={'user_id': ravi.pk, 'email': ravi.email})
    Token.objects.create(identifier='link-of-plain', user=plain, intent=TokenIntents.INTENT_RECOVERY)
    made = {who.username: at_priya.post(f'/api/v3/core/users/{who.pk}/recovery/', '{}', content_type='application/json') for who in (staffer, ravi)}
    check(all(a.status_code == 200 and '/if/flow/links/' in a.json()['link'] for a in made.values()), f'links from the admin page {[a.content[:200] for a in made.values()]}')
    check({str(t.user_id): t.intent for t in FlowToken.objects.all()} == {str(staffer.pk): 'verification', str(ravi.pk): 'verification'}, 'they are flow tokens with another intent')
    left = Token.objects.create(identifier='left-behind', user=erp, intent=TokenIntents.INTENT_API, expiring=False)
    own = Token.objects.create(identifier='own-of-account', user=full_rights(), intent=TokenIntents.INTENT_API, expiring=False)
    account = full_rights()
    account.set_password(uuid4().hex)
    account.save()
    Passkey(account, providers[0])
    check(call('close', 'other') is False and me(at_priya), 'an end for another window does nothing')
    with later(hours=-2):
        check(call('close', 'c1'), 'the business system ends it, also with a wrong clock')
    check(me(at_priya) is None, 'the browser has nothing at once')
    account, found = full_rights(), standing()['done'][0]['found']
    check(not account.is_active and not account.has_usable_password() and not WebAuthnDevice.objects.filter(user=account).exists(), 'the account has no way in')
    check(not fresh(mallory).is_superuser and not fresh(helper).is_superuser and not Group.objects.get(pk=friends.pk).is_superuser
          and not Group.objects.get(pk=below.pk).parents.exists(), 'new superusers and groups with full rights are taken back')
    check(fresh(priya).is_superuser and fresh(ravi).is_superuser, 'those of before stay')
    check(not Token.objects.including_expired().filter(pk__in=[left.pk, own.pk]).exists()
          and Token.objects.filter(pk__in=[phone.pk, caller.pk, admin_key.pk]).count() == 3,
          'new tokens of programs and of the account are gone; a person\'s own and the old ones stay')
    check('left-behind' in found['tokens'] and 'mail-program' in found['tokens_left'] and 'Friends' in found['groups']
          and helper.username in found['people'], f'and all of it is written down {found}')
    check(not Role.objects.filter(name='New role').exists() and not fresh(mallory).roles.filter(name='Old role').exists() and not staff.roles.exists()
          and not InitialPermissions.objects.filter(name='For later').exists() and not fresh(mallory).has_perm('authentik_core.impersonate'),
          'new roles, new holders and new permissions of roles are gone')
    check(set(RoleModelPermission.objects.filter(role=old_role).values_list('permission__codename', flat=True)) == {'view_user'}
          and not RoleObjectPermission.objects.filter(role=old_role).exists(), 'an old role has what it had')
    check(fresh(plain).has_perm('authentik_core.view_token_key', phone), 'a person still sees the access key they made themselves')
    check({'New role', 'Old role: view_token_key', f'Old role: {mallory.username}', 'For later'} <= set(found['roles']), 'the roles are named')
    check(not FlowToken.objects.filter(user=ravi).exists() and FlowToken.objects.filter(user=staffer).exists(), 'the admin page\'s link for an administrator is gone')
    check(sorted(s for s in found['setup'] if ' group ' not in s) == ['changed flow old-flow', 'new scopemapping Sly mapping'], f'every changed or new rule, mapping and flow is named, nothing else {found["setup"]}')
    check({(row['for'], row['admin']) for row in found['links'] if row['new']} == {(ravi.username, True), (plain.username, False), (staffer.username, False)}, f'open links are named, and for whom {found["links"]}')
    Invitation.objects.filter(name='for-ravi').delete()
    Token.objects.filter(identifier='link-of-plain').delete()

    # ---------- everything somebody with the rights could think of, at once ----------
    def attack():
        """As the account itself could write it through authentik's own pages. Answers the window's number as it stands there now."""
        Event(action='model_created', app='x', user='odd', context=['odd']).save()
        fresh(erp).groups.add(admins)                                   # the business system's account: an administrator's call is refused
        at_priya.post('/api/v3/core/tokens/old-program/set_key/', json.dumps({'key': 'known-to-somebody-else-0123456789'}), content_type='application/json')
        check(Token.objects.get(identifier='old-program').key != old_program.key, 'a known key for an old program')
        BlueprintInstance.objects.create(name='Every hour', content='version: 1\nentries: []')
        again = Passkey(ravi, providers[0])
        own, row = Group.objects.get(name=module['OWN_GROUP']), full_rights()
        impostor = person('impostor', own)
        state = row.attributes['unformat_full_rights']
        state.update(id={'odd': [1]}, last_issued='soon', done='none', seen=5, opened='soon', reason='x' * 600_000)
        state['before']['roles'].update(everywhere='x', holders=5)
        User.objects.filter(pk=row.pk).update(username='ghost', path='elsewhere', type='external', email='ghost@example.invalid', attributes=row.attributes)
        User.objects.filter(pk=impostor.pk).update(username=module['ACCOUNT'])
        return module['_core']()['number_of'](state), impostor, again

    def ended(impostor, again, what):
        last, account = standing()['done'][0]['found'], full_rights()
        check((account.pk, account.is_active, account.path, account.email) == (the_account, False, module['ACCOUNT'], '') and me(at_priya) is None, f'{what}: the account is itself again and off')
        check(not fresh(impostor).is_superuser and not fresh(impostor).is_active and not fresh(erp).is_superuser, f'{what}: who took its name has nothing')
        check(not Token.objects.including_expired().filter(identifier='old-program').exists() and not BlueprintInstance.objects.get(name='Every hour').enabled,
              f'{what}: the changed key is gone, the blueprint is off')
        check(last['failed'] == ['roles'] and last['name'] == 1 and any(row['for'] == ravi.username and row['kind'] == 'webauthndevice' and row['admin'] for row in last['links']),
              f'{what}: an odd list stops one step only, and it is told {last}')
        again.row.delete()
        fresh(erp).groups.remove(admins)
        BlueprintInstance.objects.filter(name='Every hour').delete()
        User.objects.filter(pk=impostor.pk).delete()
        Token.objects.create(identifier='old-program', user=old_program.user, intent=TokenIntents.INTENT_API, expiring=False, key=old_program.key)
    the_account = full_rights().pk
    check(call('open', 'c3', priya, 10) and sign_in(at_priya := browser(priya), keys[priya.pk]), 'a window to attack')
    number, impostor, again = attack()
    check(not call('close', 'c3') and not call('close', 'any', issued=int(time.time()) - 400) and call('close', 'any'), 'the business system ends it without knowing the number, with a fresh command')
    ended(impostor, again, 'today')
    check(fresh(priya).is_superuser and fresh(ravi).is_superuser and module['check'](profile) == [], 'today\'s administrators keep their rights')
    check(call('close-all', number) and fresh(priya).is_superuser, 'before the move "close-all" is a "close": nobody loses anything')

    # ---------- a list of before that was changed, and an end that somebody wrote ----------
    digest = lambda value: hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    check(call('open', 'c3b', priya, 10) and standing()['before'], 'a window')
    opened_with = digest(standing()['before'])
    check(call('close', 'c3b') and standing()['done'][0]['compared'] == opened_with and 'snapshot' not in standing()['done'][0]['found'], 'the end names the list it compared with')
    check(call('close', 'c3b') and 'snapshot' not in standing()['done'][0]['found'], 'its own entry stays as it is')
    check(call('open', 'c3c', priya, 10), 'a window')
    opened_with, row = digest(standing()['before']), full_rights()
    lasting = Role.objects.create(name='Lasting')
    row.attributes['unformat_full_rights']['before']['roles']['roles'].append(str(lasting.pk))
    row.save()
    check(call('close', 'c3c') and Role.objects.filter(pk=lasting.pk).exists() and standing()['done'][0]['compared'] != opened_with, 'a role hidden in the list stays, and the digest tells')
    for again in (False, True):                         # the account looks closed, or another window runs in its place
        check(call('open', f'c3d{again}', priya, 10), 'a window')
        row = full_rights()
        state = row.attributes['unformat_full_rights']
        forged = {'id': state['id'], 'ended': state['opened'], 'because': 'time', 'found': {}, 'compared': digest(state['before']), 'seal': state['done'][0]['seal']}
        state['done'].insert(0, forged)
        state.update(id='odd') if again else state.update(state='closed')
        row.is_active = False
        row.save()
        check(call('close', 'any') and next(d for d in standing()['done'] if d['id'] == forged['id'])['found'].get('snapshot'), 'an end that somebody wrote is marked')
        check(call('close', 'any') and next(d for d in standing()['done'] if d['id'] == forged['id'])['found'].get('snapshot'), 'and stays marked')
    lasting.delete()

    # ---------- the server's command, and an approval nobody used ----------
    why = 'the business system is down'
    check('within 30 minutes' in module['open_on_server'](ravi.username, why, 10), 'the server opens a window')
    with later(minutes=31):
        check(step(browser(ravi))['component'] == 'ak-stage-access-denied', 'after 30 minutes it can no longer be used')
        at_event('login', ravi)
        check(standing()['state'] == 'closed' and standing()['done'][0]['because'] == 'time', 'and it is closed')
    module['open_on_server'](ravi.username, why, 10)
    at_ravi = browser(ravi)
    sign_in(at_ravi, keys[ravi.pk])
    check(me(at_ravi)['name'] == 'Ravi (full rights)', 'the same flow, own passkey')
    module['close_on_server']()
    last = standing()['done'][0]
    check(me(at_ravi) is None and (last['by'], last['reason']) == ('server', why), 'and the server ends it')

    # ---------- moving over, and back ----------
    profile['texts_agreed'] = base64.b64encode(signer.sign(json.dumps(['unformat-full-rights-texts-2', 'erp.example.com'], separators=(',', ':')).encode())).decode()
    old = Invitation.objects.create(name='made-before', flow=old_flow, created_by=ravi, expires=REAL_NOW() + timedelta(hours=1), fixed_data={'user_id': plain.pk, 'email': plain.email})
    found = module['ready'](profile)
    check(len(found) == 1 and 'made-before' in found[0], f'an invitation that stops working at the move is named {found}')
    old.delete()
    found = module['ready'](profile)
    check(found == [], f'both ways were used: the move may run {found or ""}')
    moved = str(folder / 'moved.json')
    check(admins.name in module['move'](profile, moved), 'the move')
    check(not fresh(priya).is_superuser and fresh(priya).groups.filter(pk=admins.pk).exists() and module['check'](profile) == [],
          'nobody holds full rights; nobody left a group')
    check(module['state']()['only_way_to_full_rights'], 'the account is the only way')
    try:
        module['rollback'](receipt)
        refused = False
    except RuntimeError:
        refused = True
    check(refused, 'rollback is refused while nobody else has full rights')
    at_priya = browser(priya)
    check(at_priya.get('/api/v3/admin/system/').status_code == 403, 'an administrator can do nothing special in daily work')
    check(call('open', 'c5', priya, 10) and sign_in(at_priya, keys[priya.pk]) and at_priya.get('/api/v3/admin/system/').status_code == 200,
          'and everything in a window')

    # ---------- after the move: hidden in the list of before ----------
    def hide():
        """Somebody with the rights keeps them for others and writes it into the record as if it had always been so."""
        admins.refresh_from_db()
        admins.is_superuser = True
        admins.save()
        own = Group.objects.get(name=module['OWN_GROUP'])
        own.users.add(mallory)
        child = Group.objects.create(name=f'Child {uuid4().hex[:6]}')
        child.parents.add(own)
        child.users.add(plain)
        row = full_rights()
        row.attributes['unformat_full_rights']['before'] = module['_core']()['snapshot']()
        return row

    def nobody():
        return not any(fresh(u).is_superuser for u in (priya, ravi, mallory, plain, helper)) and module['moved']()
    Token.objects.create(identifier='link-of-ravi', user=ravi, intent=TokenIntents.INTENT_RECOVERY)
    hide()       # the list as the opening wrote it: only the rights are hidden below
    check(call('close', 'c5') and nobody() and not Token.objects.including_expired().filter(identifier='link-of-ravi').exists(),
          'after the move too a new recovery link for an administrator is deleted')
    check(call('open', 'c5b', priya, 10), 'again')
    hide().save()
    check(not nobody() and call('close', 'c5b') and nobody(), 'after the move the list is not asked: everybody but the account loses the rights')
    check(call('open', 'c6', priya, 10), 'once more')
    row = hide()
    row.attributes['unformat_full_rights']['only_way'] = False            # and the mark on the account
    row.save()
    check(call('close', 'c6') and not nobody(), 'what stands on the account can be rewritten')
    check(call('close-all', 'c6') and nobody() and standing()['done'][0]['found']['late'], 'the business system\'s own mark takes it back, and it is written down')
    check(not call('close-all', 'other-number') and not call('close-all', 'c6', issued=int(time.time()) - 400), 'not for another window and not an old one')
    check(not call('close-all', 'c6', proof=base64.b64encode(b'0' * 64).decode()), 'only with its signature')
    ghost = full_rights()
    User.objects.filter(pk=ghost.pk).update(username='ghost', is_active=True)
    check(call('close', 'c6') and not fresh(ghost).is_active and fresh(ghost).username == module['ACCOUNT'], 'an account that was renamed is found and switched off')
    # The same attack as before the move.
    check(call('open', 'c6b', priya, 10) and sign_in(at_priya := browser(priya), keys[priya.pk]), 'a window to attack after the move')
    number, impostor, again = attack()
    check(call('close', number) and call('close-all', module['_core']()['number_of'](standing()['done'][0])) and nobody(), 'nobody keeps anything')
    ended(impostor, again, 'after the move')
    check(module['check'](profile) == [], 'all in place again')

    # ---------- what a program signs in with ----------
    paper = folder / 'program.txt'
    module['program_token'](erp.username, 'program-1', str(paper))
    made = Token.objects.get(identifier='program-1')
    check(made.key == paper.read_text() and not made.expiring, 'a program gets its access on the server')
    check(call('open', 'c7', priya, 10), 'a window')
    for who, name in ((erp.username, 'program-2'), (ravi.username, 'program-3')):
        try:
            module['program_token'](who, name, str(folder / name))
            refused = False
        except RuntimeError:
            refused = True
        check(refused, f'not in a window, and not for a person: {name}')
    check(call('close', 'c7') and Token.objects.filter(identifier='program-1').exists(), 'its end leaves what was made before')

    # ---------- who made an invitation ----------
    rules = {'__name__': 'native_recovery'}
    exec(compile((HERE.parent / 'invite-recovery' / 'native_recovery.py').read_text(), 'native_recovery.py', 'exec'), rules)
    module['close_on_server']()
    flow = Flow.objects.get(slug=module['FLOW'])
    whole = REAL_NOW().replace(microsecond=0) + timedelta(hours=1)
    theirs = Invitation(name='enroll-x', flow=flow, created_by=full_rights(), expires=whole, single_use=True, fixed_data={})
    check(rules['may_invite'](full_rights(), theirs), 'an invitation made in a window still counts after it')
    check(not rules['may_invite'](fresh(plain), theirs), 'one of an ordinary person does not')
    mine = Invitation(name='enroll-y', flow=flow, created_by=erp, expires=whole, single_use=True, fixed_data={'user_id': plain.pk, 'email': plain.email})
    check(not rules['may_invite'](erp, mine), 'the business system\'s account invites nobody while it is not set up')
    rules.update(ERP_KEY=public, ERP_SITE='erp.example.com', ERP_GROUP=callers.name)
    check(not rules['may_invite'](erp, mine), 'nor with its token alone')
    text = json.dumps(['unformat-invitation-2', 'erp.example.com', mine.name, str(plain.pk), plain.email, flow.slug, int(whole.timestamp()), 1], separators=(',', ':')).encode()
    mine.fixed_data['erp_proof'] = base64.b64encode(signer.sign(text)).decode()
    check(rules['may_invite'](erp, mine), 'with its signature it does')
    mine.fixed_data['email'] = priya.email
    check(not rules['may_invite'](erp, mine), 'for nobody else than it signed for')

    module['back'](moved)
    check(call('open', 'c8', priya, 10) and call('close', 'c8') and call('close-all', 'c8') and fresh(priya).is_superuser and fresh(ravi).is_superuser,
          'a business system that did not hear of the way back takes nothing from today\'s administrators')
    check(fresh(priya).is_superuser, 'the way back')
    module['rollback'](receipt)
    check(not User.objects.filter(username=module['ACCOUNT']).exists() and not Application.objects.filter(slug=module['APP']).exists()
          and fresh(priya).is_superuser, 'rollback removes all of it')

    # For part 2: a window that is open while the process ends.
    module['apply'](profile, str(folder / 'again.json'))
    module['open_on_server'](priya.username, 'restart', 10)
    at_priya = browser(priya)
    sign_in(at_priya, keys[priya.pk])
    check(me(at_priya)['username'] == module['ACCOUNT'], 'a window for part 2')
    SAVED.write_text(json.dumps({name: morsel.value for name, morsel in at_priya.cookies.items()}))


after_restart() if globals().get('PART') == 2 else everything()
print('NATIVE_OK', len(passed))
