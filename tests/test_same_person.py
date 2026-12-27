"""The second check of who is signed in (P198): the real `portal.same_person` and `portal.sso` on the fake site of
`test_presence_gates`, and every route of the proxy to the business system read from its files.

These checks fail if a route lets a browser send the sign-in service's name itself; if two accounts with one e-mail address
count as one person; if the same account, an unlock, a missing name, an open page or a program with its own token looks like a
difference; if an administrator acting as somebody else is not seen; if `watch` ends a session or reports more than once a
day or names a page; if `on` ends more than a few sessions in an hour, or ends one where only the set-up differs; or if an error
stops anybody. Written with AI assistance (Claude).
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

from erpnext_drive_integrations.custom_hr import app_settings, ownership  # noqa: E402
from erpnext_drive_integrations.portal import same_person, sso  # noqa: E402

fake, Bag = gates.fake, gates.Bag
ROOT = Path(__file__).resolve().parents[1]
MINE, THEIRS = 'a' * 64, 'b' * 64


class Redirected(Exception):
    pass


class Case(gates.Site):
    def setUp(self):
        super().setUp()
        self.how, self.jobs, self.jar = 'watch', [], {}
        kept = {}
        cache = types.SimpleNamespace(get_value=kept.get, delete_value=lambda key: kept.pop(key, None),
                                      set_value=lambda key, value, expires_in_sec=None: kept.update({key: value}))
        self.kept = kept
        for patch in (mock.patch.object(app_settings, 'value', side_effect=lambda key: {same_person.SETTING: self.how}.get(key, 'no')),
                      mock.patch.object(fake, 'cache', cache), mock.patch.object(sso, 'cookie', side_effect=lambda name, value, **k: self.jar.update({name: value})),
                      mock.patch.object(sso, 'redirect', side_effect=lambda url: (_ for _ in ()).throw(Redirected(url))),
                      mock.patch.object(fake, 'enqueue', side_effect=lambda method, **kw: self.jobs.append((method, kw)))):
            patch.start()
            self.addCleanup(patch.stop)

    def signed_in(self, user='pm@x', sub=MINE, name='pm', sid='s', **claims):
        fake.session = Bag(user=user, sid=sid)
        fake.flags.cloud_oidc_claims = {'sid': 'oidc-' + sid, 'sub': sub, 'preferred_username': name, **claims}
        fake.local.request = fake.request = types.SimpleNamespace(path='/x', method='GET', headers={}, cookies={})
        sso.on_session_creation(types.SimpleNamespace(user=user))
        fake.flags.cloud_oidc_claims = None
        self.jobs.clear()

    def callback(self, user='pm@x', **claims):
        """The sign-in service's answer comes back; "stored" says whether anything of the person was looked up or made."""
        self.stored = []
        claims = {'sid': 'x', 'sub': MINE, 'cloud_approved': True, **claims}
        web = types.SimpleNamespace(access_token_response=types.SimpleNamespace(text='{"id_token": "x"}'), get=lambda *a, **k: types.SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: {'email': user, 'sub': MINE}))
        fake.local.request = fake.request = types.SimpleNamespace(path='/api/method/' + sso.__name__ + '.callback', method='GET', headers={}, cookies={})
        fake.local.response, fake.local.headers = {}, {}
        with mock.patch.object(sso, 'is_callback', return_value=True), mock.patch.object(sso, 'consume_oauth_state', return_value='/x'), \
                mock.patch.object(sso, 'decode_token', return_value=claims), mock.patch.object(sso, 'get_oauth2_flow', return_value=types.SimpleNamespace(get_auth_session=lambda **_: web)), \
                mock.patch.object(sso, 'get_oauth2_providers', return_value={'authentik': {'api_endpoint': 'x'}}), \
                mock.patch.object(sso, 'ensure_app_user', side_effect=lambda *a: self.stored.append('user')), \
                mock.patch.object(sso, 'complete_signin', side_effect=lambda *a: self.stored.append('session')):
            sso.callback('code', 'state')

    def ask(self, uid=MINE, name='pm', path='/desk/x', **headers):
        """One request as the business system gets it from the proxy. True: it went through."""
        fake.local.request = fake.request = types.SimpleNamespace(path=path, method='GET', headers={}, cookies={})
        fake.local.headers = {k: v for k, v in {'X-Authentik-Uid': uid, 'X-Authentik-Username': name, **headers}.items() if v is not None}
        fake.form_dict = Bag()
        fake.local.login_manager = types.SimpleNamespace(logout=lambda: setattr(fake, 'session', Bag(user='Guest')))
        try:
            sso.before_request()
        except (Redirected, fake.AuthenticationError) as end:
            return str(end)
        return True

    def codes(self):
        return [kw['code'] for _, kw in self.jobs]


class WhatDiffers(Case):
    def test_the_same_account_never_differs(self):
        self.signed_in()
        for uid, name in ((MINE, 'pm'), (MINE, 'renamed'), (None, None), ('', '')):
            self.assertTrue(self.ask(uid, name) is True)
        self.assertEqual(self.jobs, [])

    def test_an_unlock_by_the_same_account_is_no_difference(self):
        """The lock's own browser signs in at the sign-in service; the gateway goes on saying the same account."""
        self.how = 'on'
        self.signed_in(unformat_session='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa')
        self.assertIs(self.ask(), True)
        self.assertEqual(self.jobs, [])

    def test_two_accounts_with_one_address_are_two(self):
        self.signed_in(user='shared@x')
        self.assertIs(self.ask(THEIRS, 'other', **{'X-Authentik-Email': 'shared@x'}), True, 'watch: nothing ends')
        self.assertEqual(self.jobs, [(same_person.JOB, {'queue': 'short', 'enqueue_after_commit': False, 'user': 'shared@x', 'code': 'other_account'})])

    def test_a_session_without_a_number_is_compared_by_its_sign_in_name(self):
        for sub, kept, says, code in (('', 'pm', 'other', ['other_account']), ('', 'pm', 'PM', []), ('', '', 'other', []), (MINE, '', 'other', ['old_session'])):
            self.signed_in(sub=sub, name=kept, sid=f'{sub}{kept}{says}')
            self.kept.clear()
            self.ask(THEIRS, says)
            self.assertEqual(self.codes(), code, (sub, kept, says))

    def test_an_administrator_acting_as_somebody_else(self):
        self.signed_in(unformat_acting=True)
        self.ask(None, None)
        self.assertEqual(self.codes(), ['acting'], 'also where no name came')
        self.signed_in(sid='2', unformat_acting='yes')
        self.kept.clear()
        self.ask()
        self.assertEqual(self.codes(), [], 'only a literal true')

    def test_where_nobody_asked_the_sign_in_service_nothing_is_compared(self):
        self.signed_in()
        for path in ('/signed-in', '/mail-signed-in', '/assets/x.js', '/api/method/erpnext_drive_integrations.portal.sso.session_status'):
            self.ask(THEIRS, 'other', path=path)
        self.assertEqual(self.jobs, [])
        fake.session = Bag(user='Guest', sid='Guest')
        self.ask(THEIRS, 'other', Authorization='Bearer real')
        self.assertEqual(self.jobs, [], 'a program with only its token has no browser session to compare')

    def test_a_header_beside_the_cookie_hides_nothing(self):
        """Frappe v16.63.1 goes on with the cookie's person for an unknown token and for a header that is none."""
        self.how = 'on'
        for junk in ('Bearer junk', 'junk', 'Basic x', 'token x', ''):
            self.signed_in(sid='j' + junk)
            self.assertEqual(self.ask(THEIRS, 'other', Authorization=junk), sso.FINISH, junk)


class Acting(Case):
    def test_it_is_reported_at_the_sign_in_whatever_the_mode_and_refused_when_on(self):
        for how in ('off', 'watch', 'on'):
            self.how = how
            self.kept.clear(), self.jobs.clear()
            if how == 'on':
                with self.assertRaises(fake.AuthenticationError):
                    self.callback(unformat_acting=True)
                self.assertEqual((self.stored, fake.local.response['code']), ([], 'acting'), 'before anything is stored')
            else:
                self.callback(unformat_acting=True)
                self.assertEqual(self.stored, ['user', 'session'])
            self.assertEqual(self.codes(), ['acting'], how)
        self.jobs.clear()
        self.callback()
        self.assertEqual((self.jobs, self.stored), ([], ['user', 'session']))

    def test_neither_a_cache_nor_a_queue_that_is_down_hides_it(self):
        self.how = 'on'
        with mock.patch.object(same_person, '_once', side_effect=OSError), self.assertRaises(fake.AuthenticationError):
            self.callback(unformat_acting=True)
        self.assertEqual(self.codes(), ['acting'])
        with mock.patch.object(fake, 'enqueue', side_effect=OSError), mock.patch.object(fake, 'log_error') as logged, self.assertRaises(fake.AuthenticationError):
            self.callback('hr@x', unformat_acting=True)
        self.assertIn('hr@x', logged.call_args.kwargs['message'])

    def test_one_from_before_the_switch_ends_and_no_limit_spares_it(self):
        for number in range(8):
            self.how = 'watch'
            self.signed_in(user=f'p{number}@x', sid=str(number), unformat_acting=True)
            self.how = 'on'
            self.assertEqual(self.ask(None, None), sso.FINISH)

    def test_the_owner_hears_it_also_when_it_was_the_owner(self):
        for told, more in ((1, ''), (0, ', owner_not_told')):
            with mock.patch.object(ownership, 'users', return_value=['owner@x']), mock.patch.object(ownership, 'tell', return_value=told) as tell, \
                    mock.patch.object(app_settings, 'alert') as inbox:
                same_person.report('owner@x', 'acting')
                self.assertEqual((tell.call_args.args[0], tell.call_args.kwargs), (['owner@x'], {'said': 'signin_owner@x: acting'}))
                self.assertEqual(inbox.call_args.args[2], 'owner@x: acting' + more)
                same_person.report('owner@x', 'other_account')
                self.assertEqual(tell.call_count, 1)
                self.assertNotEqual(*[call.args[0] for call in inbox.call_args_list], 'one line does not overwrite the other')


class TheModes(Case):
    def test_one_difference_does_not_hide_another(self):
        self.signed_in()
        self.ask(THEIRS, 'other')
        self.signed_in(sid='2', unformat_acting=True)
        self.ask()
        self.assertEqual(self.codes(), ['acting'])

    def test_one_person_does_not_use_up_the_limit(self):
        self.how = 'on'
        for number in range(12):
            self.signed_in(sid=f'same{number}')
            self.assertEqual(self.ask(THEIRS, 'other'), sso.FINISH, number)
        said = []
        for number in range(7):
            self.signed_in(user=f'p{number}@x', sid=str(number), name=f'p{number}')
            self.ask(THEIRS, 'other')
            said += self.codes()
        self.assertEqual(said.count('limit_reached'), 1, 'the administrators hear it, once an hour')

    def test_the_setting(self):
        setting = app_settings.BY_KEY[same_person.SETTING]
        self.assertEqual((setting.default, setting.choices, setting.owner_only, setting.phone), ('watch', ('off', 'watch', 'on'), True, False))

    def test_watch_reports_once_a_day_without_the_page(self):
        self.signed_in()
        for path in ('/desk/secret-page', '/desk/other'):
            self.assertIs(self.ask(THEIRS, 'other', path=path), True)
        (_, said), = self.jobs
        self.assertNotIn('secret', str(said))
        with mock.patch.object(app_settings, 'alert') as inbox:
            same_person.report(said['user'], said['code'])
        self.assertEqual(inbox.call_args.args[1:], ('signin_person_differs', 'pm@x: other_account'))

    def test_off_does_nothing(self):
        self.how = 'off'
        self.signed_in()
        self.ask(THEIRS, 'other')
        self.assertEqual(self.jobs, [])

    def test_on_ends_the_session_and_the_gateways_too(self):
        self.how = 'on'
        self.signed_in()
        self.assertEqual(self.ask(THEIRS, 'other'), sso.FINISH, 'or the same two names would meet again')
        self.assertEqual((fake.session.user, self.jar[sso.PENDING_COOKIE]), ('Guest', '1'))
        self.signed_in(sid='call')
        self.assertIn('ended', self.ask(THEIRS, 'other', path='/api/method/x'))
        self.signed_in(sid='again', sub=THEIRS, name='other')
        self.assertIs(self.ask(THEIRS, 'other'), True)

    def test_on_never_ends_what_only_the_set_up_tells_apart(self):
        self.how = 'on'
        self.signed_in()
        self.assertIs(self.ask(THEIRS, 'pm'), True)
        self.signed_in(user='hr@x', name='hr', sid='2')
        self.assertIs(self.ask(THEIRS, 'hr'), True)
        self.assertEqual(self.codes(), [], 'one line for everybody, not one for each')
        self.signed_in(sid='old', name='')
        self.assertIs(self.ask(THEIRS, 'other'), True, 'a session from before this check: reported, not ended')

    def test_on_never_signs_everybody_out(self):
        self.how = 'on'
        ended = 0
        for number in range(12):
            self.signed_in(user=f'p{number}@x', sid=str(number), name=f'p{number}')
            ended += self.ask(THEIRS, 'other') is not True
        self.assertEqual(ended, same_person.ENDS_AN_HOUR)

    def test_an_error_stops_nobody(self):
        self.how = 'on'
        self.signed_in()
        for broken in ('mode', 'difference', '_once', '_may_end'):
            with mock.patch.object(same_person, broken, side_effect=RuntimeError):
                self.assertIs(self.ask(THEIRS, 'other'), True, broken)


class TheRoutes(unittest.TestCase):
    """Every route to the business system asks the sign-in service, or removes the names a browser may have sent."""
    NAMES = {'x-authentik-uid', 'x-authentik-username'}

    def look(self, routers, wares, backend):
        seen = 0
        for name, route in routers.items():
            if not backend(route['service']):
                continue
            used = [wares.get(m.partition('@')[0], {}) for m in route.get('middlewares', [])]
            asks = any(self.NAMES <= {h.lower() for h in (w.get('forwardAuth') or {}).get('authResponseHeaders') or []} for w in used)
            clean = any(self.NAMES <= {h.lower() for h, v in ((w.get('headers') or {}).get('customRequestHeaders') or {}).items() if v == ''} for w in used)
            leaves = any('redirectScheme' in w or (w.get('ipAllowList') or {}).get('sourceRange') == ['127.0.0.1/32'] for w in used)    # or refused
            self.assertTrue(asks or clean or leaves, name)
            seen += 1
        return seen

    def test_production(self):
        routers, wares = {}, {}
        for path in sorted((ROOT / 'deployment/config/proxy').glob('*.y*ml')):
            http = (yaml.safe_load(path.read_text(encoding='utf-8')) or {}).get('http') or {}
            routers.update({f'{path.name}:{k}': v for k, v in (http.get('routers') or {}).items()})
            wares.update(http.get('middlewares') or {})
        self.assertGreater(self.look(routers, wares, lambda service: service.partition('@')[0] == 'public-erp'), 30)

    def test_a_site_from_the_templates(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        import prepare_ingress
        hosts = {name: f'{name}.example.test' for name in ('erp', 'drive', 'office', 'mail', 'dms', 'sso', 'respond')}
        http = prepare_ingress.prepare(ROOT, {'hosts': hosts})['http']
        self.assertGreater(self.look(http['routers'], http['middlewares'], lambda service: service == 'workspace-erp'), 25)


if __name__ == '__main__':
    unittest.main()
