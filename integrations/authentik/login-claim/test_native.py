"""The claims of a sign-in on a REAL authentik of the release we run (P198, P236). Only on a throwaway one: it makes accounts and flows.

    OUTSIDE_READER_THROWAWAY=yes ak shell -c "exec(open('/login-claim/test_native.py').read())"

A person signs in with a passkey made in software, through authentik's own flow executor, authorization page and token endpoint; what
is read is the ID token the ERP would get. Asked here because nothing else shows it: which passkey it was, that `prompt=login` asks
for the passkey although a login is still held, and that `auth_time` then is the new one. `.github/workflows/full-rights-real.yml`
runs it with the pinned image. The software passkey and the steps come from ../outside-reader/test_native.py.
Written with AI assistance (Claude).
"""
import re as _re
from pathlib import Path as _Path

SHARED = _Path('/outside-reader/test_native.py').read_text().split('\ndef everything():')[0]
exec(compile(SHARED, '/outside-reader/test_native.py', 'exec'))
import jwt  # noqa: E402

claims_tool = {'__name__': 'login_claim'}
exec(compile(_Path('/login-claim/login_claim.py').read_text(), 'login_claim.py', 'exec'), claims_tool)
BACK = 'https://x.example.com/back'


def token_of(client, name, key, **more):
    """The claims of the ID token after a sign-in to the ERP; None when it did not come to one."""
    url = '/application/o/authorize/?' + urlencode({'client_id': 'claims-erp', 'response_type': 'code', 'scope': 'openid', 'redirect_uri': BACK, 'state': 's', **more})
    for _ in range(5):
        to = client.get(url).headers.get('Location', '')
        if '/if/flow/' in to:
            flow, _, query = to.split('/if/flow/')[1].partition('/')
            said, _ = walk(client, flow, name, key, query=query.lstrip('?'))
            to = said.get('to') or ''
        code = _re.search(r'[?&]code=([^&]+)', to)
        if code:
            provider = OAuth2Provider.objects.get(name='claims-erp')
            answer = client.post('/application/o/token/', {'grant_type': 'authorization_code', 'code': code.group(1), 'redirect_uri': BACK,
                                                           'client_id': provider.client_id, 'client_secret': provider.client_secret})
            return jwt.decode(answer.json()['id_token'], options={'verify_signature': False})
        if '/application/o/authorize/' not in to and to != '/':
            print('stopped at', to.partition('?')[0], told(said) if '/if/flow/' in to or not to else '')
            return None
    return None


def claims_native():
    WebAuthnDeviceType.objects.get_or_create(aaguid=GOOGLE, defaults={'description': 'test'})
    ann = person('claims-ann@staff.example')
    flow = Flow.objects.create(slug='claims-signin', name='claims-signin', title='x', designation='authentication')
    use = AuthenticatorValidateStage.objects.create(name='claims-use', device_classes=['webauthn'], not_configured_action='deny')
    for order, stage in ((10, IdentificationStage.objects.create(name='claims-ask', user_fields=['username'])), (20, use),
                         (100, UserLoginStage.objects.create(name='claims-login'))):
        FlowStageBinding.objects.create(target=flow, stage=stage, order=order)
    onward = Flow.objects.create(slug='claims-onward', name='claims-onward', title='x', designation='authorization')
    provider = OAuth2Provider.objects.create(name='claims-erp', client_id='claims-erp', grant_types=['authorization_code'], authorization_flow=onward,
                                             authentication_flow=flow, redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, BACK)])
    Application.objects.create(slug='claims-erp', name='claims-erp', provider=provider)
    profile = {'expect_base_url': BASE, 'providers': ['claims-erp'], 'login_flows': ['claims-signin']}
    receipt = Path(tempfile.mkdtemp()) / 'receipt.json'
    claims_tool['apply'](profile, receipt)
    check(claims_tool['check'](profile) == [], 'the mapping is there')

    first, second = Passkey(GOOGLE), Passkey(GOOGLE)
    device = first.kept_for(ann)
    print_of = lambda key: hashlib.sha256(('unformat-passkey-v1:' + b64(key.id)).encode()).hexdigest()
    browser = Client()
    got = token_of(browser, ann.username, first) or {}
    check(got.get('unformat_login') == 'passkey', f'a passkey sign-in says so {sorted(got)}')
    check(got.get('unformat_passkey') == print_of(first), 'and which passkey it was')
    check(got.get('unformat_session') == str(row_of(browser).uuid) and type(got.get('auth_time')) is int, 'the session and its time are in it')
    check('unformat_gate' not in got, 'no gate without its address')

    from authentik.events.signals import get_login_event
    address = str(get_login_event(row_of(browser)).client_ip)
    claims_tool['apply']({**profile, 'gate_addresses': [address]}, receipt)
    time.sleep(2)
    again = token_of(browser, None, None) or {}
    check(again.get('unformat_gate') is True, 'with the address of the gate the claim comes')
    check((again.get('auth_time'), again.get('unformat_passkey')) == (got.get('auth_time'), got.get('unformat_passkey')),
          'a login that is still held gives the old time: this is what Guest must not take')

    asked = int(time.time())
    check(token_of(browser, None, None, prompt='login') is None, 'prompt=login does not go on with the login that is held')
    time.sleep(1)
    anew = token_of(browser, ann.username, first, prompt='login') or {}
    check(type(anew.get('auth_time')) is int and anew['auth_time'] >= asked, f'with the passkey again it does, and the time is new {anew.get("auth_time", 0) - asked}')
    check(anew.get('unformat_passkey') == print_of(first) and anew.get('unformat_gate') is True, 'the same passkey, the same gate')

    device.delete()
    second.kept_for(ann)
    other = token_of(Client(), ann.username, second) or {}
    check(other.get('unformat_passkey') == print_of(second) != print_of(first), 'another passkey of the same person is another one')
    claims_tool['rollback'](receipt)
    check(not ScopeMapping.objects.filter(name=claims_tool['MAPPING']).exists(), 'the way back leaves nothing')


claims_native()
print('NATIVE_OK' if not failed else 'NATIVE_FAILED', len(passed), len(failed))
