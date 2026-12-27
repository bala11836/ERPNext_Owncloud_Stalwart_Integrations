"""P403: the signed-out page sends a person who is still signed in on to the end of the sign-out, never to an error page."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

PAGE = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/www/signed_out.py'
FINISH = 'https://erp.example.com/finish'


class Redirect(Exception):
    """Frappe's own, the one a web page may raise (frappe/website/serve.py); any other becomes its error page."""
    def __init__(self, http_status_code=301):
        self.http_status_code = http_status_code


class SignedOutPage(unittest.TestCase):
    def open(self, user, **sent):
        frappe = types.ModuleType('frappe')
        frappe.session, frappe.flags, frappe.Redirect = types.SimpleNamespace(user=user), types.SimpleNamespace(redirect_location=None), Redirect
        frappe.form_dict = frappe.local = types.SimpleNamespace(**sent)
        sso = types.ModuleType('erpnext_drive_integrations.portal.sso')

        def redirect(url):
            raise RuntimeError('the error page')
        sso.FINISH, sso.redirect = FINISH, redirect
        spec = importlib.util.spec_from_file_location('signed_out_page', PAGE)
        page = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'frappe': frappe, sso.__name__: sso}):
            spec.loader.exec_module(page)
            try:
                return frappe, page.get_context(types.SimpleNamespace())
            except Redirect as onwards:
                return frappe, onwards

    def test_who_is_still_signed_in_goes_on_to_the_end_of_the_sign_out(self):
        for sent in ({}, {'redirect_to': 'https://evil.example.net/', 'location': 'https://evil.example.net/'}):
            frappe, onwards = self.open('priya@example.com', **sent)
            self.assertEqual(frappe.flags.redirect_location, FINISH)   # nothing the link brought
            self.assertEqual(onwards.http_status_code, 302)   # a browser keeps a 301: it would never see this page again

    def test_who_is_signed_out_stays_here_so_nothing_goes_round(self):
        frappe, context = self.open('Guest')
        self.assertTrue(context.signin_url.endswith('portal.sso.start_signin'))
        self.assertIsNone(frappe.flags.redirect_location)


if __name__ == '__main__':
    unittest.main()
