# Mail (Stalwart and Bulwark Webmail) (`mail`)

Bulwark Webmail overlay (SSO login, Drive picker, policy), Stalwart bootstrap and SMTP sender definitions, mail build preparation, and the ERP mailbox administration DocType and access report.

## Purpose

Single sign-on webmail with Drive attachments: a source overlay for Bulwark Webmail (SSO callback, session guard, Drive picker, policy), Stalwart bootstrap and SMTP sender definitions, and ERP-side mailbox administration with an access matrix report.

## Contents

- `integrations/mail/**`
- `erpnext_drive_integrations/cloud_integrations/**`
- `deployment/stacks/mail.compose.json`
- `tools/prepare_mail.py`
- `tools/refresh_webmail_overlay_base.py`

## Requirements

Modules: `authentik-identity`, `drive`.

Stalwart Mail Server and Bulwark Webmail at the commit in `integrations/mail/upstream.json`; authentik OIDC client for webmail; module `drive` for the picker.

## Reuse

Run `tools/prepare_mail.py` to apply the overlay to the pinned Bulwark commit and build it; the modified source is shipped with the build as the AGPL requires. The overlay replaces whole upstream files, so `overlay_base` in `upstream.json` records the upstream checksum of each file it replaces at that commit: the build stops when the clone differs, and the tests fail when the commit changes without it (P91). To move to a new Bulwark commit, run `tools/refresh_webmail_overlay_base.py --checkout <clone at the new commit>`: it lists the files to merge (old upstream, new upstream, ours); after merging, run it again with `--write` (register entries WEBMAIL-1 to -3 in `docs/upstream-customizations.md`). The ERP mailbox administration DocType can be reused without the webmail overlay.

## Inside the Desk

When the webmail is shown inside the Desk, our component `components/cloud-session-guard.tsx`:

- **Wide windows (1024 px and over):** one left pane. Mail, calendar, contacts and settings sit as a row beneath the account name, and the account menu opens below that row. Upstream's "add an application" button is hidden.
- **Narrower windows:** the webmail keeps its own compact or phone layout. Widening the window again restores the single pane.
- **Search:** Mail's own search box, its filters and the "/" shortcut work as upstream draws them (owner, 30 November 2026: "put back the apps's one search"; the Desk has no search box any more).
  - Mail tells the Desk `ready` when it loads and again after it signs in.

The register entry WEBMAIL-1 in `docs/upstream-customizations.md` lists what upstream code this relies on.

## Configuration

Webmail OIDC settings are rendered by the runtime renderer into the mail stack; Stalwart is initialised with `integrations/mail/stalwart_bootstrap.py`. Credentials stay in Stalwart's native store.

## Mail retention (P69)

Company mail is kept and users cannot delete it for good. This uses Stalwart Community only; the
Enterprise "deleted items" archive is not used. `integrations/mail/retention.py` runs on the mail host
with a private profile and does the following:

- **Journal copy:** a system Sieve script copies every message that passes the SMTP DATA stage to an
  archive account. That covers inbound mail, authenticated submission and webmail (JMAP) submission.
  The archive account has no sign-in and may only receive mail.
- **No permanent deletion:** the built-in User and Group roles lose IMAP `EXPUNGE`/`DELETE`, JMAP
  destroy and POP3 `DELE`, and Trash and Junk are no longer emptied automatically. A delete only moves
  mail to Trash. The administrator role is unchanged, because the purge needs it.
- **Read access:** one reader account gets read-only access to the archive Inbox. Its sign-ins
  (`auth.success` with the account name) are the access log. The log tracer is moved to
  `/var/lib/stalwart/logs/` on the data volume, as plain text, so the log is kept and backed up. The
  default `/var/log/stalwart/` does not exist in the image, so nothing was logged before.
- **Restart:** Stalwart applies a changed DATA stage and tracer only after a restart. `apply`
  restarts the container and then verifies every setting.
- **Backfill:** `backfill` copies mail received before the journal started into the archive once
  (resumable and idempotent).
- **Purge:** `purge` counts mail older than `retention_days` (default seven years) in every account,
  the archive included. `purge --apply` removes it; see `deployment/mail-retention-purge.*.example`
  for a daily timer, to be enabled only after a counting run has been reviewed.
- **Drafts:** `drafts` counts unsent drafts (keyword `$draft`, in Trash and no other folder,
  saved more than `draft_grace_hours` ago, default 24) in every account but the archive.
  `drafts --apply` removes them; `deployment/mail-retention-drafts.*.example` runs it daily.
  Webmail saves each version of a draft as a new message and moves the replaced one to Trash
  (below). These versions never passed SMTP, so the journal holds no copy and they are not
  company mail. A person who moves an unfinished draft to Trash has a day to restore it.
- **Status:** `status` lists any setting that is not in place and the stored sizes in bytes.
- **Rollback:** `apply` writes the settings it replaces to a receipt first; `rollback` restores them
  and switches the journal off. It keeps the archive, its mail and the reader's access.

Webmail matches the policy:

- `tools/prepare_runtime.py` locks the delete action to "move to Trash" and hides the Enterprise-only
  "Recover deleted items" page.
- `tools/prepare_mail.py` replaces the English texts that promise a permanent delete with
  `integrations/mail/locale-overrides.json`. It changes only those texts in place and fails the build
  if upstream changed one of them.
- `tools/prepare_mail.py` also applies `integrations/mail/source-patches.json` to the JMAP client.
  When a draft is saved again or sent, the replaced draft moves to Trash instead of being
  destroyed: the server refuses the destroy, and without this every version stayed in Drafts. Each
  replaced snippet must occur exactly once upstream, or the build fails (register WEBMAIL-4).

**Only our own clients (P18).** People use mail only in the webmail and in our phone app, signed in through the sign-in service. The set-up enforces this at every run (`restrict_people`):

- no IMAP, POP3 or ManageSieve service, and no SMTP except port 25 (and 465 for the sender-only service accounts);
- the built-in User role, which people hold, is denied those protocols and the making of app passwords, API keys or a password (added to its denials, next to mail retention's);
- people's accounts hold none.

`extra_client_ids` in the private profile accepts further clients' sign-ins next to the webmail's (`client_id`). The phone app needs none: it signs in through the webmail's own client (below). The renderer refuses to publish the other mail apps' ports. The webmail hides its "Security" settings page. Register entry MAIL-6.

## The phone app (P148, P149; owner, 1 December 2026)

The app has a small JMAP client of its own (no library). What the server side gives it:

- **Sign-in:** the app signs in through the same sign-in client as the webmail (`office-mail`), because the mail
  server accepts one issuer (`lenientIssuerMatch: False`). It comes back through the verified https App Link
  `https://<ERP host>/app/mail-signed-in`, on the ERP's host where `/.well-known/assetlinks.json` is served
  (P134). Scopes `openid email profile offline_access office_mail`; PKCE S256; no `password` grant on any client.
  On the test site, `app_return_host` (the test ERP's https address) in the private profile of
  `integrations/authentik/configure_test_clients.py` adds the same path to the test mail client.
- **The mail address** for the app (the JMAP session `https://<mail host>/.well-known/jmap`) goes only into the
  app's private build settings, never into this repository.
- **Mailboxes are shared** in the present setup (owner, 26 November 2026): a person reaches one or more mailboxes,
  which may be group accounts. The JMAP session lists every account the person reaches; the app shows each.
- **Limits** are the mail server's, read from the JMAP session as the webmail reads them: `maxSizeUpload` (core) and
  `maxSizeAttachmentsPerEmail` (mail). On the test server both are 50 000 000 bytes (Stalwart's defaults, read on
  1 December 2026). "Save to phone" for attachments is an admin setting of the app (P141, default off).
- **Delete** moves mail to Trash, and a replaced draft is moved to Trash; nothing is destroyed (mail retention above).
  The app does the same.
- **Alerts (P149):** the mail server posts two events to the ERP as a signed webhook (register MAIL-8): new mail from
  outside (`message-ingest.ham`) and changed mail (`jmap.method-call` with `Email/set`, for example read in the
  webmail). The ERP sends the phones of everyone who reaches that mailbox the kind `mail` or `read` and the mailbox's
  JMAP account ID, nothing else: no sender, no subject, no text (`erpnext_drive_integrations/notifications/mail.py`).
  The phone then asks the mail server what is new, as the signed-in person.

### Setting up the alerts (test first, then production)

1. Make a key of at least 32 random characters in a file on the mail host and the same key in a file on the ERP
   host, each readable by the service's own user only and outside any folder that is backed up or copied to test.
2. Make a mail-server account for the ERP that may only list accounts: a role with only `sysAccountGet`, an account
   with that role and an app password. Keep its `login:secret` in a file on the ERP host, as in step 1.
3. Mail profile (`stalwart_bootstrap.py`): `alerts` with `url` (the ERP method
   `/api/method/erpnext_drive_integrations.notifications.mail.stalwart_events`, as the mail server reaches the ERP
   on the internal network, never through the public sign-in gate), `site` (the ERP site name, sent as
   `X-Frappe-Site-Name`) and `signature_key_file`. Run the set-up; it restarts the mail server when the webhook
   changes.
4. ERP site config: `cloud_mail_alerts` with `signature_key_file`, `jmap_url` (the mail server's address as the ERP
   reaches it) and `account_reader_file`; and, when people's mail logins are not their own addresses,
   `cloud_mail_logins` ({ERP user: mail login}, the same table as the sign-in service's mail scope).
5. Check: mail from outside to a made-up mailbox rings the test phone; reading it in the webmail clears its count.

The admin switches (Notification Service Settings): "Alert phones about new mail" (on) and "Silent outside the day
window" (on). `cloud_features: {"mail_alerts": false}` switches it off for the site.

## Tests

- `tests/test_rebuild_templates.py`
- `tests/test_mail_retention.py` (retention tool against a fake server, webmail texts and policy)
- `tests/test_mail_clients_only.py`
- `tests/test_mail_alerts.py` (the alert webhook's set-up; the alerts themselves are the notification service's)
- `tests/test_signin_clients.py` (the mail sign-in client, also for the phone app)

Run all suites offline with `python tools/run_unit_tests.py` in the matching ERP Python environment.

## Licenses

- Bulwark Webmail — AGPL-3.0-only (see integrations/mail/LICENSE.upstream and NOTICE.upstream) — https://github.com/bulwarkmail/webmail
- Stalwart Mail Server — AGPL-3.0 (or commercial SEL) — https://github.com/stalwartlabs/stalwart

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md). This module's own code: open-source license not yet chosen by the owner (P35).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).

Test-site marker: on hostnames starting with `test.` or `test-` (enforced by the renderer) this module shows the shared TEST SITE marker, a 3px striped top line with a small tab, top window only, no layout space. Mail: `components/cloud-test-marker.tsx` in the main layout (image rebuild needed).
