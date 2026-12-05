# Files and links

One home for files and the links that replace copies (owner, 4 December 2026; P181, P182, P17, P20).

**Built (5 December 2026, server side, not yet on the test site, off unless switched on):** our own link page
(P182) and the two Drive file functions under it (P181); a file in a mail as a link, documents mailed from the
ERP carrying links, files attached to ERP records kept in Drive, and the full copy by mail for a legal reason
(P17, P20). **Planned, not built:** chat files in Drive, Telegram, the screens in the Desk and the phone app, the
locked sent version, incoming mail attachments through Paperless, moving existing ERP attachments to Drive. Each
part below says which it is.

## 1. What it is for, and who uses it

| Role | Uses it for |
|:--|:--|
| Everyone who sends a file (in chat, mail, ERP or Telegram) | sending a link instead of a copy (built: a link to a file in a project's Drive space, for people with a maker role) |
| The recipient (outside or inside the company) | opening the link page, passing the one-time code for a sensitive file, downloading |
| The maker, and the admin | seeing who opened and downloaded, and withdrawing a link |
| A person who mails a document from the ERP | the mail carries links to the document's PDF and its Drive-kept attachments (built) |
| A person who attaches a file to an ERP record of a listed type | the file is kept in Drive; the record shows it as before (built) |
| Admin | the settings: how long links last, downloads, the code, limits, who may make links, sensitive words, the notice; the record types kept in Drive, our own mail domains and the legal reasons for a full copy |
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
7. **Mail and ERP records (P17, P20):** follow the SOP
   [ERP attachments in Drive and links in ERP mail](../sop/erp-attachments-and-mail-links.md): switch on
   `cloud_features.erp_mail_links`, then list the record types in `erp_record_types`. For full copies, fill
   `company_mail_domains` and, with the lawyer, `legal_reasons`
   ([legal copy by email](../sop/legal-copy-by-email.md)); while either is empty no full copy is possible.
8. Planned, when built: the keeping period of sent versions (default 7 years).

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

**Built: a file in a mail being written (P17).**
1. In a mail client, the person picks a Drive file they may read and names the mail's recipients (`mail_links`).
2. An ordinary file gets one link for the mail's recipients. A sensitive file, or one the sender asks a code for,
   gets one link for each recipient: the code goes to that recipient's own address.
3. The answer carries each address and the validity line, and both as ready lines for the mail. The link keeps
   that it went by mail, and to whom.

**Built: a document mailed from the ERP (P17, P20).**
1. In the Desk, a person opens a record's mail dialog, ticks attachments and "attach document print", and sends.
2. Every ticked attachment that is kept in Drive is taken off the mail and goes as a link under the text. With
   `erp_mail_print_as_link` on (default), the document's PDF is made, kept in Drive with the record as a "Sent
   document", and goes as a link too.
3. A file still on the ERP's disk stays attached as before.
4. The recipient opens the link page as above; a salary, bank or ID document asks for the one-time code.

**Built: a file attached to an ERP record (P20).**
1. A person attaches a file to a saved record of a type on the admin's list, in the Desk's attachment dialog.
2. The file is written to Drive (the company space "ERP records", folder `<record type>/<record>/`) and the
   record keeps a pointer: the place in Drive, the name, the size and the SHA-256. Nothing is kept on the ERP's
   disk. The record's attachment list shows the file as before.
3. Opening it checks that the person may read the record, reads the file from Drive, compares it with the
   pointer and hands it over as a download.
4. Deleting it in the Desk takes it off the record; the file stays in Drive.

**Built: a full copy by mail (P17).** Only to recipients outside the company, with a reason from the admin's
list and a note; it is recorded (Full Copy Record). See the SOP.

**Exceptions (built, mail and ERP records):**
- A sensitive file and a hidden (Bcc) recipient: refused (`sensitive_bcc`); send that person their own mail.
- More recipients or files than one mail allows: refused; send it in parts.
- A person names a file of a record they may not read, or mails a record they may not mail: refused, nothing is
  sent.
- The file in Drive is no longer the one that was attached: not handed over (`file_changed`); tell the admin.
- Drive cannot be reached: the attachment, or the mail, is refused with "try again"; nothing half-done is kept
  on the record.
- A record type that is not listed, a field's own file, a file attached before the record is first saved: Frappe
  keeps it on the ERP's disk as before.

**Ways a full copy can still leave (not closed yet):**
- **Mail written in the webmail or the phone app's mail client.** The webmail's Files picker still attaches the
  file itself (up to 25 MB), and nothing on the mail server refuses an attachment. The call `mail_links` is there
  for both clients to use; using it is their screens' work.
- **Other mails the ERP sends.** Only the Desk's mail dialog is covered. Notifications that attach a print,
  scheduled reports by mail, payslip mails and any other code that sends mail with a file do not pass through it.
  Frappe's setting "attach a view link" adds its own public link to a print.
- **Files that are still on the ERP's disk** stay attached to a mail: record types not on the list, attachments
  from before, a field's own file, a file attached before the record was first saved.
- **By hand.** A person who may read a file can download it and attach it to any mail.
- **Other links.** Drive's own public links, and Frappe's public files, are not switched off by this work.

**Planned, not built:**
1. A person attaches or receives a file in chat, mail, ERP or Telegram. The original is saved to Drive; documents
   are processed by Paperless (a picture only when ticked "This is a document").
2. The app where it was shared keeps a link, and for a picture a small preview.
3. Sending it on creates a link per recipient on our page, with the validity line under it.
4. Staff sign in as usual instead of using a code.
5. The send record and the locked sent version stay for the keeping period after the link ends.

Planned exceptions: without signal a file waits encrypted on the phone for at most one day; a deleted chat
message leaves the file in Drive.

## 4. The rules (logic)

| Rule | Decided | State |
|:--|:--|:--|
| Drive is the one home; links, not copies | owner, 4 December | the Drive file functions are built; the rest is planned |
| Full documents by mail only where legally required; not negotiable | owner | built for the ERP's mail dialog and as a call for mail clients; see "Ways a full copy can still leave" |
| Every size goes as a link in mail; small signature images stay | owner; images: agent proposal | built as a call (`mail_links`) and for the ERP's mail dialog; the mail clients' screens are planned. Images inside a mail's text are not touched |
| Mails the ERP sends follow the same rule | owner | built for the Desk's mail dialog (`cloud_features.erp_mail_links`); other mails of the ERP are open |
| In a mail, an ordinary file gets one link for the mail's recipients; a file with a code gets one link for each recipient, and none for a hidden recipient | agent default, 5 December (the plan said one link per recipient; recipients of one mail read the same text) | built |
| The PDF of a mailed ERP document goes as a link too, kept in Drive as what was sent; the admin may leave it attached (`erp_mail_print_as_link`) | agent default, 5 December | built |
| A document mailed from the ERP needs the ERP's permission to mail the record, not a maker role; its links count apart (`erp_mail_links_per_person_day`) | agent default, 5 December | built |
| A full copy: outside recipients only, a reason from the admin's list, a note; recorded | agent proposal, owner "go" (4 December) | built; the reasons wait for the lawyer, so the list starts empty |
| Who is outside: an address whose domain is none of `company_mail_domains` | agent default, 5 December | built |
| Files attached to ERP records live in Drive; the record keeps a pointer | owner (P20) | built for the record types in `erp_record_types` (the list starts empty); existing attachments are not moved |
| ERP files sit in one company space that only the store's account reaches, in `<record type>/<record>/`; they are read only through the ERP record's permission | agent default, 5 December | built |
| A file changed in Drive after it was attached is not handed over | agent default, 5 December | built |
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
| Mail and ERP records: the rules, without Frappe | `erpnext_drive_integrations/file_links/mail_rules.py` |
| Links for a mail; the full copy | `erpnext_drive_integrations/file_links/mail_links.py` |
| A document mailed from the ERP | `erpnext_drive_integrations/file_links/erp_mail.py` |
| ERP attachments in Drive | `erpnext_drive_integrations/file_links/erp_files.py` |
| Records | **File Link**, **File Link Event** (the download record), **File Link Settings**, **Drive Attachment** (the pointer), **Full Copy Record** |
| Routes | `deployment/config/proxy/cloud-native-clients.yaml` (`cloud-native-file-link-*`) |
| Tests | `tests/test_file_links.py`, `tests/test_mail_erp_links.py` |
| Upstream register | DRIVE-7b, FRAPPE-14, FRAPPE-37, FRAPPE-38, FRAPPE-39 in `docs/upstream-customizations.md` |
| Module README | `erpnext_drive_integrations/file_links/README.md` |

**Calls.** Signed in (`erpnext_drive_integrations.file_links.api`): `make` (POST, with a request ID), `mine`
(GET), `revoke` (POST, with a request ID), `record` (GET). Open, POST only
(`erpnext_drive_integrations.file_links.public`): `look`, `send_code`, `download`. Mail (signed in, `api`):
`mail_links` and `mail_full_copy` (POST, with a request ID). ERP records (signed in,
`erpnext_drive_integrations.file_links.erp_files`): `attach` (POST, through Frappe's upload call), `attachments`
(GET), `read` (GET). In front of Frappe's own calls: `erp_files.upload_file` and `erp_mail.make`, which takes
Frappe's arguments and `legal_copy`, `legal_reason`, `legal_note`. What each takes and answers is in the module
README.

**Refusal codes.** Signed-in calls: `not_available`, `not_signed_in`, `not_allowed`, `rate_limited`, `no_access`,
`path_invalid`, `file_not_found`, `file_too_large`, `drive_unavailable`, `for_whom_needed`, `email_invalid`,
`email_needed`, `contact_not_found`, `days_out_of_range`, `downloads_out_of_range`, `not_found`, `not_open`. Open
calls (answered as `{ok: false, code, message}`): `not_available`, `rate_limited`, `link_not_found`, `link_ended`,
`link_revoked`, `link_locked`, `download_limit`, `code_needed`, `code_expired`, `wrong_code`, `code_not_needed`,
`mail_failed`, `file_changed`, `file_gone`, `file_too_large`, `drive_unavailable`. Mail and ERP records, besides
those of the signed-in calls: `recipients_needed`, `too_many_recipients`, `too_many_files`, `sensitive_bcc`,
`legal_copy_not_set_up`, `legal_reason_needed`, `legal_note_needed`, `legal_copy_inside`,
`record_type_not_listed`, `record_not_found`, `file_needed`.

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
| `mail_recipients_max` | 20 | 1 to 100 | admin |
| `mail_files_max` | 10 | 1 to 50 | admin |
| `erp_mail_links_per_person_day` | 500 | 1 to 10000 | admin |
| `erp_attachment_max_mb` | 25 | 1 to 2000 | admin |
| `erp_attachments_per_person_day` | 200 | 1 to 5000 | admin |
| `erp_mail_print_as_link` | on | on / off | admin |
| `erp_record_types` | empty | at most 200 existing record types | admin |
| `company_mail_domains` | empty | at most 20 domains | admin |
| `legal_reasons` | empty | at most 30 lines | admin, with the lawyer |
| `cloud_features.file_links` (site config) | off | on / off | admin, on the server |
| `cloud_features.erp_mail_links` (site config) | off | on / off | admin, on the server |

Open: Paperless's second copy and the folder and permission rules per source (P181).

Open: the pinned oCIS offers no call we know of that locks one version of a file for a keeping period, so the sent version is not locked yet; until it is, a changed file is refused and the proof is the fingerprint (P182).

Open: the legal reasons for a full copy wait for the lawyer; until the admin lists them no full copy is possible (P17).

Open: whether a link in a mail to several recipients should be one each also for ordinary files (it would show
every recipient's link to all of them, or need one mail per recipient) (P17).

Open: incoming mail attachments through Paperless, and Paperless reading ERP attachments (P17, P20).

Open: how long network addresses are kept, and the notice's wording, wait for the lawyer; nothing is deleted yet (P182).

Open: the visitor's real address through our proxies is taken as the ERP reports it and must be checked on the test site (P182).

## 6. SOPs and related guides

SOPs [sending a file by link](../sop/file-links.md), [legal copy by email](../sop/legal-copy-by-email.md),
[ERP attachments in Drive and links in ERP mail](../sop/erp-attachments-and-mail-links.md). Guides [chat](chat.md), [mail](mail.md), [Drive](drive-and-work-photos.md),
[documents](documents-dms.md).

AI-assisted by Claude Code.
