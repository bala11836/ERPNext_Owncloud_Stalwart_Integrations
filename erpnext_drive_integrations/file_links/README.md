# Our own link page (`file-links`, P182), Drive files for the business system (P181), and files in mail and on ERP records (P17, P20)

Links to files in Drive that end, allow a number of downloads, may ask for a one-time code, keep a download
record nobody can change, and prove what was sent. A file goes out by mail as a link, a document mailed from the
ERP carries links, and a file attached to an ERP record lives in Drive (see "Files in mail and on ERP records"
below). **Off unless switched on.**

## Purpose

Owner (4 December 2026): Drive is the one home of every file; chat, mail, ERP records and outside rooms keep a
link, not a copy. Links therefore have to end, work without a password, and still prove later what they pointed
at. This module is the server side of that:

- **A link record** (File Link): which Drive file (its space, path and Drive id, never its content), who made it,
  for whom (free text, optionally a Contact), through which app, when it ends, how many downloads it allows,
  whether it asks for a one-time code, and its state (`Open`, `Ended`, `Revoked`, `Locked`). The link's secret is
  random (256 bits), sits in the fragment of the address and is kept only as a keyed hash, with a seed that is
  useless without the site's key.
- **Our own link page** (`/file-link#<secret>`, `www/file_link`): shows the file's name and size and the end
  date, says that openings are recorded, asks for the one-time code when the link needs one, and hands the file
  over. The file is read from Drive by the business system with the photo store's Drive account and passed on, so
  Drive's address and token never reach the visitor. No sign-in. Neutral look: the portal's branding files are
  under `/assets/`, which the proxy does not open to visitors.
- **The download record** (File Link Event): one row for every look, every code sent or typed wrong, every
  download and every refused download, with the time, the visitor's network address as the proxy gives it, the
  browser's user agent cut to 200 characters, whether the code was right, and for a download the SHA-256 and size
  of what was handed over. A row is written once and never changed or deleted.
- **Proof of what was sent:** the file's SHA-256 and size when the link was made (with Drive's own version mark
  and checksums beside them). At every download the file is read again and fingerprinted before a single byte is
  handed over; a file changed since the link was made is refused (`file_changed`). A link made with
  `always_latest` hands over the current version instead, and the record keeps the fingerprint of what was
  really handed over. The default is the exact version.
- **P181's server part:** `drive_files.resolve(space_id, path)` (space, path, Drive id, name, size, Drive's
  checksums and version mark) and `drive_files.stream(space_id, path)` (the bytes in pieces). Chat, mail, ERP
  attachments and Telegram will call these to keep links instead of copies.

## Contents

- `erpnext_drive_integrations/file_links/**`: `rules.py` (the rules, without Frappe), `service.py` (the site),
  `api.py` (signed-in calls), `public.py` (the page's open calls), `drive_files.py` (P181), `guards.py`,
  `hooks.py`, the record types. For mail and ERP records: `mail_rules.py` (the rules, without Frappe),
  `mail_links.py` (links for a mail, the full copy), `erp_mail.py` (a document mailed from the ERP),
  `erp_files.py` (attachments in Drive), and the record types Drive Attachment and Full Copy Record.
- `erpnext_drive_integrations/www/file_link.*`: the page.
- `tests/test_file_links.py`, `tests/test_mail_erp_links.py`
- Routes: `deployment/config/proxy/cloud-native-clients.yaml` (`cloud-native-file-link-*`).

### Calls for the Desk and the phone app (`erpnext_drive_integrations.file_links.api`, signed in)

| Call | Takes | Answers |
|---|---|---|
| `make` (POST) | `project`, `path` (a file in one of the person's own site folders of the project's Drive space), `for_whom`, optional `recipient_email`, `contact`, `days`, `downloads`, `needs_code`, `always_latest`, `through` (Desk, Phone app, Mail, Chat, Telegram, Other), `request_id` | `{link, state, address, valid_until, valid_text, file_name, size, sha256, downloads_allowed, downloads_used, needs_code, always_latest, ...}`. `address` is what the recipient opens; `valid_text` is the line that goes under it ("This link is valid for 30 days, until 4 January 2027."). Once per request ID; the kept answer never holds the address. |
| `mine` (GET) | `start` | `{links, more}`: my links, newest first, 30 at a time; an open link carries its `address`. |
| `revoke` (POST) | `link`, `request_id` | `{code: done, link, state: revoked}`. The maker or the admin. |
| `record` (GET) | `link`, `start` | `{link, events, more}`: the download record, oldest first, 200 at a time. The maker or the admin. |

A person makes a link only when they hold one of the roles in `maker_roles` **and** may read the file: today
that is the photo store's rule (the folders of their own sites in the project's Drive space,
`drive_store.api.project_folders`), because project spaces are the only part of Drive the business system
reaches.

### The page's open calls (`erpnext_drive_integrations.file_links.public`, POST, no sign-in)

| Call | Takes | Answers |
|---|---|---|
| `look` | `token` | `{ok: true, name, size, valid_until, needs_code, sent_to, downloads_left, always_latest, notice}` |
| `send_code` | `token` | `{ok: true, sent_to, minutes}`; mails a 6-digit code to the recipient's address on the link |
| `download` | `token`, `code` | the file, always as a download (`application/octet-stream`, attachment) |

A refusal of an open call is an ordinary answer `{ok: false, code, message}`, so the record's row and the count
of wrong codes are saved with it.

### Refusal codes

- Signed-in calls: `not_available` (the switch is off), `not_signed_in`, `not_allowed` (no maker role),
  `rate_limited`, `no_access` (a file the person may not read), `path_invalid`, `file_not_found`,
  `file_too_large`, `drive_unavailable`, `for_whom_needed`, `email_invalid`, `email_needed` (a link with a code
  needs the recipient's address), `contact_not_found`, `days_out_of_range`, `downloads_out_of_range`, `not_found`
  (not this person's link), `not_open` (already revoked or ended), and the request log's (`request_id_needed`,
  `request_id_invalid`, `request_id_mismatch`).
- Open calls: `not_available`, `rate_limited`, `link_not_found` (the same for every wrong secret), `link_ended`,
  `link_revoked`, `link_locked`, `download_limit`, `code_needed`, `code_expired`, `wrong_code` (with
  `tries_left`), `code_not_needed`, `mail_failed`, `file_changed`, `file_gone`, `file_too_large`,
  `drive_unavailable`.

## Files in mail and on ERP records (P17, P20; built 5 December 2026, server side)

Owner (4 December 2026): every document goes by mail as a link, whatever its size; a full copy only where the law
requires it; mails the ERP sends follow the same rule; files attached to ERP records are kept in Drive and linked
from the record.

### A file in a mail being written (`api.mail_links`, POST, signed in)

Takes `project` and `path` (a file in one of the person's own site folders of the project's Drive space) or
`attachment` (a Drive-kept file of an ERP record the person may read); `to`, `cc`, `bcc` (lists or
comma-separated text); optional `days`, `downloads`, `needs_code`; `request_id`. Answers
`{links: [{link, address, valid_text, valid_until, file_name, size, needs_code, for}], text, html}`: `text` and
`html` are the lines to put into the mail (the file, its address, and the validity line "This link is valid for 30
days, until 4 January 2027."). The person holds a maker role and may read the file.

- An ordinary file gets **one link for the mail's recipients** (they all read the same mail).
- A sensitive file, or one whose sender asks for the code, gets **one link for each recipient**, because the
  one-time code goes to that recipient's own address. A hidden (Bcc) recipient gets none (`sensitive_bcc`).
- Each link keeps what it was sent through (`Mail`), its recipients, and the ERP record when there is one.

### A document mailed from the ERP (`erp_mail.make`)

Stands in front of Frappe's call for a mail written in the Desk (register FRAPPE-39). It works only while
`cloud_features.erp_mail_links` is `true` as well; otherwise the call is Frappe's own.

- A Drive-kept attachment is taken off the mail and goes as a link under the mail's text, with the validity line;
  a sensitive one with a link and a code for each recipient.
- The document's own PDF: with `erp_mail_print_as_link` on (default) it is made at once, kept in Drive with the
  record (kind `Sent document`) and sent as a link; with it off, Frappe attaches it as before.
- A file that is still on the ERP's disk stays attached as before.
- The sender needs the ERP's permission to mail the record and to read each file's record; no maker role.
- The mail's text, with the links' addresses, is kept by Frappe (the Communication on the record, the mail
  queue): whoever may read the record may read it.

### A full copy for a legal reason (`legal_copy`, `legal_reason`, `legal_note` on the ERP's mail call; `api.mail_full_copy` for a mail client)

Allowed only when every recipient is outside the company (`company_mail_domains`), the reason is on the admin's
list (`legal_reasons`) and there is a note of 5 to 500 characters. Both lists start empty, so no full copy is
possible until the admin fills them with the lawyer. The **Full Copy Record** keeps who, to whom, with which
record, the reason, the note and every file's size and SHA-256; nothing changes or deletes it. From the ERP the
Drive-kept files are then attached in full; a mail client attaches the file itself after the call recorded it.

### Files attached to ERP records (`erp_files`, signed in)

| Call | Takes | Answers |
|---|---|---|
| `upload_file` (Frappe's own address, register FRAPPE-38) | Frappe's upload form | for an existing record of a type in `erp_record_types` the file goes to `attach`; anything else is Frappe's upload, unchanged |
| `attach` (POST; called by Frappe's upload with the file) | `doctype`, `docname` | `{name, file_name, file_url, is_private, attachment, size, sha256}`: what the Desk expects of a file row |
| `attachments` (GET) | `doctype`, `docname` | `{attachments: [{attachment, file_name, kind, size, sha256, file, file_url, attached_by, attached_at}]}` |
| `read` (GET) | `attachment` | the file, read from Drive and always answered as a download |

- **The pointer** (Drive Attachment): the record, the file's name, its Drive space, path and Drive id, its size
  and SHA-256, who attached it and when. The Desk's own file row is kept and carries the address of `read`, so the
  record's attachment list shows the file; nothing is written to the ERP's disk.
- **Where in Drive:** one company space, "ERP records", made on first use and reached only by the store's
  account, in the folder `<record type>/<record>/`. A file is read only through the ERP record's permission.
- **Reading back** checks that the person may read the record, reads the file from Drive, compares its SHA-256
  and size with the pointer and refuses a changed file (`file_changed`).
- A file row deleted in the Desk marks the pointer removed; the file stays in Drive.
- Not covered: a field's own file (Attach and Attach Image fields), a file attached before the record is first
  saved, files chosen from the library or by address, and existing attachments (not migrated).

### Ways a full copy can still leave (not closed by this work)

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

### Refusal codes of these calls

`not_available`, `not_signed_in`, `not_allowed`, `no_access`, `not_found`, `rate_limited`, `email_invalid`,
`recipients_needed`, `too_many_recipients`, `too_many_files`, `sensitive_bcc`, `legal_copy_not_set_up`,
`legal_reason_needed`, `legal_note_needed`, `legal_copy_inside`, `record_type_not_listed`, `record_not_found`,
`file_needed`, `file_too_large`, `file_not_found`, `file_changed`, `drive_unavailable`, and those of `make`.

## Requirements

Modules: `erp-addon-shell`, `custom-hr` (request IDs, the owner check), `drive-store` (the Drive account, its
token renewal and its access rule), `phone-app-server` (the rate-limit counters and refusal helper), `drive`.

ownCloud Infinite Scale reachable from the ERP server, with the photo store's account set up (`drive_store`). A
mail account on the site that can send the one-time code.

## Reuse

Copy this folder with `drive_store`, `phone_app` and `custom_hr`; add `file_links` to the feature list in
`hooks.py` and `File Links` to `modules.txt`; add the four routes to the proxy; run `bench migrate`; switch the
feature on.

## Configuration

Site config (key names only; values are private):

- `cloud_features.file_links`: `true` switches the feature on. Anything else, or nothing, leaves it off: the
  calls answer `not_available`, the route and the hourly job are not registered. While it is off, files already
  kept in Drive for ERP records are not read back either (they stay in Drive, with their pointers).
- `cloud_features.erp_mail_links`: `true` (together with `file_links`) makes documents mailed from the ERP carry
  links. Off otherwise. Switch it on before listing record types in `erp_record_types`: without it, Frappe cannot
  attach a Drive-kept file to a mail.
- `drive_store` (`url`, `account`, `account_id`, `token`): the photo store's Drive account, used to read the
  files. Nothing new is added to it.
- No key of its own: the keyed hashes use the site's encryption key (`encryption_key`).

Settings (Desk, **File Link Settings**, admin; limits checked on save; every change kept in the versions):

| Setting | Default | Range | What it is |
|---|---|---|---|
| `link_days` | 30 | 1 to 365 | days a new link is valid |
| `link_days_max` | 90 | 1 to 365 | the longest life a person may give one link |
| `downloads` | 5 | 1 to 100 | downloads a new link allows |
| `downloads_max` | 20 | 1 to 1000 | the most downloads a person may give one link |
| `code_minutes` | 10 | 5 to 60 | minutes a one-time code is valid (owner only) |
| `code_tries` | 5 | 3 to 10 | wrong codes in a row before the link locks (owner only) |
| `codes_per_link_hour` | 5 | 1 to 20 | one-time codes one link mails in an hour |
| `looks_per_address_hour` | 60 | 10 to 600 | openings of the page (and code requests) from one network address in an hour |
| `looks_per_link_hour` | 60 | 10 to 600 | openings of one link in an hour |
| `downloads_per_address_hour` | 20 | 5 to 200 | download tries from one network address in an hour |
| `downloads_per_link_hour` | 20 | 5 to 200 | download tries on one link in an hour |
| `links_per_person_day` | 50 | 1 to 1000 | links one person makes in a day |
| `max_file_mb` | 100 | 1 to 2000 | the largest file a link hands over, in MB |
| `mail_recipients_max` | 20 | 1 to 100 | recipients one mail may send file links to |
| `mail_files_max` | 10 | 1 to 50 | files one mail may carry as links |
| `erp_mail_links_per_person_day` | 500 | 1 to 10000 | links one person sends with ERP mails in a day (counted apart from `links_per_person_day`) |
| `erp_attachment_max_mb` | 25 | 1 to 2000 | the largest file attached to an ERP record, in MB (it passes through the server's memory) |
| `erp_attachments_per_person_day` | 200 | 1 to 5000 | files one person attaches to ERP records in a day |
| `erp_mail_print_as_link` | 1 | 0 to 1 | a tick box: on, the PDF of a mailed ERP document goes as a link; off, it stays attached |

| Setting | Default | Limits | What it is |
|---|---|---|---|
| `maker_roles` | System Manager, HR Manager, Accounts Manager | 1 to 20 existing roles, one a line | who may make links |
| `sensitive_words` | aadhaar, aadhar, pan card, passport, voter, driving licence, driving license, salary, payslip, pay slip, form 16, bank, cheque, statement | at most 100 lines of 60 characters | a file whose name or folder carries one always asks for the one-time code |
| `notice` | "We record the date, time, network (IP) address and browser of every opening and every download of this link." | one line of at most 500 characters, no `<` or `>` | the line above the Download button |
| `erp_record_types` | empty | at most 200 existing record types, one a line | the ERP record types whose attachments are kept in Drive |
| `company_mail_domains` | empty | at most 20 domains, one a line | our own mail domains; a recipient at any other is outside the company |
| `legal_reasons` | empty | at most 30 lines of 140 characters | the legal reasons for a full copy by mail (the lawyer confirms them) |

Fixed in code: the secret's length (256 bits), the code's length (6 digits), the user agent's cut (200
characters), the memory a file may use on its way through (8 MB; above that a temporary file, deleted when the
answer is sent).

## What is kept, and what is not

- Kept: the link, its proof, the download record. Nothing deletes them (no clean-up job yet: how long network
  addresses are kept is for the lawyer, P182).
- Never kept by this module: the file's content, the link's secret, the one-time code. The code necessarily
  travels in the mail to the recipient; Frappe's own mail queue keeps a sent mail until its usual clean-up. A code
  is useless without the link, ends after `code_minutes` and works once.
- Never answered, shown or logged: Drive's address, the store account's token, the file's space or path.
- Mail and ERP records: kept are the pointers, the Full Copy Records and the files in Drive (a removed
  attachment's file stays). A link's address is in the mail that carries it, so Frappe keeps it with the mail's
  text. A full copy sent from the ERP is, by its nature, a copy in the mail queue and the mail archive. A file
  written to Drive whose request then fails leaves an unused file in the ERP records space.

## Tests

- `tests/test_file_links.py` (fake Frappe; Drive stood in for at `drive_files._propfind` and `_open`, or at
  `requests`): the rules and every setting's range; a wrong, ended, revoked, locked and used-up link; the download
  count; the one-time code (sent to the address on the link, once, in its time, tries and lock); a file changed
  after the link was made, and "always the latest"; the secret and the code kept nowhere in clear; Drive's
  address, token and the file's place in no answer, page or log; a link for a file the person may not read; the
  maker roles; the record written once and never changed; the rate limits; the feature switch; the proxy routes;
  the settings record and its owner-only numbers.
- `tests/test_mail_erp_links.py` (the same fake Frappe and Drive; Frappe's mail and upload calls and its PDF
  maker stood in for): one link for a mail or one for each recipient; a sensitive file always with its code and
  never to a hidden recipient; a link or a read-back for a file or record the person may not read; a Drive-kept
  attachment never left on an ERP mail; the document's PDF as a link or attached, by the setting; the full copy
  and its record; an attached file in Drive with its pointer, and its read-back (changed, gone, Drive down); the
  upload call left to Frappe unless the record type is listed; the limits; both switches; Drive's address, token
  and the file's place in no answer, mail or log; the settings' ranges.
- **Not tested for mail and ERP records, to prove on the test site:** a mail sent from the Desk's own dialog
  (the arguments Frappe really sends, the links in the received mail); the PDF made in the request (time, the
  sender's print permission, letterheads); an upload from the Desk's attachment dialog, in pieces, and what the
  sidebar and the timeline then show (Frappe's own file row with an address under `/api/method/`, whether it
  keeps it private, the comment's link); opening an attachment from the sidebar; deleting it; a real Drive space
  made by the store's account and a file of 25 MB; a mail queued while Drive is down.
- **Not tested here, to prove on the test site:** the real Drive at the pinned version (the PROPFIND properties
  `oc:fileid` and `oc:checksums`, a streamed GET with the app token); that Frappe passes a streamed answer
  through and closes the temporary file; the page in real browsers and on a phone, with a large file; the mail
  with the code; the visitor's address through the proxies; the routes on the production proxy; a link while the
  store's token is being renewed.

## Licenses

- ownCloud Infinite Scale — Apache-2.0 — https://github.com/owncloud/ocis
- Frappe Framework — MIT — https://github.com/frappe/frappe

This module's code was written with AI assistance (Claude Code); the maintainers review and test it before use.
