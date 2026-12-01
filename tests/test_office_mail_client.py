"""The mail client in the sign-in service's fresh-install graph (P148; owner, 1 December 2026).

People sign in to mail with a passkey through the sign-in service only: the client offers the authorization code and
its refresh token, and no `password` grant. No grant type or return address is listed twice.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRAPH = json.loads((ROOT / 'integrations/authentik/configuration.json').read_text(encoding='utf-8'))['entries']


def client(client_id):
    found = [e['attrs'] for e in GRAPH if e.get('attrs', {}).get('client_id') == client_id]
    assert len(found) == 1, client_id
    return found[0]


class OfficeMailClient(unittest.TestCase):
    def test_only_the_authorization_code_and_its_refresh_token(self):
        self.assertEqual(client('office-mail')['grant_types'], ['authorization_code', 'refresh_token'])

    def test_no_return_address_twice(self):
        urls = [u['url'] for u in client('office-mail')['redirect_uris']]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertTrue(urls)

    def test_still_one_issuer_for_the_mail_server(self):
        # Stalwart accepts one issuer (lenientIssuerMatch False): the app joins this client instead of a new one.
        self.assertEqual(client('office-mail')['issuer_mode'], 'per_provider')


if __name__ == '__main__':
    unittest.main()
