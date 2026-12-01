# Mail in the phone app: sign-in return link, alerts, and changing the alert key

**Status:** draft, applies when built (P148, P149) · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

## Purpose
The phone app signs in to mail through the webmail's sign-in client and gets "New mail" alerts without content. Three
things depend on a person: the return link on production's sign-in client (made by hand, because production's
sign-in service is not rebuilt from the repository), the alert key on both servers, and the check that alerts arrive.
If the return link is missing nobody can sign in to mail in the app; if the keys differ, no alert arrives and the
admin inbox says so.

## Who
- **Operator:** the sign-in client, the key files, the mail and ERP settings, the checks.
- **Owner:** gives the "go" for the production steps, with the release batch.
- **Admin:** reads the admin inbox alert "Mail alerts: webhook calls with a wrong signature" and calls the operator.

## When
- **Set-up:** test site first, then production with the release batch that carries P148 and P149.
- **Changing the key:** after a suspected leak, when an operator with access leaves, and once a year.
- **After a restore or a test refresh:** check the alerts again (the set-up removes any copied webhook).

## Steps
### A. The return link (production, by hand, with the batch)
1. In the sign-in service's admin, open the provider of the Mail application (`office-mail`).
2. Under redirect URIs, add `https://<ERP host>/mail-signed-in`, matching **strict**. Keep the webmail's own address.
   Remove nothing else. Grant types stay "authorization code" and "refresh token" only.
3. Save. The test site's client gets the same path from `app_return_host` in the private profile of
   `integrations/authentik/configure_test_clients.py`; do not edit test by hand.

### B. The alerts (test first, then production)
1. Make the key: `umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > <key file>` on the mail
   host, and copy the same file to the ERP host, each readable only by the service's own user and outside any folder
   that is backed up or copied to test.
2. Mail profile (`integrations/mail/stalwart_bootstrap.py`): `alerts` with `url` (exactly
   `https://<ERP host>/api/method/erpnext_drive_integrations.notifications.mail.stalwart_events`, reached over the
   private entry point, see the mail README), `site`, `signature_key_file` and `reader_file` (where the set-up writes
   the account-listing login; 0600). Run the set-up. It makes the login (list accounts only), the one webhook, and
   restarts the mail server when either changed.
3. Copy `reader_file` to the ERP host as the ERP's `account_reader_file` (0600, Frappe user).
4. ERP site config `cloud_mail_alerts`: `signature_key_file`, `jmap_url`, `account_reader_file`; and
   `cloud_mail_logins` when people's mail logins are not their own addresses. Restart the ERP workers.

### C. Changing the key
1. Make the new key file on both hosts next to the old one.
2. On the ERP, set `previous_signature_key_file` to the old file and `signature_key_file` to the new one.
3. On the mail host, point `signature_key_file` in the mail profile at the new file and run the set-up (it sees the
   new fingerprint and restarts the mail server).
4. After the check below passes, remove `previous_signature_key_file` and delete the old files on both hosts.

## Checks
- A test phone signs in to mail from the app and comes back into the app (not to a browser page).
- Mail from outside to a made-up mailbox makes the test phone sound once; a second mail within a minute is silent.
- Reading it in the webmail clears the phone's count within half a minute.
- Opening `https://<ERP host>/mail-signed-in?code=x` in a browser shows "Open the app" and the address bar no longer
  shows `code`.
- The admin inbox has no open "wrong signature" alert.

## Record
The release record: the date, which steps ran on which tier, the key's fingerprint (`X-Cloud-Key-Id`, twelve
characters; never the key), and the check results.

## When it goes wrong
- **"Open the app" shows after signing in on a phone:** the App Link is not verified; check `assetlinks.json`
  (`native-app-link.md`) and that the app build's return path is `/mail-signed-in`.
- **No alerts:** the ERP's error log has a fixed line "Mail alerts: ..."; the admin inbox alert names a wrong
  signature. Compare the key fingerprints on both sides, run the set-up again, and check that the mail server can
  reach the ERP's private route.
- **Leak of a key:** change it at once (part C), then tell the owner.

## Private companion
Host names, the key and reader file paths, and the production provider's exact name are in the private operations
repository.
