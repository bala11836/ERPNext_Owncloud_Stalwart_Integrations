# Our own link page (`file-links`, P182) and Drive files for the business system (P181)

Links to files in Drive that end, allow a number of downloads, may ask for a one-time code, keep a download
record nobody can change, and prove what was sent. A file sent in chat is kept once, in Drive, and the message
keeps a link that only the people in the room open; a project's Drive space is read in the phone app through the
business system. **Off unless switched on.**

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
  checksums and version mark) and `drive_files.stream(space_id, path)` (the bytes in pieces). Chat (below) calls
  them; mail, ERP attachments and Telegram will, to keep links instead of copies. `drive_files.store` keeps a new
  file and never writes over one that is there.
- **A file sent in chat lives in Drive** (P181, P73, P106; step 3 of the plan of 4 December 2026). The message
  keeps an **inside link**: a File Link with no secret and no page, sent through "Chat", with the room it was sent
  to. A signed-in person who is in that room now opens it (the chat server is asked through the business system's
  bot); nobody else does, also not with the address. It ends like every link (`link_days`), can be withdrawn by
  its sender or the admin, and every opening writes a row of the download record with the person's name. A file
  uploaded from the phone is kept first in the room's folder: a room of a site with a project in that project's
  Drive space under `Chat (rooms)/<room address>/<year-month>/`, every other room in the company chat space
  "Chat files" under `<space>/<room>/<year-month>/` (or `Other rooms/...`). No site folder can be named
  `Chat (rooms)`, so nobody reaches a chat file by browsing the project's space.
- **A project's Drive space in the phone app** (P74). Owner, 5 December 2026: Drive accepts the app's own sign-in
  token, so a person's own files and the spaces they are a member of are read and written by the app at Drive
  itself. Project spaces belong to the photo store's Drive account and people are not members of them; the
  business system lets a person into the folders of their own sites: which projects and folders (`places`), a
  folder's listing (the photo store's `drive_store.api.files`), one file's details (`details`) and its bytes
  (`fetch`). These calls take the business system's own token, like every other call of the app.

## Contents

- `erpnext_drive_integrations/file_links/**`: `rules.py` (the rules, without Frappe), `service.py` (the site),
  `api.py` (signed-in calls), `public.py` (the page's open calls), `drive_files.py` (P181), `inside_rules.py` and
  `inside.py` (files for signed-in people: chat and a project's space), `guards.py`, `hooks.py`, the three record
  types.
- `erpnext_drive_integrations/www/file_link.*`: the page.
- `tests/test_file_links.py`, `tests/test_chat_files.py`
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

### Calls for signed-in people: a project's Drive space, and files in chat (same module, signed in)

Called with the business system's own token (the app's token for Drive is not accepted here). For the phone app's
points U4 to U7:

| Call | Takes | Answers |
|---|---|---|
| `places` (GET) | nothing | `{projects: [{project, label, has_files, folders}]}`: the projects whose Drive space I may open, each with the folders of my own sites. `has_files` is false until the project's space exists. |
| `drive_store.api.files` (GET; the photo store's call, unchanged) | `project`, `path` | the folders and files of one folder: `[{name, path, folder, size, modified, type}]`; with an empty `path`, my site folders. |
| `details` (GET) | `project`, `path` | `{project, path, name, size, modified, type, version, image, sensitive, too_large}`. `version` changes when the file does (the app's cache key); `too_large` says `fetch` will refuse it. |
| `fetch` (GET) | `project`, `path` | the file, as a download (`application/octet-stream`, attachment, `Content-Length`, `X-File-SHA256`, `Cache-Control: no-store`). The whole file; no `Range`. |
| `chat_link` (POST) | `room` (the room's Matrix ID, `!...:server`), `project`, `path`, optional `always_latest`, `request_id` | `{link, state: open, inside: true, room, room_name, file_name, size, sha256, type, image, valid_until, valid_text, always_latest, address, message}`. Nothing is copied. Once per request ID. |
| `chat_upload` (POST, multipart) | `room`, `name` (the file's name), the file in the part `file`, optional `always_latest`, `request_id` | as `chat_link`. The file is kept in the room's folder in Drive first. Once per request ID; the same ID with another file is refused (`request_id_mismatch`). |
| `chat_file` (GET) | `link`, optional `preview=1` | the file, as `fetch` answers it; with `preview=1` a 256-pixel picture made by Drive (pictures only, shown inline). |

- **The chat message.** The app posts `message` as the content of an ordinary `m.room.message`:
  `{msgtype: "m.text", body: "<name> (<size>)\n<address>\n<valid_text>", "com.unformat.file_link": {link, name,
  size, type, valid_until}}`. The app draws a file from the `com.unformat.file_link` part and opens it with
  `chat_file`; any other client shows the text, and the address opens the file for a signed-in person who is in
  the room. Nothing is uploaded to the chat server. For a picture the app shows `chat_file?link=...&preview=1`.
- **`address`** is `https://<ERP host>/api/method/erpnext_drive_integrations.file_links.api.chat_file?link=<link>`.
  It holds no secret.
- **A refusal of `chat_file` that is kept on record** (`link_ended`, `link_revoked`, `file_changed`, `file_gone`,
  `file_too_large`, `drive_unavailable`) is an ordinary answer `{ok: false, code, message}` (JSON, not a file), so
  its row of the download record is saved. Every other refusal is an error with `code` beside the sentence, as
  everywhere.
- **Who may:** `chat_link` and `chat_upload` need no maker role: the person is in the room (`join`) and, for
  `chat_link`, may read the file. `make` (a link for someone outside, on our page) still needs a maker role.
- **U6, opening a link:** an inside link opens with `chat_file`; a link to our page (`/file-link#<secret>`) opens
  with the page's open calls below, which the app may call itself. Both answer `valid_until`.
- **U7, mail:** not in this change; `make` answers the address and the validity line a mail will carry.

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
- A project's space and files in chat, besides those above: `room_invalid` (not a room ID), `room_unknown` (the
  business system's bot is not in the room, for example a chat between two people), `not_a_member` (not in the
  room now: never joined, only invited, left or removed), `no_chat_name` (the account has no chat name),
  `chat_unavailable` (the chat server cannot be asked, or chat is not set up on the site), `file_needed` (no part
  `file`), `file_empty`, `name_invalid`, `type_refused` (an ending of `chat_refused_types`), `not_an_image` (a
  preview of something that is no picture), `not_found` (no such file sent in chat), and as ordinary answers of
  `chat_file`: `link_ended`, `link_revoked`, `file_changed`, `file_gone`, `file_too_large`, `drive_unavailable`.
- Open calls: `not_available`, `rate_limited`, `link_not_found` (the same for every wrong secret), `link_ended`,
  `link_revoked`, `link_locked`, `download_limit`, `code_needed`, `code_expired`, `wrong_code` (with
  `tries_left`), `code_not_needed`, `mail_failed`, `file_changed`, `file_gone`, `file_too_large`,
  `drive_unavailable`.

## Requirements

Modules: `erp-addon-shell`, `custom-hr` (request IDs, the owner check), `drive-store` (the Drive account, its
token renewal and its access rule), `phone-app-server` (the rate-limit counters and refusal helper), `drive`,
`chat-rooms` (the bot and the rooms' addresses; files in chat answer `chat_unavailable` without it).

ownCloud Infinite Scale reachable from the ERP server, with the photo store's account set up (`drive_store`). A
mail account on the site that can send the one-time code.

## Reuse

Copy this folder with `drive_store`, `phone_app` and `custom_hr`; add `file_links` to the feature list in
`hooks.py` and `File Links` to `modules.txt`; add the four routes to the proxy; run `bench migrate`; switch the
feature on.

## Configuration

Site config (key names only; values are private):

- `cloud_features.file_links`: `true` switches the feature on. Anything else, or nothing, leaves it off: the
  calls answer `not_available`, the route and the hourly job are not registered.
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
| `max_file_mb` | 100 | 1 to 2000 | the largest file a link hands over, in MB (also `fetch` and `chat_file`) |
| `fetches_per_person_hour` | 120 | 10 to 2000 | files one signed-in person opens through the business system in an hour (`fetch`, `chat_file`) |
| `chat_files_per_person_day` | 200 | 1 to 5000 | files one person sends into chat in a day (`chat_link`, `chat_upload`) |
| `chat_upload_mb` | 25 | 1 to 500 | the largest file uploaded into chat through the business system, in MB. Above 25 the site's own `max_file_size` and the proxy's request size must allow it too |

| Setting | Default | Limits | What it is |
|---|---|---|---|
| `maker_roles` | System Manager, HR Manager, Accounts Manager | 1 to 20 existing roles, one a line | who may make links |
| `sensitive_words` | aadhaar, aadhar, pan card, passport, voter, driving licence, driving license, salary, payslip, pay slip, form 16, bank, cheque, statement | at most 100 lines of 60 characters | a file whose name or folder carries one always asks for the one-time code |
| `notice` | "We record the date, time, network (IP) address and browser of every opening and every download of this link." | one line of at most 500 characters, no `<` or `>` | the line above the Download button |
| `chat_refused_types` | apk, bat, cmd, com, dll, exe, hta, jar, js, lnk, msi, ps1, scr, sh, vbs | at most 100 lines of 12 characters | file endings chat does not take (programs and scripts), without the dot |

Fixed in code: the secret's length (256 bits), the code's length (6 digits), the user agent's cut (200
characters), the memory a file may use on its way through (8 MB; above that a temporary file, deleted when the
answer is sent), the chat folder's name (`Chat (rooms)`), the company chat space's name ("Chat files"), the
preview's size (256 pixels), a kept file name's length (120 characters), and that a chat link lives `link_days`.
The company chat space's Drive id is written into File Link Settings at its first use (a hidden field).

## What is kept, and what is not

- Kept: the link, its proof, the download record. Nothing deletes them (no clean-up job yet: how long network
  addresses are kept is for the lawyer, P182).
- Never kept by this module: the file's content, the link's secret, the one-time code. The code necessarily
  travels in the mail to the recipient; Frappe's own mail queue keeps a sent mail until its usual clean-up. A code
  is useless without the link, ends after `code_minutes` and works once.
- Never answered, shown or logged: Drive's address, the store account's token, a space's id; to a visitor of
  the link page also not the file's path. The bot's token goes to the chat server only.
- A file sent in chat stays in Drive when its message is deleted and when its link ends or is withdrawn; nothing
  here deletes a file.

## Tests

- `tests/test_file_links.py` (fake Frappe; Drive stood in for at `drive_files._propfind` and `_open`, or at
  `requests`): the rules and every setting's range; a wrong, ended, revoked, locked and used-up link; the download
  count; the one-time code (sent to the address on the link, once, in its time, tries and lock); a file changed
  after the link was made, and "always the latest"; the secret and the code kept nowhere in clear; Drive's
  address, token and the file's place in no answer, page or log; a link for a file the person may not read; the
  maker roles; the record written once and never changed; the rate limits; the feature switch; the proxy routes;
  the settings record and its owner-only numbers.
- `tests/test_chat_files.py` (the same small Frappe; Drive stood in for at `drive_files._propfind`, `_open`,
  `_put`, `_folders` and the photo store's `create_space` and `read_file`, or at `requests`; the chat server at
  the bot's `send`): where a room's files are kept, and that no site folder can be the chat folder; a file outside
  a person's own folders neither described, fetched nor sent; a room the person is not in (never joined, only
  invited, left, a room the bot is not in, no chat name); a file sent in chat opened by the room and by nobody
  else, not by browsing and not through the link page; an ended, a withdrawn and a changed link; the record of
  the room and of who opened; the upload's size limit, type list, empty and missing file; never writing over a
  file; the fetch and send limits; Drive's address, its token, a space's id and the bot's token in no answer, kept
  answer or log; the feature switch; the records' new fields.
- **Not tested here for chat and the project's space, to prove on the test site:** a real upload from the phone
  (multipart through the proxy and Frappe, up to `chat_upload_mb`); Drive's `PUT` with `If-None-Match: *` and the
  folder `Chat (rooms)` (a bracket in a path) at the pinned version; the company chat space being made; the bot's
  two reads against the real chat server, in a site room, a department room, a head-office room and a chat
  between two people; the message as Element Web and the phone app show it, and the address opened from the
  Desk's chat screen; Drive's preview of a chat photo; that the document worker leaves both places alone; the real
  request log (the same ID with another file); two people opening the same large file at once.
- **Not tested here, to prove on the test site:** the real Drive at the pinned version (the PROPFIND properties
  `oc:fileid` and `oc:checksums`, a streamed GET with the app token); that Frappe passes a streamed answer
  through and closes the temporary file; the page in real browsers and on a phone, with a large file; the mail
  with the code; the visitor's address through the proxies; the routes on the production proxy; a link while the
  store's token is being renewed.

## Licenses

- ownCloud Infinite Scale — Apache-2.0 — https://github.com/owncloud/ocis
- Frappe Framework — MIT — https://github.com/frappe/frappe
- Synapse — AGPL-3.0 — https://github.com/element-hq/synapse (asked through its client interface only)

This module's code was written with AI assistance (Claude Code); the maintainers review and test it before use.
