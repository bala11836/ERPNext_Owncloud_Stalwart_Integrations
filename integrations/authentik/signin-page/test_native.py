"""The passkey page on a REAL authentik of the release we run (P198). Only on a throwaway one: it makes accounts, flows and applications.

    SIGNIN_PAGE_THROWAWAY=yes ak shell -c "exec(open('/signin-page/test_native.py').read())"            # the rules
    SIGNIN_PAGE_THROWAWAY=yes ak shell -c "FOR_BROWSER = True; exec(open('/signin-page/test_native.py').read())"   # leaves it standing for test_page.py

It goes through authentik's own authorization page, flow executor, check of a passkey (made here in software) and sessions.
`.github/workflows/full-rights-real.yml` runs it with the pinned image. The browser block and the app-keys rule are stood in for by one
rule of the same place and form. Written with AI assistance (Claude).
"""
import base64
import hashlib
import json
import os
import struct
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.test import Client
from django.utils import timezone

from authentik.brands.models import Brand
from authentik.core.models import Application, Group, User
from authentik.events.models import Event
from authentik.flows.models import Flow, FlowStageBinding, Stage
from authentik.lib.config import CONFIG
from authentik.policies import process
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import AuthorizationCode, OAuth2Provider, RedirectURI, RedirectURIMatchingMode
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice, WebAuthnDeviceType
from authentik.stages.deny.models import DenyStage
from authentik.stages.identification.models import IdentificationStage
from authentik.stages.user_login.models import UserLoginStage
from authentik.tenants.utils import get_current_tenant

if os.environ.get('SIGNIN_PAGE_THROWAWAY') != 'yes':
    raise SystemExit('only on a throwaway authentik: SIGNIN_PAGE_THROWAWAY=yes')

HERE, RECOVERY = Path('/signin-page'), Path('/invite-recovery/native_recovery.py')
BROWSER = bool(globals().get('FOR_BROWSER'))
HOST = 'localhost' if BROWSER else 'testserver'
BASE = 'https://sso.example.com'
os.environ['AUTHENTIK_WEB__BASE_URL'] = BASE
CONFIG.set('cache.timeout_policies', 0)
process.CACHE_TIMEOUT = 0
module = {'__name__': 'signin_page'}
exec(compile((HERE / 'signin_page.py').read_text(), 'signin_page.py', 'exec'), module)
GOOGLE, FOREIGN = 'ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4', '08987058-cadc-4b81-b6e1-30de50dcbe96'
BACK, OLD, NEW = 'https://x.example.com/back', 'today-signin', 'cloud-signin'
PAGE = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
PHONE = 'Dalvik/2.1.0 (Linux; U; Android 15)'
passed, failed = [], []


def check(condition, name):
    """Goes on after a failure: one run then shows everything."""
    (passed if condition else failed).append(name)
    print('ok' if condition else 'FAILED', name, flush=True)


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


class Passkey:
    """A passkey in software: authentik checks its real signature."""
    def __init__(self, aaguid=GOOGLE, seen=True):
        self.aaguid, self.seen, self.key, self.id, self.count = aaguid, seen, ec.generate_private_key(ec.SECP256R1()), os.urandom(16), 0
        point = self.key.public_key().public_numbers()
        self.cose = bytes.fromhex('a5010203262001215820') + point.x.to_bytes(32, 'big') + bytes.fromhex('225820') + point.y.to_bytes(32, 'big')

    def answer(self, challenge):
        self.count += 1
        client = json.dumps({'type': 'webauthn.get', 'challenge': challenge, 'origin': 'http://testserver', 'crossOrigin': False}).encode()
        data = hashlib.sha256(HOST.encode()).digest() + (b'\x05' if self.seen else b'\x01') + struct.pack('>I', self.count)
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {'id': b64(self.id), 'rawId': b64(self.id), 'type': 'public-key', 'clientExtensionResults': {},
                'response': {'authenticatorData': b64(data), 'clientDataJSON': b64(client), 'signature': b64(signature), 'userHandle': None}}

    def kept_for(self, user, typed=True):
        WebAuthnDevice.objects.create(user=user, name='test', confirmed=True, credential_id=b64(self.id), public_key=b64(self.cose), rp_id=HOST, aaguid=self.aaguid,
                                      device_type=WebAuthnDeviceType.objects.get(aaguid=self.aaguid) if typed else None)
        return self


class Tab:
    """A browser (or the phone app) that starts a sign-in at the application and goes on until it is let in, refused or stuck."""
    def __init__(self, agent=PAGE):
        self.web, self.keys, self.flows, self.last = Client(HTTP_USER_AGENT=agent), 0, [], {}

    def open(self, state='s', later=0, **more):
        self.address = '/application/o/authorize/?' + urlencode({'client_id': 'page-erp', 'response_type': 'code', 'scope': 'openid', 'redirect_uri': BACK, 'state': state, **more})
        return self.go(self.address, later)

    def go(self, address, later=0):
        """One address: the flow it leads to, or the code of the application."""
        now = timezone.now
        with mock.patch('django.utils.timezone.now', lambda: now() + timedelta(seconds=later)):
            answer = self.web.get(address)
        to = answer.headers.get('Location', '')
        self.code = parse_qs(urlsplit(to).query).get('code', [None])[0] if to.startswith(BACK) else None
        self.flow, self.query = (urlsplit(to).path.split('/')[3], urlsplit(to).query) if to.startswith('/if/flow/') else (None, '')
        self.state = parse_qs(urlsplit(to).query).get('state', [None])[0] if self.code else None
        if self.flow:
            self.flows.append(self.flow)
            self.step()
        return self

    def step(self, data=None):
        url = f'/api/v3/flows/executor/{self.flow}/?query={quote(self.query)}'
        answer = self.web.get(url, follow=True) if data is None else self.web.post(url, json.dumps(data), content_type='application/json', follow=True)
        self.last = answer.json()
        return self.last

    def email(self):
        """"Use email instead": the link as it stands, without any address."""
        self.flow, self.query = NEW + '-email', ''
        self.flows.append(self.flow)
        self.step()
        return self

    def on(self, name=None, key=None, most=1):
        """Goes on with this name and this key, `most` answers of the key."""
        for _ in range(12):
            kind = self.last.get('component')
            if self.code or not kind:
                break
            if kind == 'xak-flow-redirect':
                to = self.last['to']
                if to.startswith('/if/flow/'):
                    self.flow, self.query = urlsplit(to).path.split('/')[3], urlsplit(to).query
                    self.flows.append(self.flow)
                    self.step()
                else:
                    self.last = {}
                    self.landed = to
                    self.go(to) if to.startswith('/application/') else None
            elif kind == 'ak-stage-identification' and name:
                self.step({'component': kind, 'uid_field': name})
                name = None
            elif kind == 'ak-stage-authenticator-validate' and key and most and self.last['device_challenges']:
                most, self.keys = most - 1, self.keys + 1
                self.step({'component': kind, 'webauthn': key.answer(self.last['device_challenges'][0]['challenge']['challenge'])})
            else:
                break
        return self

    def who(self):
        copy = Client()
        for name, morsel in self.web.cookies.items():
            copy.cookies[name] = morsel.value
        answer = copy.get('/api/v3/core/users/me/')
        return answer.json()['user']['username'] if answer.status_code == 200 else None

    def told(self):
        return {k: self.last.get(k) for k in ('component', 'error_message', 'response_errors') if self.last.get(k)} | {'flows': self.flows, 'who': self.who(), 'keys': self.keys}


def person(name, *groups, active=True):
    user = User(username=name, email=name, name=name, type='internal', is_active=active)
    user.set_unusable_password()
    user.save()
    user.groups.add(*groups)
    return user


def rule(name, expression, target, negate, failure):
    policy = ExpressionPolicy.objects.create(name=name, expression=expression)
    PolicyBinding.objects.create(target=target, policy=policy, order=0, negate=negate, failure_result=failure)
    return policy


def build():
    """Today's sign-in, as configuration.json makes it, and an application."""
    for aaguid in (GOOGLE, FOREIGN):
        WebAuthnDeviceType.objects.get_or_create(aaguid=aaguid, defaults={'description': 'test'})
    staff, _ = Group.objects.get_or_create(name='Workspace Users')
    flow = Flow.objects.create(slug=OLD, name=OLD, title='Log in to continue', designation='authentication', authentication='none')
    ask = IdentificationStage.objects.create(name='page-ask', user_fields=['username', 'email'], pretend_user_exists=True)
    use = AuthenticatorValidateStage.objects.create(name='page-use', device_classes=['webauthn'], not_configured_action='deny', webauthn_user_verification='required')
    use.webauthn_allowed_device_types.set(WebAuthnDeviceType.objects.filter(aaguid=GOOGLE))
    refusal, _ = DenyStage.objects.get_or_create(name='cloud-recovery-deny', defaults={'deny_message': 'refused by the gate'})
    block = DenyStage.objects.create(name='page-block', deny_message='refused by the block')
    at = {}
    for order, stage in ((10, ask), (20, use), (28, block), (29, refusal), (30, UserLoginStage.objects.create(name='page-login'))):
        at[order] = FlowStageBinding.objects.create(target=flow, stage=stage, order=order, evaluate_on_plan=False, re_evaluate_policies=True, policy_engine_mode='all')
    graph = json.loads(Path('/configuration.json').read_text())['entries']
    approved = next(e for e in graph if e['identifiers'].get('name') == 'cloud-passkey-approved-account')['attrs']['expression']
    rule('page-approved', approved, at[20], False, False)
    rule('page-blocked', 'user = request.context.get("pending_user")\nreturn bool(user and user.username.startswith("blocked"))\n', at[28], False, False)
    source = RECOVERY.read_text()
    rule('page-gate', source + "\ntry:\n    plan = request.context.get('flow_plan')\n    ctx = plan.context if plan else request.context\n    return allowed_signin(ctx)\nexcept Exception:\n    return False\n",
         at[29], True, True)
    to_app = Flow.objects.create(slug='page-to-app', name='page-to-app', title='x', designation='authorization')
    provider = OAuth2Provider.objects.create(name='page-erp', client_id='page-erp', grant_types=['authorization_code'], authorization_flow=to_app, authentication_flow=flow,
                                             redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, BACK)])
    Application.objects.create(slug='page-erp', name='page-erp', provider=provider)
    brand, _ = Brand.objects.get_or_create(domain=HOST)
    brand.flow_authentication, brand.branding_title, brand.branding_custom_css = flow, 'Example', '.ours { color: red; }'
    brand.save()
    return staff, flow, provider, brand


def meant(slug):
    """Every rule that stands in the way of a login here, read from authentik's own tables and not by the tool: {(rule, what it refuses on, on an error)}."""
    out, use = set(), {s.pk for s in AuthenticatorValidateStage.objects.all()}
    denies = {s.pk for s in DenyStage.objects.all()}
    for step in FlowStageBinding.objects.filter(target__slug=slug).order_by('order'):
        assert step.re_evaluate_policies and not step.evaluate_on_plan
        for b in PolicyBinding.objects.filter(target=step, enabled=True):
            name = b.policy.name
            if name.startswith(NEW):
                continue                        # the three rules of the page itself, which refuse nobody
            if step.stage_id in use:
                out.add((name, b.negate, not b.failure_result))        # skipped on "no": no key, so refused at the gate
            elif step.stage_id in denies:
                out.add((name, not b.negate, b.failure_result))
            else:
                out.add((name, 'at ' + Stage.objects.get_subclass(pk=step.stage_id).name, b.failure_result))
    return out


def everything():
    if Flow.objects.filter(slug=OLD).exists():                      # test_page.py's round, after the rules
        staff, old, provider = Group.objects.get(name='Workspace Users'), Flow.objects.get(slug=OLD), OAuth2Provider.objects.get(name='page-erp')
        brand, _ = Brand.objects.update_or_create(domain=HOST, defaults={'flow_authentication': old, 'branding_title': 'Example'})
    else:
        staff, old, provider, brand = build()
    before = {'css': brand.branding_custom_css, 'links': list(get_current_tenant().footer_links or [])}
    profile = {'expect_base_url': BASE, 'brand_domain': HOST, 'signin_flow': OLD}
    receipt = Path(tempfile.mkdtemp()) / 'receipt.json'
    said = module['plan'](profile)
    check(said['problems'] == [] and said['after'] == [], f'the plan has no problem {said["problems"] or said["after"] or ""}')
    module['apply'](profile, receipt)
    check(module['check'](profile) == [] and not module['on'](profile), 'after apply everything is in place and nobody is sent there yet')

    if BROWSER and User.objects.filter(username='ann@staff.example').exists():
        ann = ben = User.objects.get(username='ann@staff.example')
    else:
        ann, ben = person('ann@staff.example', staff), person('ben@staff.example', staff)
    key, bens = Passkey().kept_for(ann), Passkey().kept_for(ben)
    if BROWSER:
        module['switch_on'](profile)
        private = key.key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        print('FOR_THE_PAGE ' + json.dumps({'id': base64.b64encode(key.id).decode(), 'key': base64.b64encode(private).decode()}), flush=True)
        return

    tab = Tab().open()
    check(tab.flows == [OLD], 'before the switch a sign-in starts in the old flow')
    moved = module['switch_on'](profile)
    provider.refresh_from_db()
    brand.refresh_from_db()
    check(moved == ['brand ' + HOST, 'provider page-erp'] and brand.flow_authentication.slug == provider.authentication_flow.slug == NEW and module['check'](profile) == [],
          f'the switch moves the brand and the application {moved}')

    # ---------- the guards of both flows ----------
    print(json.dumps(module['guards'](profile), indent=1).replace('{"', '\n{"'), flush=True)
    a, b = meant(OLD), meant(NEW)
    for line in sorted(a | b, key=str):
        print('  guard', line, 'old:', line in a, 'new:', line in b, flush=True)
    check(a == b and len(a) == 3, 'every rule of the old flow stands in the new one, turned the same way, also on an error, and no other')

    others = {'switched off': person('off@staff.example', staff, active=False), 'not of the workspace': person('stranger@staff.example'),
              'blocked': person('blocked@staff.example', staff)}
    rows = {who: (user, Passkey().kept_for(user), None) for who, user in others.items()}
    rows['a key of a provider that is not allowed'] = (ann, Passkey(FOREIGN).kept_for(ann), None)
    rows['the same, without a kind on record'] = (ann, Passkey(FOREIGN).kept_for(ann, typed=False), None)
    rows['a key nobody has'] = (ann, Passkey(), None)
    unseen = Passkey(seen=False).kept_for(ann)
    rows['a key without the person checked'] = (ann, unseen, None)
    liar = Passkey().kept_for(ann)
    liar.key = ec.generate_private_key(ec.SECP256R1())
    rows['a wrong signature'] = (ann, liar, None)
    for case, (user, its, _) in rows.items():
        one, two = Tab().open().on(key=its), Tab().open().email().on(user.username, its)
        check(one.who() is None and one.code is None and one.keys == 1, f'{case}: refused on the passkey page {one.told()}')
        check(two.who() is None and two.code is None, f'{case}: refused with the name {two.told()}')
    off = Tab().open().on(key=rows['switched off'][1])
    check('ann' not in json.dumps(off.last) and 'off@' not in json.dumps(off.last), 'the refusal names nobody')

    # ---------- let in ----------
    tab = Tab().open()
    first = tab.last
    ask = first['device_challenges'][0]['challenge']
    check(tab.flows == [NEW] and first['component'] == 'ak-stage-authenticator-validate' and first['pending_user'] == '' and ask['allowCredentials'] == []
          and ask['userVerification'] == 'required' and ask['hints'] == ['hybrid'], f'the page asks for any passkey at once, the QR first, the person checked {ask.get("hints")}')
    tab.on(key=key)
    check(tab.who() == ann.username and tab.code and tab.state == 's' and tab.keys == 1, f'signed in without a name, back at the application {tab.told()}')
    event = Event.objects.filter(action='login').order_by('-created').first()
    check(event.context.get('auth_method') == 'auth_webauthn_pwl' and event.context['http_request']['path'].endswith(f'/{NEW}/'), 'the login event says: by passkey, in this flow')
    tab = Tab().open(state='mine').email()
    check(tab.last['component'] in ('xak-flow-redirect', 'ak-stage-identification'), '"Use email instead" opens the old flow')
    tab.on(ben.username, bens)
    check(tab.who() == ben.username and tab.code and tab.state == 'mine' and tab.flows == [NEW, NEW + '-email', OLD], f'and it comes back to where the person was going {tab.told()}')
    tab = Tab().open().email().on('nobody@staff.example', bens)
    check(tab.who() is None, f'a name nobody has: as before {tab.told()}')

    # ---------- again and again ----------
    tab, wrong = Tab().open(), Passkey()
    for _ in range(6):
        tab.on(key=wrong)
    check(tab.last['component'] == 'ak-stage-authenticator-validate' and tab.who() is None, 'six wrong keys: the page still asks')
    check(tab.on(key=key).who() == ann.username and tab.code, 'and the right one then opens')
    tab = Tab().open()
    tab.web.cookies.clear()                 # the sign-in service has forgotten the page: it stood open longer than a day
    tab.on(key=key)
    check(tab.last['component'] == 'ak-stage-authenticator-validate', f'a page the service has forgotten asks again {tab.told()}')
    check(tab.on(key=key).who() == ann.username and tab.code, 'and the next scan opens')

    # ---------- somebody's login is still held ----------
    held = Tab().open().on(key=key)
    held.open(state='2', max_age=600, anybody=1)
    check(held.code and held.keys == 1, 'a login of a moment ago passes without a question (max_age), as today')
    held.open(state='3', later=3600, max_age=600)
    ids = held.last['device_challenges'][0]['challenge']['allowCredentials']
    check(held.who() == ann.username and ids and held.on(key=bens).who() == ann.username and not held.code, 'asked again on purpose: only the same person')
    check(held.on(key=key).code and held.who() == ann.username, 'who signs in again')
    held.open(state='4', later=3600, max_age=600, anybody=1)
    check(held.last['device_challenges'][0]['challenge']['allowCredentials'] == [] and held.who() is None, 'nobody signed in at the ERP: the old login is over as soon as the page opens')
    check(held.on(key=bens).who() == ben.username and held.code and held.state == '4', f'and the next person signs in with one scan {held.told()}')
    held.go(held.address)
    check(held.who() == ben.username, 'the same address once more does not end the new login')
    old_tab = Tab().open(state='tab', anybody=1)
    flow, query = old_tab.flow, old_tab.query
    old_tab.on(key=key)
    old_tab.flow, old_tab.query = flow, query
    old_tab.step()
    check(old_tab.who() == ann.username, 'a second tab that loads its page again does not end it either')

    def moment(tab):
        return AuthorizationCode.objects.get(code=tab.code).auth_time
    for case, tab in (('nobody was signed in', Tab()), ('somebody signed in a moment ago', Tab().open().on(key=key))):
        since, tab.keys = timezone.now(), 0
        tab.open(state='guest', prompt='login').on(key=bens)
        check(tab.code and tab.keys == 1 and tab.who() == ben.username and moment(tab) >= since, f'prompt=login, {case}: one question, anybody\'s key, a new auth_time {tab.told()}')
    for case, tab in (('nobody was signed in', Tab()), ('somebody signed in a moment ago', Tab().open().on(key=key))):
        since, tab.keys = timezone.now(), 0
        tab.open(state='guest', prompt='login').email().on(ben.username, bens)
        check(tab.code and tab.keys == 1 and tab.who() == ben.username and moment(tab) >= since, f'prompt=login, {case}, with the name: one question, a new auth_time {tab.told()}')
    tab = Tab().open().on(key=key)
    tab.open(state='5', later=3600, max_age=600)
    tab.email().on(ben.username, bens)
    check(tab.who() == ben.username and tab.code, f'without anybody=1 another person gets in with the name {tab.told()}')

    # ---------- the phone app and the outside readers ----------
    phone = Tab(PHONE).open(state='app')
    phone.on()
    check(phone.last['component'] == 'ak-stage-identification' and phone.flows == [NEW, OLD], f'the phone app is asked for the name first, as before {phone.told()}')
    phone.on(ann.username)
    check(phone.last['device_challenges'][0]['challenge']['allowCredentials'] != [], 'then for one of this person\'s keys')
    check(phone.on(key=key).code and phone.state == 'app' and phone.who() == ann.username, 'and it comes back')
    tab = Tab().open(way='email')
    check(tab.on().last['component'] == 'ak-stage-identification' and tab.on(ben.username, bens).code, 'way=email: the name at once, without the passkey page')

    # ---------- where it may lead ----------
    for to in ('https://evil.example/', '//evil.example/', '/\\evil.example/', 'javascript:alert(1)'):
        tab = Tab()
        tab.flow, tab.query, tab.code = NEW, urlencode({'next': to}), None
        tab.step()
        tab.email().on(ann.username, key)
        check(tab.who() == ann.username and 'evil' not in getattr(tab, 'landed', '') and 'alert' not in getattr(tab, 'landed', ''), f'{to!r} leads nowhere {getattr(tab, "landed", "")!r}')

    # ---------- a change of the old flow ----------
    late = DenyStage.objects.create(name='page-late', deny_message='refused by the late rule')
    step = FlowStageBinding.objects.create(target=old, stage=late, order=27, evaluate_on_plan=False, re_evaluate_policies=True)
    rule('page-late', 'return True\n', step, False, True)
    check(any('its steps are not those' in line for line in module['check'](profile)), 'a new guard in the old flow: check says that the new one lacks it')
    module['apply'](profile, receipt)
    tab = Tab().open().on(key=key)
    check(module['check'](profile) == [] and tab.who() is None and tab.last.get('error_message') == 'refused by the late rule', 'apply takes it over')
    step.delete()
    module['apply'](profile, receipt)
    names_it = ExpressionPolicy.objects.create(name='page-names', expression=f'return "{OLD}" in ("{OLD}",)\n')
    check(module['check'](profile) != [], 'a rule that names only the old flow is told')
    names_it.delete()

    # ---------- the way back ----------
    brand.refresh_from_db()
    check('.ours { color: red; }' in brand.branding_custom_css and module['link'](module['checked'](profile)) in get_current_tenant().footer_links, 'style and link are there')
    module['switch_off'](profile)
    tab = Tab().open()
    check(tab.flows == [OLD] and tab.on(ann.username, key).code, 'switched off: the old page, at once')
    module['switch_on'](profile)
    module['rollback'](receipt)
    brand.refresh_from_db()
    provider.refresh_from_db()
    left = [str(row) for m in (Flow, Stage, ExpressionPolicy) for row in m.objects.all() if str(getattr(row, 'slug', None) or row.name).startswith(NEW)]
    check(left == [] and brand.flow_authentication.slug == provider.authentication_flow.slug == OLD and brand.branding_custom_css.strip() == before['css']
          and list(get_current_tenant().footer_links or []) == before['links'], f'the way back leaves nothing {left}')
    check(Tab().open().on(ann.username, key).code, 'and the old sign-in works')


try:
    everything()
finally:
    for event in Event.objects.filter(action='policy_exception'):
        print('policy error:', str(event.context.get('exception') or event.context.get('message'))[:600])
        failed.append('policy error')
print('NATIVE_OK' if not failed else 'NATIVE_FAILED', len(passed), len(failed))
