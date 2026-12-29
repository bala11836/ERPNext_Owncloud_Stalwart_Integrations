"""The Desk: the two clients in a view, and the page of the person who helps (see test_desk_notices.py).
Written with AI assistance.
"""
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import ENDED, ERP, RELAY_PASS, SITE


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def test_the_view_is_closed_before_the_page_is_free_again(self):
        page = self.person(own=ERP)
        self.erp_shown(page)
        page.evaluate(self.ORDER)
        page.evaluate("OK=false;document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 3000)
        order = page.evaluate('ORDER')
        self.assertEqual([x for x in order if x != 'held'], ['close, held: true', 'free'])

    def test_an_end_only_the_erp_knows_closes_the_view(self):
        for says in (lambda: dict(self.mine, state='ended', reason='time_limit'), lambda: None, lambda: dict(self.mine, id='HR-2', state='waiting')):
            page = self.person(own=ERP)
            self.erp_shown(page)
            self.mine = says()
            self.run_on(page, 6000)
            self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1', 'close'])
            before = page.evaluate('COVERS.length')
            page.evaluate("document.querySelector('[data-app-id=drive]').click()")
            self.run_on(page, 1000)
            self.assertEqual(page.evaluate('COVERS.length'), before, 'and only then covers no more')
            page.close()

    def test_the_answer_to_our_own_close_does_not_end_the_next_attempt(self):
        page = self.person()
        self.viewed(page)
        self.mine = dict(self.mine, state='ended', reason='lost')     # only the ERP says so: this page closes the view
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='taken', reason='', attempt=2)
        self.run_on(page, 5000)
        self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1', 'close', 'HR-1'])
        page.evaluate("VIEW({type:'ended',reason:'ended_person'})")   # the answer to the close, late
        self.run_on(page, 1000)
        self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1', 'close', 'HR-1', 'HR-1'], 'a device still busy with the old one took no notice: handed over once more')
        for _ in range(3):
            page.evaluate("VIEW({type:'state',state:'taken',helper:'Ravi'})")
            self.run_on(page, 3000)
        self.assertEqual(page.evaluate('OPENED_VIEWS').count('HR-1'), 3, 'and only once')
        self.mine = dict(self.mine, state='allowed')
        page.evaluate("COVERS.length=0;VIEW({type:'state',state:'allowed',helper:'Ravi'})")
        self.assertEqual(self.covers(page, want=self.WHOLE + [[0, 44, 1280, 34]]), self.WHOLE + [[0, 44, 1280, 34]], 'the next attempt is covered as the first')
        page.evaluate("VIEW({type:'ended',reason:'time_limit'})")     # a real end is one
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), page.evaluate('OPENED_VIEWS').count('close')), (ENDED, 2))

    def test_a_new_attempt_that_is_over_already_is_not_handed_over_again(self):
        page = self.person()
        self.viewed(page)
        self.mine = dict(self.mine, state='ended', reason='lost')
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='taken', reason='', attempt=2)
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='ended', reason='declined')  # the person said no; the device's word and the ERP's come together
        page.evaluate("VIEW({type:'ended',reason:'declined'})")
        self.run_on(page, 6000)
        self.assertEqual(page.evaluate('OPENED_VIEWS').count('HR-1'), 2)

    def test_the_web_window_is_not_shown_when_the_person_went_on_meanwhile(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.person(own=ERP)
        self.erp_shown(page)
        page.evaluate("WEB.length=0;window.HELD=[];EXTRA.support.cover=m=>{COVERS.push(m);return new Promise(f=>HELD.push(()=>f({ok:true})));};0")
        page.evaluate("OUTSIDE({type:'blocked',host:'tax.example.net'})")
        self.run_on(page, 1000)
        self.assertEqual(page.evaluate('HELD.length'), 1, 'waits for the cover')
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        page.evaluate("HELD.splice(0).forEach(f=>f())")
        self.run_on(page, 1000)
        self.assertNotIn('open', [x[0] for x in page.evaluate('WEB')])

    def test_the_web_window_waits_for_the_cover(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.person(own=ERP)
        self.viewed(page)
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.covers(page, 3000, want=[])
        page.evaluate("COVERS.length=0;WEB.length=0;OUTSIDE({type:'blocked',host:'tax.example.net'})")
        self.covers(page, want=self.WHOLE)
        self.assertIn(['open', 'tax'], page.evaluate('WEB'))
        got = page.evaluate('COVERS')
        self.assertEqual((got[0]['all'], got[-1]['boxes']), (True, [[0, 44, 1280, 756]]))

    def test_without_the_clients_ok_the_view_ends_and_the_work_goes_on(self):
        page = self.person(own=ERP)
        self.viewed(page)
        page.evaluate("OK=false;document.querySelector('[data-app-id=erpnext]').click()")
        self.assertTrue(page.evaluate("document.documentElement.classList.contains('ph-view-hold')"))
        self.run_on(page, 3000)
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('ph-view-hold')"))
        self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1', 'close'])
        self.assertEqual(self.called('end'), [{'id': 'HR-1'}])
        self.assertEqual(self.notice(page), ENDED)

    def test_how_it_ends(self):
        for reason, text, labels in (('ended_helper', ENDED, ['×']), ('time_limit', ENDED, ['×']),
                                     ('lost', 'The connection was lost. Your screen is no longer shown.', ['Ask again']), ('signed_out', '', [])):
            page = self.person()
            self.viewed(page)
            self.mine = dict(self.mine, state='ended', reason=reason)
            page.evaluate("VIEW({type:'ended',reason:'%s'})" % reason)
            self.run_on(page, 6000)
            self.assertEqual((self.notice(page), self.buttons(page)), (text, labels), reason)
            page.close()
        page = self.person()                    # declined: nothing was shown, nothing is said
        self.ask(page)
        self.mine = dict(self.mine, state='taken')
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='ended', reason='declined')
        self.run_on(page, 5000)
        self.assertEqual(self.notice(page), '')

    def test_a_helper_asks_again_after_a_lost_connection(self):
        page = self.person()
        self.viewed(page)
        self.mine = dict(self.mine, state='ended', reason='lost')
        page.evaluate("VIEW({type:'ended',reason:'lost'})")
        self.run_on(page, 1000)
        self.mine = dict(self.mine, state='taken', reason='', attempt=2)
        self.run_on(page, 6000)
        self.assertEqual([x for x in page.evaluate('OPENED_VIEWS') if x != 'close'], ['HR-1', 'HR-1'], 'the person is asked anew, once, within seconds')
        self.assertEqual(self.notice(page), '')
        page.evaluate("VIEW({type:'ended',reason:'no_answer'})")
        self.mine = dict(self.mine, reason='no_answer')
        self.run_on(page, 6000)
        self.assertEqual(len([x for x in page.evaluate('OPENED_VIEWS') if x != 'close']), 2)
        self.run_on(page, 500000)                                     # eight minutes later the helper lets go
        self.mine = dict(self.mine, state='waiting', reason='')
        self.run_on(page, 6000)
        self.assertEqual(self.notice(page), 'You asked for help. Waiting for someone to answer.')

    def test_an_attempt_the_client_ended_is_not_asked_again_while_the_erp_still_says_taken(self):
        for reason in ('no_answer', 'declined'):                      # the ERP did not get the answer yet, or a reading of before arrives now
            page = self.person()
            self.viewed(page)
            self.mine = dict(self.mine, state='ended', reason='lost')
            page.evaluate("VIEW({type:'ended',reason:'lost'})")       # the client's own word: it does not answer the close that follows
            self.run_on(page, 1000)
            self.mine = dict(self.mine, state='taken', reason='', attempt=2)
            self.run_on(page, 6000)
            self.assertEqual(page.evaluate('OPENED_VIEWS').count('HR-1'), 2)
            page.evaluate("VIEW({type:'ended',reason:'%s'})" % reason)
            self.run_on(page, 10000)                                  # self.mine is left at taken, attempt 2
            self.assertEqual(page.evaluate('OPENED_VIEWS').count('HR-1'), 2, reason)
            self.mine = dict(self.mine, attempt=3)
            self.run_on(page, 6000)
            self.assertEqual(page.evaluate('OPENED_VIEWS').count('HR-1'), 3, 'a new attempt of the helper is asked')
            page.close()

    def test_the_thin_client(self):
        page = self.person(lambda **o: self.thin(['lock', 'support'], **o))
        self.ask(page)
        self.mine = dict(self.mine, state='taken')
        for _ in range(10):                 # the answer comes in real time: a busy computer needs more than one look
            self.run_on(page, 2000)
            if page.evaluate('POSTED.length'):
                break
        self.assertEqual(page.evaluate('POSTED'), [{'source': 'desk', 'type': 'support-open', 'view': 'HR-1'}])
        page.evaluate("postMessage({source:'thinclient',type:'support-state',state:'allowed',helper:'Ravi'},location.origin)")
        self.run_on(page, 2000)
        self.assertEqual([(d['type'], len(d.get('boxes', []))) for d in page.evaluate('POSTED')][1:], [('cover', 2)], 'Home and its row of tabs')
        page.evaluate("postMessage({source:'thinclient',type:'support-ended',reason:'ended_person'},location.origin)")
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), ENDED)

    def test_an_older_thin_client_offers_no_help_and_one_that_says_nothing_promises_nothing(self):
        page = self.person(lambda **o: self.thin(['lock'], **o))
        page.click('#ph-user')
        self.assertFalse(page.locator('#ph-help-open').is_visible())
        self.assertEqual(self.called('mine'), [])
        page.close()
        page = self.person(lambda **o: self.thin(['support'], **o))
        self.ask(page)
        self.mine = dict(self.mine, state='taken')
        self.run_on(page, 40000)
        self.assertEqual(self.notice(page), '')
        self.mine = dict(self.mine, state='ended', reason='no_answer')
        self.run_on(page, 5000)
        self.assertEqual(self.notice(page), '')

    def test_a_helper_looks(self):
        page = self.helper()
        self.assertEqual((self.notice(page), self.buttons(page)), ('Priya is seeking help with their work.', ['Help']))
        self.press(page, 'Help')
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Waiting for Priya to allow it.', ['Cancel']))
        self.assertEqual(self.called('viewer'), [], 'no ticket before the person allowed it')
        self.picture(page)
        self.assertEqual((self.called('take'), len(self.called('viewer'))), ([{'id': 'HR-7'}], 1))
        self.assertTrue(page.locator('#ph-help-view').is_visible())
        self.assertEqual(page.inner_text('#ph-help-who'), "You are seeing Priya's window. You can only look, not click or type.")
        self.assertEqual(page.evaluate('[PICTURE.url,PICTURE.ticket]'), [self.READY['url'], 't1'])
        page.evaluate("PICTURE.onCovered('part')")
        self.run_on(page, 1000)
        self.assertEqual(page.inner_text('#ph-help-covered'), "You don't have access to this page, so it is covered.")
        page.evaluate("PICTURE.onCovered('none')")
        self.assertFalse(page.locator('#ph-help-covered').is_visible())
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.assertFalse(page.locator('#ph-help-view').is_visible())
        self.assertEqual((self.notice(page), self.buttons(page)), ("You are seeing Priya's window. You can only look, not click or type.", ['End']))
        page.click('#ph-notice-open')
        page.click('#ph-notices .ph-n-go')
        self.assertTrue(page.locator('#ph-help-view').is_visible())
        self.list = []
        page.click('#ph-help-end')
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), self.called('end'), page.evaluate('PICTURE.closed')), ('The help has ended.', [{'id': 'HR-7'}], 1))
        self.assertFalse(page.locator('#ph-help-view').is_visible())

    def test_the_view_has_an_id_of_its_own(self):
        """The list's id is good for `take` only; the others get the one `take` answers, also after a reload and when asking again."""
        page = self.helper()
        self.answers('support_help.api.take', lambda b: self.row(state='taken', mine=True, reason='') or {'ok': True, 'id': 'VIEW-1'})
        self.press(page, 'Help')
        self.run_on(page, 3000)
        self.assertEqual(self.notice(page), 'Waiting for Priya to allow it.')
        self.press(page, 'Cancel')
        self.run_on(page, 1000)
        self.assertEqual((self.called('take'), self.called('drop')), ([{'id': 'HR-7'}], [{'id': 'VIEW-1'}]))
        self.press(page, 'Help')
        self.run_on(page, 3000)
        self.row(state='taken', reason='no_answer')
        self.run_on(page, 3000)
        self.press(page, 'Ask again')
        self.run_on(page, 1000)
        self.assertEqual(self.called('take')[-1], {'id': 'HR-7'})
        page.reload()
        self.run_on(page, 20000)
        self.assertEqual(self.notice(page), 'Waiting for Priya to allow it.')
        self.picture(page)
        self.assertEqual({b['id'] for b in self.called('viewer')}, {'VIEW-1'})
        page.click('#ph-help-end')
        self.run_on(page, 1000)
        self.assertEqual(self.called('end'), [{'id': 'VIEW-1'}])
        self.assertIsNone(page.evaluate("sessionStorage.getItem('cloud-desk-help')"))

    def test_a_helper_who_took_too_many(self):
        page = self.helper()
        self.answers('support_help.api.take', lambda b: self.row(state='ended', mine=True, reason='') or {'ok': False, 'code': 'too_many'})
        self.press(page, 'Help')
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), len(self.called('take'))), ('The help has ended.', 1))

    def test_no_answer_and_declined(self):
        page = self.helper()
        self.press(page, 'Help')
        self.row(reason='no_answer')
        self.run_on(page, 3000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Priya did not answer.', ['Ask again', 'Close']))
        self.press(page, 'Ask again')
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), 'Waiting for Priya to allow it.')
        self.assertEqual((len(self.called('take')), self.called('drop')), (2, []), 'the same helper asks again; nobody else gets it')
        self.row(state='ended', reason='declined')
        self.run_on(page, 3000)
        self.assertEqual((self.notice(page), self.buttons(page)), ("Priya declined. You can't see their screen.", ['×']))

    def test_cancelled_by_the_helper_goes_back_to_the_others(self):
        page = self.helper()
        self.press(page, 'Help')
        self.press(page, 'Cancel')
        self.run_on(page, 1000)
        self.assertEqual(self.called('drop'), [{'id': 'HR-7'}])
        self.assertEqual(self.notice(page), 'Priya is seeking help with their work.')

    def test_lost_and_asked_again(self):
        page = self.helper()
        self.press(page, 'Help')
        self.picture(page)
        page.evaluate("PICTURE.onEnded('lost')")
        self.assertEqual((self.notice(page), self.buttons(page)), ('The connection was lost.', ['Ask again', 'Close']))
        self.press(page, 'Ask again')
        self.run_on(page, 4000)
        self.assertEqual(len(self.called('take')), 1)
        self.row(state='ended', reason='lost')               # the ERP hears of the loss a moment later
        self.run_on(page, 5000)
        self.assertEqual((self.notice(page), len(self.called('take'))), ('Waiting for Priya to allow it.', 2))

    def test_a_reload_while_the_person_is_asked_goes_on_in_this_tab_only(self):
        page = self.helper()
        self.press(page, 'Help')
        self.run_on(page, 1000)
        page.reload()
        self.run_on(page, 8000)
        self.assertEqual(self.notice(page), 'Waiting for Priya to allow it.')
        page.evaluate("sessionStorage.removeItem('cloud-desk-help')")
        page.reload()
        self.run_on(page, 8000)
        self.assertEqual(self.notice(page), '', 'another tab leaves it alone')

    def test_another_helper_was_faster_and_a_cancelled_request(self):
        page = self.helper(self.READY)
        self.list = [dict(self.list[0], state='taken_by_other')]
        self.run_on(page, 21000)
        self.assertIn(self.notice(page), ('Someone else is already helping Priya.', ''))
        self.run_on(page, 7000)
        self.assertEqual(self.notice(page), '')
        self.list = [{'id': 'HR-8', 'name': 'Asha', 'kind': 'computer', 'state': 'waiting'}]
        self.run_on(page, 21000)
        self.assertEqual(self.notice(page), 'Asha is seeking help with their computer.')
        self.list = []
        self.run_on(page, 21000)
        self.assertEqual(self.notice(page), '')

    def test_a_picture_from_another_address_is_never_opened(self):
        page = self.helper(dict(self.READY, url='wss://evil.example.net/support-relay/' + RELAY_PASS))
        self.press(page, 'Help')
        self.row(state='allowed')
        self.run_on(page, 4000)
        self.assertEqual(page.evaluate('typeof PICTURE'), 'undefined')
        self.assertEqual((self.notice(page), self.buttons(page)), ('The connection was lost.', ['Close']))
        self.assertEqual(self.called('end'), [{'id': 'HR-7'}], 'the person is not left looked at')

    def test_the_put_away_windows_client_is_told_someone_seeks_help(self):
        self.answers('support_help.api.list', {'requests': [{'id': 'HR-7', 'name': 'Priya', 'kind': 'work', 'state': 'waiting'}]})
        page = self.client()
        self.assertIn(['help', 1], self.said(page, 'notify'))


if __name__ == '__main__':
    unittest.main()
