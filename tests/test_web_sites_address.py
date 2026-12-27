"""Asking for a website with its full address, also from a thin client, and the name over the outside window (P374, P198; owner,
27 December 2026; CONTRACT.md, section 16): what is taken, what is kept and for how long, and that the address stands nowhere else.
Frappe is the small fake of test_web_sites_requests.py. Written with AI assistance (Claude)."""
import json
import re
import sys
import types
import unittest
from unittest import mock

from tests import test_web_sites_requests as shared
from tests.test_web_sites_requests import APP, LOG, REQUEST, ROOT, YES, W

MARK = 'marker7'
URL = f'https://shop.example/{MARK}-path?q={MARK}-query'
FROM = f'https://tax.example/{MARK}-from?t={MARK}-token'
DAY = 86400
SESSION = 'Thin Client Session'


class Addresses(unittest.TestCase):
    def test_what_is_taken(self):
        for text, want in (('https://shop.example', ('https://shop.example', 'shop.example')), ('HTTP://Shop.Example./a?b=c#d', ('HTTP://Shop.Example./a?b=c', 'shop.example')),
                           ('https://shop.example:443/x', ('https://shop.example:443/x', 'shop.example')), ('http://shop.example:80', ('http://shop.example:80', 'shop.example')),
                           (' https://shop.example/a?b="<i>" ', ('https://shop.example/a?b=%22%3Ci%3E%22', 'shop.example')), ('https://shop.example/?u=me@x.example', ('https://shop.example/?u=me@x.example', 'shop.example')),
                           ('https://shop.example/' + 'a' * 1979, ('https://shop.example/' + 'a' * 1979, 'shop.example'))):
            self.assertEqual(W.parse_url(text), want)
        for text in ('shop.example', 'ftp://shop.example', 'javascript:alert(1)', 'https:shop.example', 'https://user@shop.example', 'https://u:p@shop.example/', 'https://shop.example:8443/', 'https://shop.example:80',
                     'https://10.0.0.1/', 'https://[::1]/', 'https://localhost/', 'https://a.local/', 'https://shop.example/a b', 'https://shop.example\\@x.example', 'https://shop.example/\u202ea', 'https://shop.example/\n',
                     'https://shop.example/' + 'a' * 1980, '', None, 5, ['https://shop.example']):
            if text == 'https://shop.example/\n':
                self.assertEqual(W.parse_url(text)[1], 'shop.example', 'only at the end: cut off')
                continue
            with self.assertRaises(W.Invalid, msg=repr(text)):
                W.parse_url(text)

    def test_the_host_comes_from_the_address(self):
        self.assertEqual(W.asked_address(URL, None), (URL, 'shop.example'))
        self.assertEqual(W.asked_address(URL, 'SHOP.example.'), (URL, 'shop.example'))
        self.assertEqual(W.asked_address(None, 'shop.example'), ('', 'shop.example'))
        for url, host in ((URL, 'www.shop.example'), (URL, 'other.example'), (URL, '%%'), ('x', 'shop.example'), (5, 'shop.example'), ('', '')):
            with self.assertRaises(W.Invalid):
                W.asked_address(url, host)

    def test_the_page_before_and_words_without_addresses(self):
        self.assertEqual(W.page_before(FROM), f'https://tax.example/{MARK}-from')
        for bad in (None, '', 'about:blank', 'https://10.0.0.1/x', 7):
            self.assertEqual(W.page_before(bad), '')
        for text, want in ((f'See {URL} please', 'See shop.example please'), (f'shop.example/{MARK}', 'shop.example'), (f'https://me:{MARK}@shop.example/x', 'shop.example'),
                           ('For the order', 'For the order'), ('Is it OK? At 10:30, R&D; 50% of it.', 'Is it OK? At 10:30, R&D; 50% of it.'), ('and / or', 'and / or'),
                           (f'https://me:{MARK}@shop.example', 'shop.example'), (f'me:{MARK}@shop.example', 'shop.example'), (f'(https://shop.example/{MARK})', 'shop.example'),
                           (f'http://intranet/{MARK}', 'intranet'), (f'intranet/{MARK}', 'intranet…'), (f'//shop.example/{MARK}', 'shop.example'), (f'/{MARK}', '…'), (f'?q={MARK}', '…'),
                           (f'token={MARK}', 'token…'), (f'https%3A%2F%2Fshop.example%2F{MARK}', 'shop.example'), (f'https%253A%252F%252Fshop.example%252F{MARK}', 'shop.example'),
                           (f'shop.example%2F{MARK}', 'shop.example'), (f'a%20{MARK}', 'a…'), (f'https:\\\\shop.example\\{MARK}', 'shop.example'), (f'https://me:{MARK}', 'me'),
                           (f'https：／／shop.example／{MARK}', 'shop.example'), (f'https://a.example/{MARK},https://b.example/{MARK}', 'a.example'), ('GST/TDS', 'GST…')):
            self.assertEqual(W.hosts_only(text), want, text)
            self.assertNotIn(MARK, W.hosts_only(text))


class Calls(shared.Site):
    """Each call as Frappe makes it: its fields stand in `form_dict` too, and every error kept holds them."""

    def setUp(self):
        super().setUp()
        self.fake, self.frappe = shared.FAKE, sys.modules['frappe']
        self.fake.tables[SESSION] = {}
        self.fake.enabled = {'ravi@example.com': 1, 'gone@example.com': 0}
        password = types.ModuleType('frappe.utils.password')
        password.get_encryption_key = lambda: 'k' * 44
        patch = mock.patch.dict(sys.modules, {'frappe.utils.password': password})
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, what, user='ravi@example.com', **fields):
        self.frappe.local.response.clear()
        self.frappe.local.form_dict.clear()
        self.frappe.local.form_dict.update(fields)
        try:
            return self.as_user(user, getattr(self.api, what), **fields)
        finally:
            self.frappe.local.form_dict.clear()

    def ticket(self, user='ravi@example.com', profile='work', age=60, session=None):
        """The ticket of a session that is open, unless `session` says otherwise."""
        self.fake.tables[SESSION]['a1' * 16] = {'name': 'a1' * 16, 'user': user, 'status': 'open', **(session or {})}
        rules = self.api.rules
        return rules.make_ticket(self.api.sessions._key(), 'a1' * 16, user, profile, 'tc-1', 'UTC', int(self.now) - age)

    def stored(self):
        return list(self.fake.tables[REQUEST].values())

    def test_what_a_request_keeps(self):
        self.assertEqual(self.call('ask', url=URL, client='windows'), {'ok': False, 'error': 'no_reason'})
        self.assertEqual(self.stored(), [], 'only a request is kept')
        self.assertEqual(self.call('ask', url=URL, from_url=FROM, client='windows', reason='For the order'), {'ok': True, 'state': 'sent'})
        [row] = self.stored()
        self.assertEqual((row['host'], row['url'], row['from_url'], row['client']), ('shop.example', URL, f'https://tax.example/{MARK}-from', 'windows'))
        [asked] = self.api.requests()['requests']
        self.assertEqual({k: asked[k] for k in ('url', 'from_url', 'client', 'person')}, {'url': URL, 'from_url': f'https://tax.example/{MARK}-from', 'client': 'windows', 'person': 'Ravi'})
        self.assertEqual(self.call('ask', url=URL, host='other.example', reason='x'), {'ok': False, 'error': 'not_address'})
        self.assertEqual(self.call('ask', url='https://www.dropbox.com/x', host='shop.example', reason='x')['error'], 'not_address')
        self.assertEqual(self.call('ask', url='https://www.dropbox.com/x', reason='x')['state'], 'never', 'the address decides')

    def test_a_host_alone_still_works(self):
        self.assertEqual(self.call('ask', host='shop.example', reason='For the order', client='<b>')['state'], 'sent')
        [row] = self.stored()
        self.assertEqual((row['url'], row['from_url'], row['client']), ('', '', ''))

    def test_our_own_addresses_cannot_be_asked_for(self):
        self.fake.conf.update(host_name='https://erp.example.com', cloud_chat_web_url='https://talk.partner.example/', hov_respond_host='forms.second.example',
                              hov_respond_url='https://reply.second.example', cloud_test_identity_origin='https://id.third.example', cloud_private_network={'base_url': 'https://vpn.fourth.example'},
                              cloud_signup_authentik={'url': 'http://100.64.0.5:9000', 'token': 'x'})
        self.assertEqual(self.api._own_host(), 'erp.example.com')
        hosts = {re.sub(r'^https://|/$', '', a) for a in self.api.OUR_SITES} | {'example.com', 'new.example.com', 'x.drive.example.com', 'talk.partner.example', 'forms.second.example', 'reply.second.example',
                                                                               'id.third.example', 'vpn.fourth.example', 'a.vpn.fourth.example'}
        self.assertGreater(len(hosts), 15)
        for host in sorted(hosts):
            for url in (f'https://{host}', f'https://{host}:443/f/x?y=1', f'HTTPS://{host.upper()}/', f'https://{host}./', f'https://{host.upper()}.:443/', f'http://{host}/', f'https://{host}:8443/'):
                for name, fields in (('ask', {}), ('ask_from_pc', {'user': 'Guest', 'ticket': self.ticket()})):
                    self.assertEqual(self.call(name, url=url, reason='x', **fields), {'ok': False, 'error': 'not_address'}, (name, url))
            self.assertEqual(self.call('ask', host=host.upper() + '.', reason='x'), {'ok': False, 'error': 'not_address'}, host)
        self.assertEqual((self.stored(), self.fake.errors), ([], []))
        for other in ('https://notexample.com/', 'https://partner.example/', 'https://mytalk.partner.example/'):
            self.assertEqual(self.call('ask', url=other, reason='x')['state'], 'sent', other)

    def test_from_a_thin_client(self):
        self.assertEqual(self.call('ask_from_pc', user='Guest', ticket=self.ticket(), url=URL), {'ok': False, 'error': 'no_reason'})
        self.assertEqual(self.call('ask_from_pc', user='Guest', ticket=self.ticket(), url=URL, from_url=FROM, reason='For the order', client='windows'), {'ok': True, 'state': 'sent'})
        [row] = self.stored()
        self.assertEqual((row['user'], row['client'], row['url']), ('ravi@example.com', 'thin', URL), "the ticket's person; the client is not the caller's word")
        [line] = self.fake.tables[LOG].values()
        self.assertEqual((line['user'], line['action']), ('ravi@example.com', 'asked'))
        self.assertEqual([a['title'] for a in self.fake.alerts.values()], ['Ravi asks for shop.example.'])
        self.assertEqual(self.call('ask', url=URL, reason='x')['state'], 'waiting', 'the same person at the Desk')
        self.assertEqual(self.as_user('ravi@example.com', self.api.answers), {'answers': []})

    def test_a_ticket_that_is_not_taken(self):
        for ticket, code in (('x', 'tc_bad_ticket'), (None, 'tc_bad_ticket'), (self.ticket(age=3600 * 24 * 30), 'tc_old_ticket'), (self.ticket(profile='personal'), 'ws_not_work'),
                             (self.ticket(user='gone@example.com'), 'tc_bad_ticket'), (self.ticket(user='nobody@example.com'), 'tc_bad_ticket'), (self.ticket(user='Guest'), 'tc_bad_ticket')):
            for user in ('gone@example.com', 'nobody@example.com', 'Guest'):
                if ticket == self.ticket(user=user):          # its own session is open
                    break
            for name in ('ask_from_pc', 'mark_for_pc'):
                got = self.call(name, user='Guest', ticket=ticket, url=URL, reason='x')
                self.assertFalse(got['ok'])
                self.assertEqual(self.frappe.local.response, {'http_status_code': 403})
                self.assertEqual(got['error'], code)
        self.assertEqual(self.stored(), [])

    def test_a_ticket_ends_with_its_session(self):
        """Copied from a thin client it would ask, and get the name, for hours after the sign-out."""
        def refused():
            for name in ('ask_from_pc', 'mark_for_pc', 'blocked'):
                got = self.call(name, user='Guest', ticket=ticket, url=URL, reason='x', items=[{'site': 'tax', 'host': 'new.example', 'count': 1}])
                self.assertEqual((got['ok'], got['error'], self.frappe.local.response), (False, 'tc_session_ended', {'http_status_code': 403}), name)
        self.add()
        for session in ({'status': 'ended', 'end_reason': 'sign-out'}, {'status': 'ended', 'end_reason': 'unknown', 'closed_by_server': 1}, {'user': 'ann@example.com'}):
            ticket = self.ticket(session=session)
            refused()
        self.fake.tables[SESSION].clear()          # not known here: the thin client's next word writes it again
        refused()
        self.assertEqual((self.stored(), self.fake.single['addresses']), ([], []))
        ticket = self.ticket()
        self.assertEqual(self.call('blocked', user='Guest', ticket=ticket, items=[{'site': 'tax', 'host': 'new.example', 'count': 1}]), {'ok': True, 'new': 1})
        self.assertEqual(self.call('ask_from_pc', user='Guest', ticket=ticket, url=URL, reason='x')['state'], 'sent')

    def test_an_error_while_the_ticket_is_read_keeps_nothing_of_it(self):
        ticket = self.ticket()
        for where, broken in ((self.api.sessions, '_load'), (self.api, '_body'), (self.api.sessions, '_key')):
            with mock.patch.object(where, broken, mock.Mock(side_effect=RuntimeError(f'lost: {URL}'))):
                for name in ('ask_from_pc', 'mark_for_pc', 'blocked'):
                    self.assertEqual(self.call(name, user='Guest', ticket=ticket, url=URL, from_url=FROM, reason=MARK), {'ok': False, 'error': 'failed'}, (broken, name))
                    self.assertEqual(self.frappe.local.response, {'http_status_code': 500})
        self.assertEqual(len(self.fake.errors), 9)
        self.assertNotIn(ticket, json.dumps(self.fake.errors))
        self.assertNotIn(MARK, json.dumps(self.fake.errors))

    def test_the_thin_client_calls_are_limited_as_blocked_is(self):
        code = (ROOT / APP / 'thinclient_sessions/web_sites_api.py').read_text(encoding='utf-8')
        for name in ('blocked', 'ask_from_pc', 'mark_for_pc'):
            self.assertIn(f"@frappe.whitelist(allow_guest=True, methods=['POST'])\n@_limited\ndef {name}(", code)

    def test_the_name_over_the_outside_window(self):
        web_app = types.ModuleType(APP + '.portal.web_app')
        web_app.person_on_screen = lambda user, name, here: f'{name}/{user}' if here is False else 'the wrong sign-in'
        web_app.name_for_desk = lambda name: {'name': name, 'strength': 2, 'now': 5}
        import erpnext_drive_integrations.portal as portal
        with mock.patch.dict(sys.modules, {web_app.__name__: web_app}), mock.patch.object(portal, 'web_app', web_app, create=True):
            self.assertEqual(self.call('mark_for_pc', user='Guest', ticket=self.ticket(), name='Priya', user_id='ann@example.com'), {'ok': True, 'name': 'Ravi/ravi@example.com', 'strength': 2, 'now': 5})
            web_app.name_for_desk = lambda name: None
            self.assertEqual(self.call('mark_for_pc', user='Guest', ticket=self.ticket()), {'ok': True, 'name': None})
        self.assertEqual((self.fake.tables[LOG], self.fake.errors), ({}, []))

    def nowhere_else(self, *more):
        kept = json.dumps([self.fake.tables[LOG], self.fake.alerts, self.fake.errors, self.fake.versions, more], default=str)
        self.assertNotIn(MARK, kept)
        return kept

    def test_the_address_stands_nowhere_else(self):
        why = f'I need {URL}'
        self.assertEqual(self.call('ask', url=URL, from_url=FROM, client='windows', reason=why)['state'], 'sent')
        self.call('ask_from_pc', user='Guest', ticket=self.ticket(), url=URL.replace('shop', 'bank'), from_url=FROM, reason=why)
        self.assertIn('shop.example', self.nowhere_else())
        shop, bank = (r['name'] for r in self.stored())
        self.assertTrue(self.call('decide', user='admin@example.com', id=shop, approve=True, **YES)['ok'])
        self.assertTrue(self.call('decide', user='admin@example.com', id=bank, approve=False, why='Use Drive')['ok'])
        self.assertEqual(self.as_user('ravi@example.com', self.api.seen, shop), {'ok': True})
        self.assertTrue(self.fake.versions, 'the record type keeps a history of its changes')
        self.nowhere_else()

    def test_a_search_is_never_received_kept_or_told(self):
        """DuckDuckGo (owner, 27 December 2026): what people search for is nobody's business; the address of it is cut to the host."""
        for host in ('html.duckduckgo.com', 'duckduckgo.com', 'links.duckduckgo.com'):
            for url in (f'https://{host}/html/?q={MARK}', f'https://{host}/{MARK}?ia=web', f'https://{host.upper()}./?q={MARK}#{MARK}', f'http://{host}:80/l/?uddg=https%3A%2F%2F{MARK}.example'):
                self.assertEqual(W.asked_address(url, None), (f'https://{host}/', host), url)
                self.assertEqual(W.page_before(url), f'https://{host}/', url)
        self.assertEqual(W.asked_address(f'https://notduckduckgo.com/?q={MARK}', None)[0], f'https://notduckduckgo.com/?q={MARK}')
        search = f'https://html.duckduckgo.com/html/?q={MARK}'
        self.fake.enabled['ann@example.com'] = 1
        for name, fields in (('ask', {}), ('ask_from_pc', {'user': 'Guest', 'ticket': self.ticket(user='ann@example.com')})):
            self.assertEqual(self.call(name, url=search, from_url=search, reason='For the order', **fields)['state'], 'sent')
            self.assertEqual(self.call(name, url='https://shop.example/', from_url=search, reason='For the order', **fields)['state'], 'sent')
        self.assertEqual({(r['url'], r['from_url']) for r in self.stored()}, {('https://html.duckduckgo.com/', 'https://html.duckduckgo.com/'), ('https://shop.example/', 'https://html.duckduckgo.com/')})
        self.assertNotIn(MARK, json.dumps([self.fake.tables, self.fake.alerts, self.fake.errors, self.fake.versions, self.fake.sent], default=str))

    def test_where_a_search_led_is_not_reported(self):
        """A result that is not on the list is refused on the thin client; its host, told for the search site, would say what was
        searched for, and give the administrators a line for every result somebody clicks."""
        self.add(address='html.duckduckgo.com', name='DuckDuckGo')
        self.add()
        self.add(address='tools.example', name='Tools', addresses=['duckduckgo.com'])
        ids = [s['id'] for s in self.api.get()['sites']]
        self.fake.alerts.clear()
        items = [{'site': sid, 'host': 'result.example', 'count': 1} for sid in ids]
        self.assertEqual(self.call('blocked', user='Guest', ticket=self.ticket(), items=items), {'ok': True, 'new': 1})
        self.assertEqual([(a['site_id'], a['host']) for a in self.fake.single['addresses'] if a['state'] == 'Blocked'], [(ids[1], 'result.example')])
        self.assertEqual(len(self.fake.alerts), 1)

    def test_failed_means_that_nothing_was_kept_wherever_it_broke(self):
        """The person reads "Nothing was sent. Please try again." for it; an ask that was kept says `sent`."""
        ticket = self.ticket()
        self.frappe.db.commit()
        for broken in ('_log', '_try_alert'):              # both after the request itself is written
            for name, fields in (('ask', {}), ('ask_from_pc', {'user': 'Guest', 'ticket': ticket})):
                with mock.patch.object(self.api, broken, mock.Mock(side_effect=RuntimeError('lost'))):
                    self.assertEqual(self.call(name, url=URL, reason='For the order', **fields), {'ok': False, 'error': 'failed'}, (broken, name))
                self.assertEqual((self.stored(), list(self.fake.tables[LOG].values())), ([], []), (broken, name))
        self.assertEqual(self.call('ask', url=URL, reason='')['error'], 'no_reason', 'the ERP knows of no request')
        self.assertEqual(self.call('ask', url=URL, reason='For the order')['state'], 'sent')
        self.assertEqual(self.call('ask', url=URL, reason='')['state'], 'waiting', 'how a lost answer is found out')

    def test_an_error_keeps_neither_the_address_nor_the_ticket(self):
        self.fake.alerts_fail = True                       # an error written down while the call goes on
        self.assertEqual(self.call('ask', url=URL, from_url=FROM, reason=f'For {URL}')['state'], 'sent')
        self.assertEqual(len(self.fake.errors), 1)
        ticket = self.ticket()

        def broken(row):
            raise RuntimeError(f"Data too long: {row.get('url')}")
        with mock.patch.object(shared.Document, 'insert', broken):
            for name, fields in (('ask', {}), ('ask_from_pc', {'user': 'Guest', 'ticket': ticket})):
                self.assertEqual(self.call(name, url=URL.replace('shop', 'bank'), from_url=FROM, reason=MARK, **fields), {'ok': False, 'error': 'failed'})
                self.assertEqual(self.frappe.local.response, {'http_status_code': 500})
        self.assertEqual(len(self.fake.errors), 3)
        self.nowhere_else()
        self.assertNotIn(ticket, json.dumps(self.fake.errors))

    def test_the_record_of_administrators_keeps_no_address(self):
        from erpnext_drive_integrations.admin_record import rules
        for name in ('ask', 'requests', 'decide'):
            path = f'/api/method/{APP}.thinclient_sessions.web_sites_api.{name}'
            for form in ({'url': URL, 'from_url': FROM, 'reason': f'For {URL}', 'id': 'r1'}, {'cmd': name, 'url': URL}):
                self.assertNotIn(MARK, repr(rules.act('GET' if name == 'requests' else 'POST', path, form, 200)))

    def test_what_is_deleted_and_when(self):
        self.call('ask', url=URL, from_url=FROM, reason=f'For {URL}')
        self.call('ask', url=URL.replace('shop', 'late'), from_url=FROM, reason=f"See {URL.replace('shop', 'late')}")
        rid = self.stored()[0]['name']
        self.assertEqual(self.stored()[0]['url'], URL)
        self.assertTrue(self.api.decide(rid, False, why='No')['ok'])
        self.assertEqual((self.stored()[0]['url'], self.stored()[0]['from_url']), (f'https://shop.example/{MARK}-path', f'https://tax.example/{MARK}-from'))
        self.assertEqual(self.stored()[0]['reason'], 'For shop.example', 'nor in the words of the request')
        self.now += 30 * DAY - 60
        self.api.purge()
        self.assertIn(MARK, self.stored()[0]['url'])
        self.assertIn(MARK + '-query', self.stored()[1]['url'], 'one that waits keeps its address until then')
        self.now += 120
        self.api.purge()
        done, waits = self.stored()
        self.assertEqual((done['url'], done['from_url'], done['host'], done['state']), ('', '', 'shop.example', 'Refused'))
        self.assertEqual((waits['url'], waits['from_url'], waits['reason'], waits['host'], waits['state']), ('', '', 'See late.example', 'late.example', 'Waiting'), 'nobody answered it')
        self.assertEqual([r['host'] for r in self.api.requests()['requests']], ['late.example'], 'it can still be decided')
        self.assertNotIn(MARK, json.dumps(self.fake.versions, default=str))

    def test_the_page_before_is_deleted_also_without_an_address(self):
        self.call('ask', host='shop.example', from_url=FROM, reason='For the order')
        self.assertIn(MARK, self.stored()[0]['from_url'])
        self.assertTrue(self.api.decide(self.stored()[0]['name'], False, why='No')['ok'])
        self.now += 30 * DAY + 60
        self.api.purge()
        self.assertEqual(self.stored()[0]['from_url'], '')

    def test_the_record_type_shows_the_address_to_nobody(self):
        """An administrator reads it on the page for websites only: not in the list, a report, an export or the API."""
        data = json.loads((ROOT / APP / 'cloud_integrations/doctype/thin_client_web_request/thin_client_web_request.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in data['fields']}
        for name in ('url', 'from_url'):
            self.assertEqual((fields[name]['permlevel'], fields[name]['hidden'], fields[name]['read_only']), (1, 1, 1))
        self.assertFalse([p for p in data['permissions'] if p.get('permlevel')])


@unittest.skipUnless(shared.sync_playwright, 'Playwright is not here')
class OnThePage(shared.InABrowser):
    def test_a_request_shows_what_it_is_about_as_text(self):
        asked = {'requests': [{'id': 'r1', 'host': 'shop.example', 'person': 'Ravi', 'reason': 'Order', 'asked': 1, 'url': 'https://shop.example/<b>a</b>?x=1',
                               'from_url': 'https://tax.example/p', 'client': 'windows'},
                              {'id': 'r2', 'host': 'bank.example', 'person': 'Ann', 'reason': 'Pay', 'asked': 1, 'url': 'https://bank.example/' + 'a' * 1900, 'from_url': '', 'client': 'thin'},
                              {'id': 'r3', 'host': 'old.example', 'person': 'Ann', 'reason': 'Pay', 'asked': 1, 'url': '', 'from_url': '', 'client': ''}]}
        page = self.page({'get': [self.LIST], 'requests': [asked]})
        page.set_viewport_size({'width': 400, 'height': 700})
        cards = [page.locator('.ws-request').nth(n) for n in range(3)]
        lines = [card.locator('.ws-url').all_inner_texts() for card in cards]
        self.assertEqual(lines, [['Full address: https://shop.example/<b>a</b>?x=1', 'From the page: https://tax.example/p'], ['Full address: https://bank.example/' + 'a' * 1900], []])
        self.assertRegex(cards[0].inner_text(), r'Windows client · \d\d-Jan-70 \d\d:\d\d')
        self.assertIn('Thin client · ', cards[1].inner_text())
        self.assertNotIn('→', ''.join(card.inner_text() for card in cards))
        self.assertFalse(re.search(r'client ·', cards[2].inner_text()))
        self.assertEqual(page.locator('.ws-request a, .ws-request b').count(), 0, 'never a link, never markup')
        self.assertEqual(page.evaluate("[...document.querySelectorAll('.ws-url')].filter(e=>e.scrollWidth>e.clientWidth).length"), 0, 'a long one goes on in the next line')


# the pages' own tests are not run a second time
for _name in [n for n in dir(shared.InABrowser) if n.startswith('test_')]:
    setattr(OnThePage, _name, None)


if __name__ == '__main__':
    unittest.main()
