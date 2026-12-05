# Outside communication through the company bot (`outside-chat`, P178)

Short communication with people outside the company through one company Telegram bot, answered by selected
head-office staff in the company's own chat, and kept in the business system. **First part** (5 December 2026):
the bot's connection, first contact, where a message lands, the outside rooms, and the record. The second part
(alerts from ERP workflows, consent buttons, moving a thread, the front desk waiting alert, edits and deletions by
employees, mail as the fallback) is not built; see "Not built".

Workflow, rules and set-up for people: [the guide](../../docs/guides/outside-communication.md) and
[the SOP](../../docs/sop/outside-communication.md).

## Purpose

- **The bot's connection.** Telegram delivers the bot's updates to one address of the business system. A call is
  taken only with the secret we gave Telegram, in the header `X-Telegram-Bot-Api-Secret-Token`, compared in
  constant time before the body is read. The body is never logged. The bot answers through Telegram's Bot API
  (`sendMessage`).
- **First contact.** An outsider is unknown until they share their own phone number with the bot's button. It
  counts only when Telegram marks the shared contact as the sender's own (the contact's user id is the sender's
  id). Someone else's number is refused and not written down. The number is compared with the suppliers and
  customers in the business system; a contact that is not a clean match is compared again at every message, so a
  number the admin has since put on the right record lands there by itself.
- **Where a message lands.** A reply to one of our messages (for example an alert about a record) goes to the
  department that sent it. A contact with one allowed department goes there. A contact with several gets a menu
  of only the allowed ones. Unknown, duplicate or doubtful contacts go to the front desk. Which kind of contact
  may reach which department is the admin's list.
- **The outside rooms.** One chat room per head-office department that deals with outsiders, and one front
  desk room. Members come only from the admin's list in the business system; project staff are refused; anyone
  found in a room who is not on its list is removed and reported. What a listed member types in an outsider's
  thread goes to the outsider under the department's name; the outsider never sees who wrote.
- **The record.** Every message received and sent is saved on arrival in a log nobody can edit or delete, with
  the direction, the department, the outsider's thread, the employee who wrote (inside only), the time and
  Telegram's ids. An outsider's edit is a new row; the first version stays.

## Contents

- `erpnext_drive_integrations/outside_chat/**`
- `tests/test_outside_chat.py`

| File | What it holds |
|---|---|
| `rules.py` | The rules, without Frappe and without a network: settings with defaults and ranges, reading an update, the contact share, comparing numbers, where a message lands, who belongs in a room, the bot's words |
| `telegram.py` | The site's private settings and the Bot API calls. Every call goes through one function, `http` |
| `api.py` | The bot's address: `erpnext_drive_integrations.outside_chat.api.telegram` (POST, guest, secret header) |
| `service.py` | The Frappe side: saves every update, first contact, matching (`match_number`), landing, the background job that passes messages on, the checks of every record |
| `rooms.py` | The outside rooms on the chat server, on the chat rooms module's bot: `sync` (rooms follow the list), `pull` (what members wrote), `post_inbound` (an outsider's message into their thread) |
| `hooks.py` | The scheduled runs. Loaded only where the feature is switched on |
| `doctype/` | The seven records below |

Records (module "Outside Chat"; the admin is the role System Manager):

| Record | Who writes it | What it is |
|---|---|---|
| Outside Chat Settings | admin | the numbers below |
| Outside Chat Room | admin (name, department, front desk, switch); the service (chat room, reading position) | an outside room. Never deleted: switched off |
| Outside Chat Member | admin (room, person, switch); the service (why and when someone was taken off) | the one list of who is in which outside room. Rows are not deleted |
| Outside Chat Route | admin | which kind of contact (Supplier, Customer) may reach which department |
| Outside Chat Contact | the service only | an outsider: Telegram account, verified number, what the business system knows |
| Outside Chat Thread | the service only | the one permanent thread of an outsider with a department |
| Outside Chat Message | the service only, once | the log. What a saved row says cannot be changed by anyone, the service included; only "passed on" marks move, and the room, thread and the two message ids are written once |

How a message travels:

1. Telegram calls the address. The update is saved in the log and placed (`rules.landing`) in the same request.
   Nothing is sent from the request.
2. A background job (`service.flush`, queued after the save) puts an outsider's message into their thread in
   the department's outside room, and sends the bot's own words to Telegram.
3. Every minute `rooms.pull` reads what was written in each outside room since the last run. A listed member's
   text in an outsider's thread is saved in the log and sent to the outsider as `<department's name>: <text>`.
   The business system only ever calls the chat server (the bot has no call-back address), so a member's answer
   leaves within about a minute.
4. Every minute `service.heal` tries again what could not be passed on; after `delivery_tries` tries it is
   marked "Not delivered", the thread is told (a message to an outsider) or the admin inbox (a message from an
   outsider that reached no room).
5. Every hour, and right after the admin changes a room or its list, `rooms.sync` makes the rooms match the
   list.

## Requirements

Modules: `erp-addon-shell`, `chat-rooms` (its bot and the `chat_rooms` site setting; module `chat` for the chat
server), `phone-app-server` (the refusal helper and the way to the admin inbox), `admin-alerts`, `custom-hr` (the
field sites and teams that tell who is project staff; without them nobody counts as project staff).

ERPNext's Supplier, Customer, Contact, Contact Phone and Dynamic Link records. `requests`, which Frappe ships; no
new library.

## Reuse

Copy this folder, add `outside_chat` to the feature list in `hooks.py` and `Outside Chat` to `modules.txt`, run
`bench migrate`, then follow "Configuration". The chat server must reserve the room addresses `#outside-…` for the
bot (module `chat`, `configure.py`).

## Configuration

**Switch.** `cloud_features` -> `"outside_chat": true`. Unlike the other features this one is **off unless
switched on**. While it is off the address answers `not_available`, nothing is scheduled, and the records stay as
they are.

**Site config** (private, from the deployment profile, never in Git; names only here):

| Key | What |
|---|---|
| `cloud_outside_chat.bot_token_file` or `cloud_outside_chat.bot_token` | the bot's token from Telegram's BotFather: a file's path, or the value |
| `cloud_outside_chat.webhook_secret_file` or `cloud_outside_chat.webhook_secret` | the secret Telegram sends with every call: 32 to 256 of `A-Z a-z 0-9 _ -`, made by us |
| `cloud_outside_chat.test_recipients` | on a test site: the list of Telegram user ids the bot may hear and write to. Everyone else is ignored. Leave it out on production |
| `chat_rooms` | the chat rooms module's setting (the chat server and the bot's token) |

A missing or malformed token or secret means "not set up": every call is answered `not_permitted`, the same
answer as for a wrong secret.

**Register the address with Telegram** (once, and after the secret changes):
`bench --site <site> execute erpnext_drive_integrations.outside_chat.service.connect`. It gives Telegram the
site's address and the secret, and asks only for private messages, their edits and menu buttons. Telegram must be
able to reach the address from the internet: see "Not built".

**Settings** (Outside Chat Settings, admin; every change is kept in the versions). Defaults and ranges are in one
place, `rules.SETTINGS`, and checked when the record is saved; a stored value out of range falls back to the
default.

| Setting | What | Default | Range |
|---|---|---|---|
| `webhook_calls_per_minute` | calls the bot's address accepts in a minute (all senders) | 600 | 60 to 6000 |
| `inbound_per_sender_minute` | messages one outsider may send in a minute; the rest is dropped unread | 20 | 5 to 120 |
| `text_max_chars` | longest message sent to an outsider, in characters | 3500 | 200 to 4000 |
| `menu_choice_hours` | hours a department chosen from the menu stays chosen, from the last message | 12 | 1 to 168 |
| `delivery_tries` | tries (one a minute) before a message is reported as not delivered | 5 | 1 to 20 |
| `refused_calls_before_alert` | calls with a wrong secret in ten minutes before the admin is told | 5 | 1 to 100 |
| `default_country_code` | country code of numbers kept without one on suppliers, customers and contacts | 91 | 1 to 999 |
| `pull_events_per_run` | room messages read in one run, per room | 200 | 50 to 1000 |

Fixed in code: an update larger than 256 KB is refused unread; a secret shorter than 32 characters is not
accepted; the bot's words (`rules.py`, until the wording is agreed in the second part).

**The admin's lists:** Outside Chat Room (one per department, one front desk), Outside Chat Member, Outside Chat
Route. With no route for a kind of contact, that kind lands at the front desk.

**Refusal codes**

| Where | Codes |
|---|---|
| The bot's address | `not_available` (switched off), `not_permitted` (no secret, a wrong one, or not set up), `too_large`, `rate_limited` (Frappe's limiter), `failed` (could not be saved; Telegram sends it again) |
| Saving a room | `room_label_needed`, `room_department_needed`, `department_taken`, `front_desk_exists` |
| Saving a member | `member_user_invalid`, `project_staff`, `member_duplicate` |
| Saving a route | `route_invalid`, `route_duplicate` |
| Saving the settings | `setting_out_of_range` |
| The kept records | `service_only` (changed by hand), `log_unchangeable` (a saved message changed, by anyone), `kept_record` (deleted) |
| A member's message that is not sent (said in the room) | `text_empty`, `text_too_long` |
| Why a message was not passed on (kept on its row) | `telegram_blocked`, `telegram_unreachable`, `telegram_failed`, `not_configured`, `not_test_recipient`, `chat_not_configured`, `room_not_made`, `room_not_ours`, `chat_failed`, `no_front_desk` |

**Alerts to the admin inbox** (source `outside-chat`): calls with a wrong secret; one sender writing too fast;
no front desk room; an outsider's message that reached no room; someone not on the list in an outside room or
writing there (critical); a member taken off a list; a room address held by a room the bot did not make; an
outsider sharing another number. No alert carries a message's text or a secret.

## Tests

`tests/test_outside_chat.py` (offline; `PYTHONUTF8=1 PYTHONPATH=. python tests/test_outside_chat.py`). The real
modules, the real chat bot and the records' own checks run on a small Frappe; Telegram is stood in for at the one
function `telegram.http`, the chat server by an in-memory one behind the bot's transport.

Tested: a call without the secret or with a wrong one (refused before the body is read); the same answer when
the bot is not set up; the switch off; one update saved once; the per-sender limit; a contact share of someone
else's number; a number matched on the supplier, on a contact's phone row and on the customer; every landing rule
(reply about a record, one relationship, the menu and its refusals, unknown, duplicate, disabled party, a number
another account verified, no route, no front desk); the chat server away; rooms made for the list; project staff
and people without a login refused; someone who got in by another route removed and reported; a member who
joins a project, leaves or changes department taken off; a member's message reaching the outsider without a
name; what is not sent (outside a thread, not text, an edit, too long, a writer not on the list); a message
Telegram does not deliver; the log unchangeable by hand and by the service; an outsider's edit keeping both
versions; the token and the secret absent from every log, error, alert, record and answer; every setting's range;
this README and the guide naming every setting and refusal code.

**Not tested** (to try on the test site): the real Telegram Bot API (the secret header, the contact share's user
id, edits, what Telegram sends when an outsider deletes a message, a blocked bot's answer); the real chat server
(reading a room's messages from a saved position, threads as Element shows them, the creator of a room, kicks
and invitations in the outside rooms); Frappe's own rate limiter, scheduler and row locks; two workers passing
the same message on at the same moment; real ERPNext contact records.

**Limits to know:** the business system's own database tools (`frappe.db.set_value`, SQL, a restore) can change
any record, the log included, as for every Frappe record: the log's protection is against the Desk, imports, the
API and code that saves a document. Frappe's own cleaning of text that looks like HTML applies to the log's text.
Telegram puts the bot's token in the address of every call it receives: a proxy or library that logs outgoing
addresses would log it; nothing in this module does.

## Not built

Second part of P178: consent and approval buttons; moving a thread between departments (and the front desk
assigning one); alerts and notices sent from ERP workflows (onboarding, purchase order acknowledgement), though
`service.send_text` already takes the record, the department and whose action triggered it, and a reply to such
a message already lands in that department; the admin's alert when the front desk has not acted for 30 working
minutes (the thread keeps `waiting_since` for it); edits and deletions by employees (an edit is not passed on and
the room is told; a deletion is not seen); files, photos and voice (only text is passed on; an outsider's file
is noted in the thread as not passed on); mail when Telegram is unavailable or the person has not started the
bot; the website link and QR code; the agreed wording; the monthly review reminder; the sign-up check of P82.

Also not built, and needed before the bot can receive anything: **a public route for the bot's address.** The
business system is behind the sign-in gateway; Telegram needs one unauthenticated POST path from the internet.
That is a proxy rule (ideally limited to Telegram's published address ranges) and is the owner's decision.

## Licenses

- Frappe Framework — MIT — https://github.com/frappe/frappe
- ERPNext — GPL-3.0 — https://github.com/frappe/erpnext (its Supplier, Customer and Contact records are read)
- Synapse — AGPL-3.0 — https://github.com/element-hq/synapse (the chat server this module talks to; no code of it
  is included)
- Telegram Bot API: a service, not software we ship; its terms apply to the bot's owner. No Telegram library is
  used.

Upstream licenses are as published by each project; verify them at the pinned version before redistributing
(LICENSES.md).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude Code); changes follow the repository →
permanent test → production workflow and are accepted by the owner (see AGENTS.md).
