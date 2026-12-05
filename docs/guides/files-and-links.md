# Files and links

One home for files and the links that replace copies (owner, 4 December 2026; P181, P182, P17, P20).

**Built (5 December 2026, server side, not yet on the test site, off unless switched on):** our own link page
(P182) and the two Drive file functions under it (P181). **Planned, not built:** chat files in Drive, links in
mail, ERP attachments as links, Telegram, the screens in the Desk and the phone app, the locked sent version, the
legal copy by mail. Each part below says which it is.

## 1. What it is for, and who uses it

| Role | Uses it for |
|:--|:--|
| Everyone who sends a file (in chat, mail, ERP or Telegram) | sending a link instead of a copy (built: a link to a file in a project's Drive space, for people with a maker role) |
| The recipient (outside or inside the company) | opening the link page, passing the one-time code for a sensitive file, downloading |
| The maker, and the admin | seeing who opened and downloaded, and withdrawing a link |
| Admin | the settings: how long links last, downloads, the code, limits, who may make links, sensitive words, the notice |
| Owner | the one-time code's minutes and tries (security numbers) |

## 2. Setting it up from scratch

1. **Drive and the store's account** are set up as in [Drive and work photos](drive-and-work-photos.md) (site
   config `drive_store`). The link page reads files with that account; nothing new is added to it.
2. **Mail:** the site can send mail (the one-time code goes by mail).
3. **Proxy:** the four routes `cloud-native-file-link-*` of `deployment/config/proxy/cloud-native-clients.yaml`
   are on the proxy: `GET /file-link` and `POST` `look`, `send_code` and `download` of
   `erpnext_drive_integrations.file_links.public` pass without a sign-in; nothing else does.
4. **Migrate**, then open **File Link Settings** in the Desk (admin): set the link life (default 30 days), the
   downloads (default 5), who may make links (`maker_roles`), the sensitive words and the notice. The lawyer
   confirms the notice's wording. The owner sets the code's minutes and tries (defaults 10 and 5).
5. **Switch it on:** site config `cloud_features.file_links` = `true` (private profile), render and redeploy
   the ERP stack. Until then every call answers `not_available`.
6. **Check on the test site before production:** a file in a project's Drive space; make a link; open it in a
   private browser window; download; then an ended, a revoked and a used-up link, a sensitive file with its code,
   and a file changed after the link was made. See the SOP [sending a file by link](../sop/file-links.md).
7. Planned, when built: the keeping period of sent versions (default 7 years) and the legal reasons for a full
   copy by mail.

## 3. The workflow

**Built: a link to a file in Drive.**
1. A person with a maker role names a file in one of their own site folders of a project's Drive space, says who
   it is for, and optionally the recipient's mail address, the days, the downloads and "always the latest"
   (`make`). The business system reads the file once for its SHA-256 and size and writes the link. The answer
   carries the address (`https://<ERP host>/file-link#<secret>`) and the line "This link is valid for 30 days,
   until <date>."
2. The person sends the address to the recipient themself (mail, chat). One link is for one recipient.
3. The recipient opens the address. The page shows the file's name and size, until when the link is valid, and
   the notice that openings and downloads are recorded.
4. For a sensitive file (or when the maker asked), the recipient presses "Send me the code", gets a 6-digit code
   by mail at the address on the link, and types it.
5. The recipient presses Download. The business system checks the link and the code, reads the file from Drive
   with the store's account, checks its fingerprint against the proof, and hands it over.
6. The maker (or the admin) reads the download record (`record`) and may withdraw the link (`revoke`).

**Exceptions (built):**
- The link's time has passed, it was withdrawn, or its downloads are used up: the page says so and hands nothing
  over. The maker makes a new link.
- A wrong code is counted; after `code_tries` wrong codes in a row the link locks for good. The maker makes a new
  link.
- The file was changed in Drive after the link was made: refused (`file_changed`), unless the link says "always
  the latest". The maker makes a new link for the new version.
- The file was moved or deleted in Drive, or Drive cannot be reached: the page says so; nothing is counted.
- A request sent twice (a lost answer) makes one link: the same request ID answers the same link.

**Planned, not built:**
1. A person attaches or receives a file in chat, mail, ERP or Telegram. The original is saved to Drive; documents
   are processed by Paperless (a picture only when ticked "This is a document").
2. The app where it was shared keeps a link, and for a picture a small preview.
3. Sending it on creates a link per recipient on our page, with the validity line under it.
4. Staff sign in as usual instead of using a code.
5. The send record and the locked sent version stay for the keeping period after the link ends.

Planned exceptions: a full copy by mail only where legally required (SOP); without signal a file waits encrypted
on the phone for at most one day; a deleted chat message leaves the file in Drive.

## 4. The rules (logic)

| Rule | Decided | State |
|:--|:--|:--|
| Drive is the one home; links, not copies | owner, 4 December | the Drive file functions are built; the rest is planned |
| Full documents by mail only where legally required; not negotiable | owner | planned |
| Every size goes as a link in mail; small signature images stay | owner; images: agent proposal | planned |
| Chat files only in Drive; other upload routes refused | owner; refusal: agent proposal, owner "go" | planned |
| ~~Chat server keeps chat photos~~ (29 November) | replaced 4 December | |
| ~~Mail links only over 200 KB~~ (24 November) | replaced 4 December | |
| Videos at most 60 seconds, 720p | P106 | planned |
| Every link expires, inside too; default 30 days, at most 365 by setting | owner; numbers: agent proposal | built |
| The validity line ("valid for N days, until <date>") | owner; the date: agent | built in the answer (`valid_text`); putting it into mail and chat is planned |
| IP address, time and browser recorded, and said on the page above the Download button | owner | built; the wording and the keeping time wait for the lawyer (P182) |
| No password for ordinary files, a one-time code for sensitive ones | owner | built; the code goes by mail only (Telegram is planned) |
| A sensitive file is one whose name or folder carries a word of the admin's list; its code cannot be switched off | agent default, 5 December | built |
| Code valid 10 minutes, 5 tries, then the link locks for good | agent proposal, owner "go"; the lock for good: agent default, 5 December | built |
| One link per recipient | agent proposal, owner "go" | built |
| A link allows 5 downloads by default | agent default, 5 December | built |
| The proof is the SHA-256 and size when the link was made, checked before every download; a changed file is refused; "always the latest" is the maker's choice per link, off by default | agent default, 5 December | built |
| The download record is written once and never changed or deleted | owner (the send record nobody can edit) | built |
| The file passes through the business system; Drive's address and token never reach the visitor; Drive's own public links and their passwords are not used | agent default, 5 December | built |
| The secret is in the address's fragment and kept only as a keyed hash | agent default, 5 December | built |
| Who may make links is a list of roles (default: admin, HR Head, Accounts Manager), and only for a file the person may read | agent default, 5 December | built |
| Locked sent version kept 7 years | agent proposal, owner "go" | planned: see the open point below |

## 5. In the code

| Part | Where |
|:--|:--|
| The rules, without Frappe | `erpnext_drive_integrations/file_links/rules.py` |
| The service | `erpnext_drive_integrations/file_links/service.py` |
| Signed-in calls (Desk, phone app) | `erpnext_drive_integrations/file_links/api.py` |
| The page's open calls | `erpnext_drive_integrations/file_links/public.py` |
| The page | `erpnext_drive_integrations/www/file_link.html`, route `/file-link` |
| A file in Drive: `resolve`, `stream`, `fingerprint` (P181) | `erpnext_drive_integrations/file_links/drive_files.py` |
| Records | **File Link**, **File Link Event** (the download record), **File Link Settings** |
| Routes | `deployment/config/proxy/cloud-native-clients.yaml` (`cloud-native-file-link-*`) |
| Tests | `tests/test_file_links.py` |
| Upstream register | DRIVE-7b, FRAPPE-14, FRAPPE-37 in `docs/upstream-customizations.md` |
| Module README | `erpnext_drive_integrations/file_links/README.md` |

**Calls.** Signed in (`erpnext_drive_integrations.file_links.api`): `make` (POST, with a request ID), `mine`
(GET), `revoke` (POST, with a request ID), `record` (GET). Open, POST only
(`erpnext_drive_integrations.file_links.public`): `look`, `send_code`, `download`. What each takes and answers is
in the module README.

**Refusal codes.** Signed-in calls: `not_available`, `not_signed_in`, `not_allowed`, `rate_limited`, `no_access`,
`path_invalid`, `file_not_found`, `file_too_large`, `drive_unavailable`, `for_whom_needed`, `email_invalid`,
`email_needed`, `contact_not_found`, `days_out_of_range`, `downloads_out_of_range`, `not_found`, `not_open`. Open
calls (answered as `{ok: false, code, message}`): `not_available`, `rate_limited`, `link_not_found`, `link_ended`,
`link_revoked`, `link_locked`, `download_limit`, `code_needed`, `code_expired`, `wrong_code`, `code_not_needed`,
`mail_failed`, `file_changed`, `file_gone`, `file_too_large`, `drive_unavailable`.

**Settings** (File Link Settings; the admin, except where it says owner):

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `link_days` | 30 | 1 to 365 | admin |
| `link_days_max` | 90 | 1 to 365 | admin |
| `downloads` | 5 | 1 to 100 | admin |
| `downloads_max` | 20 | 1 to 1000 | admin |
| `code_minutes` | 10 | 5 to 60 | owner |
| `code_tries` | 5 | 3 to 10 | owner |
| `codes_per_link_hour` | 5 | 1 to 20 | admin |
| `looks_per_address_hour` | 60 | 10 to 600 | admin |
| `looks_per_link_hour` | 60 | 10 to 600 | admin |
| `downloads_per_address_hour` | 20 | 5 to 200 | admin |
| `downloads_per_link_hour` | 20 | 5 to 200 | admin |
| `links_per_person_day` | 50 | 1 to 1000 | admin |
| `max_file_mb` | 100 | 1 to 2000 | admin |
| `maker_roles` | System Manager, HR Manager, Accounts Manager | 1 to 20 existing roles | admin |
| `sensitive_words` | ID, salary and bank words (see the README) | at most 100 lines | admin |
| `notice` | the recording notice | one line, at most 500 characters | admin, with the lawyer |
| `cloud_features.file_links` (site config) | off | on / off | admin, on the server |

Open: Paperless's second copy and the folder and permission rules per source (P181).

Open: the pinned oCIS offers no call we know of that locks one version of a file for a keeping period, so the sent version is not locked yet; until it is, a changed file is refused and the proof is the fingerprint (P182).

Open: how long network addresses are kept, and the notice's wording, wait for the lawyer; nothing is deleted yet (P182).

Open: the visitor's real address through our proxies is taken as the ERP reports it and must be checked on the test site (P182).

## 6. SOPs and related guides

SOPs [sending a file by link](../sop/file-links.md), [legal copy by email](../sop/legal-copy-by-email.md)
(planned). Guides [chat](chat.md), [mail](mail.md), [Drive](drive-and-work-photos.md),
[documents](documents-dms.md).

AI-assisted by Claude Code.
