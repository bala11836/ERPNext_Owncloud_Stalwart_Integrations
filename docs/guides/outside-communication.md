# Outside communication (Telegram bot)

**First part built, not deployed** (P178; owner, 3 December 2026; built 5 December 2026). Built: the bot's
connection, first contact, where a message lands, the outside rooms, and the record. Not built yet: alerts from
ERP workflows, consent buttons, moving a thread, the front desk waiting alert, edits and deletions by employees,
mail as the fallback, and the public route Telegram needs to reach the bot's address. Each part below says which
is which. Nothing runs on a site until the feature is switched on there.

## 1. What it is for, and who uses it

Short communication with everyone outside the company, through one company Telegram bot, built into the ERP.

| Role | Does |
|:--|:--|
| Outsider (Telegram user) | opens the bot, shares their number, writes; later: answers alerts and consents |
| Outside-room member (selected head-office staff) | answers in the outsider's thread |
| Front desk (two or three head-office people) | answers unknown or doubtful contacts; later: assigns a department |
| Admin | rooms and members, routing, settings, the monthly review |
| Operator | the bot's token and secret in the private site config; registers the address with Telegram |
| Project staff | no outside communication |

## 2. Setting it up from scratch

1. Create a bot for production and a separate one for testing (Telegram's BotFather, the owner's account); keep
   the tokens in the secret store.
2. Have chat running ([Chat](chat.md)) with the chat rooms module set up; the chat server reserves the room
   addresses `#outside-…` for the bot (re-render the chat stack once after this change).
3. Operator: put the bot's token and a secret of our own making into the private site config
   (`cloud_outside_chat`; on the test site also `test_recipients`), and switch the feature on
   (`cloud_features.outside_chat: true`). See the module README for the key names.
4. Operator: open the public route for the bot's address (**not built**; the owner decides how), then register
   the address with Telegram (`service.connect`, see the SOP).
5. Admin: make the outside rooms (Outside Chat Room): one per department that deals with outsiders, each with the
   name the outsider sees, and one front desk.
6. Admin: put the members on the list (Outside Chat Member). Project staff are refused.
7. Admin: set which kind of contact may reach which department (Outside Chat Route).
8. Admin: check the numbers in Outside Chat Settings (part 5); the defaults work.
9. Put the bot's link and QR code on the website (**not built**). Agree the wording of the bot's messages
   (**not agreed**; the current words are in `outside_chat/rules.py`).
10. Check on the test site with enrolled test recipients only: first contact, routing, replies, the log.

## 3. The workflow

| Step | What happens | Built |
|:--|:--|:--|
| First contact | The outsider presses Start; the bot asks for their number with a button; they share it | yes |
| Their own number only | The share counts only when Telegram marks the contact as the sender's own; anyone else's is refused and not kept | yes |
| Who they are | The number is compared with suppliers and customers (the party's own number, its contacts' numbers). A contact that is not a clean match is compared again at every message | yes |
| Routing | A reply to one of our messages goes to the department that sent it; a known contact with one allowed department goes to it; with several, a menu of only the allowed ones; unknown, duplicate or doubtful goes to the front desk | yes |
| Conversation | One permanent thread per outsider in a department's outside room; the bot posts the outsider's messages there; members are alerted by the chat app; any member replies in the thread | yes |
| A member's reply | Read from the room within about a minute, saved in the log, sent to the outsider as "department's name: text" | yes |
| What is typed elsewhere | Outside a thread, a file, an edit, or by someone not on the list: not sent; the bot says so in the room | yes |
| The record | Every message in and out is saved on arrival in the ERP log; an outsider's edit is a second row | yes |
| Not delivered | Telegram refuses or cannot be reached: tried again each minute, then marked; the thread is told | yes |
| ERP alert or notice | Sent through the bot and copied into the thread | no (the sending call exists; no workflow uses it) |
| Consent or approval | The outsider presses a button; the ERP keeps answer, time, wording and account | no |
| Wrong department | A member moves it; the outsider is told; only selected messages go along | no |
| Front desk waiting | The admin is alerted after 30 working minutes | no (the thread records since when it waits) |
| Not started the bot | The ERP mails the bot link and shows the message as not delivered on Telegram | no (it is shown as not delivered) |
| Telegram or the bot unavailable | The ERP sends mail | no |

## 4. The rules (logic)

| Rule | Who decided, when |
|:--|:--|
| Only the bot; no employee or shared Telegram accounts, no web chat | owner, 3 December 2026 |
| Default channel for short communication with all outsiders | owner, 3 December 2026 |
| No personal numbers; project staff do not engage outsiders | owner, 3 December 2026 |
| Departments have separate internal and outside rooms; selected members only | owner, 3 December 2026 |
| The number is accepted only when Telegram shows it is the sender's own | owner, 3 December 2026 |
| One permanent thread; never archived | owner, 3 December 2026 |
| The outsider sees only the department's name; inside, the sender is shown | owner, 3 December 2026 |
| Routing and front desk as in part 3 | agent proposal, owner "go", 3 December 2026 |
| The ERP holds the one member list; members cannot invite; additions by another route are removed and reported; project staff refused; leavers and department changes removed; changes logged | agent proposal, owner "go" |
| Top management and department heads are not added automatically | agent proposal, owner "go" |
| Everything typed in an outside thread goes to the outsider; internal talk stays in the internal room | agent proposal, owner "go" |
| Employees may edit or delete for 15 minutes; our log keeps both, with who did it | agent proposal, owner "go"; **not built** |
| Everything is saved on arrival in an ERP log nobody can edit | agent proposal, owner "go" |
| Salary, bank and identity details are not put in a message; a link to a secure page is | agent proposal, owner "go" |
| A consent button is a record of consent, not a signature | agent proposal, owner "go"; **not built** |

**Settled while building the first part** (5 December 2026; defaults chosen by the agent under the owner's "go"
of 5 December 2026 to keep building the agreed plan; each can be changed):

| Point | What was built | The alternative |
|:--|:--|:--|
| How a member's reply reaches the ERP | The ERP reads each outside room every minute; the chat server never calls the ERP | The chat server pushes each message to the ERP at once (the bot gets a call-back address) |
| A number written without a country code in the ERP | It gets the site's default country code (a setting, 91); numbers are compared whole | Compare the last ten digits only |
| Two parties of the same kind with one number | A duplicate: front desk | Offer both |
| One supplier and one customer with one number | Two relationships: the menu | Front desk |
| A number another Telegram account verified earlier | A doubt: front desk; histories are not joined | Treat as the same person |
| A verified outsider shares a different number | Not changed; the admin is alerted and checks | Replace the number |
| A message sent before the menu choice | Held, and delivered to the chosen department | Ask to send it again |
| How long a menu choice lasts | `menu_choice_hours` from the last message, then the menu again; `/department` shows it at any time | Until changed |
| A kind of contact with no route | Front desk | Refuse |
| Which kinds of contact exist | Supplier and Customer | Add employees, job applicants, leads |
| A member's department changes | Taken off every outside room's list; the admin is told and adds them again if wanted | Only told |
| A person not on the list found in a room | Removed and reported as critical | Only reported |
| An outsider writing too fast | Above `inbound_per_sender_minute` the messages are dropped unread, not saved; told once | Save everything |
| Files, photos, voice | Not passed on; the thread shows that one was sent | Pass files on |
| Who may read the log in the Desk | The admin | Also the room's members |

**What we cannot control:** outsiders can edit their messages (we are told and keep both) and delete them on both
sides (as far as known the bot is not told; to be proven on the test site, P178). Important documents therefore
also go by mail or stay behind a secure link. Telegram's servers can read bot chats.

## 5. In the code

Module `erpnext_drive_integrations/outside_chat` (its README lists every file, record and call). Feature switch
`cloud_features.outside_chat`, **off unless set to true**.

| Rule | Enforced in |
|:--|:--|
| A call needs Telegram's secret header, compared in constant time before the body is read | `api.telegram`, `telegram.secret_matches` |
| Only the sender's own number | `rules.contact_share`, `service._share` |
| Matching with suppliers and customers | `service.match_number` (the one place), `rules.full_number`, `rules.match_state` |
| Where a message lands | `rules.landing`, `rules.allowed_rooms`, `service._message` |
| One thread per outsider and department | `service._thread` (record Outside Chat Thread) |
| Members only from the list; project staff refused | `service.check_member`, `rules.member_problem`, `rules.wanted_members`, `rooms.sync` |
| Another route is removed and reported | `rooms.sync`, `rooms.pull` |
| The outsider sees only the department's name | `rules.outgoing`, `rooms.pull` |
| The log cannot be changed or deleted | `service.check_message`, `service.kept`, the record Outside Chat Message |
| Nothing is sent that is not in the log first | `service.send_text`, `service.flush` |
| No secret in a log, an error or an answer | `telegram.call`, `telegram.TelegramError` |

**Settings** (Outside Chat Settings; the admin; ranges are checked on save):

| Setting | What | Default | Range |
|:--|:--|:--|:--|
| `webhook_calls_per_minute` | calls the bot's address accepts in a minute | 600 | 60 to 6000 |
| `inbound_per_sender_minute` | messages one outsider may send in a minute | 20 | 5 to 120 |
| `text_max_chars` | longest message sent to an outsider (characters) | 3500 | 200 to 4000 |
| `menu_choice_hours` | hours a department chosen from the menu stays chosen | 12 | 1 to 168 |
| `delivery_tries` | tries before a message is reported as not delivered | 5 | 1 to 20 |
| `refused_calls_before_alert` | wrong-secret calls in ten minutes before the admin is told | 5 | 1 to 100 |
| `default_country_code` | country code of ERP numbers written without one | 91 | 1 to 999 |
| `pull_events_per_run` | room messages read in one run, per room | 200 | 50 to 1000 |

The admin's lists are settings too: Outside Chat Room (departments with an outside room, the front desk, the name
the outsider sees), Outside Chat Member, Outside Chat Route. Default: none.

Planned settings of the second part: alert the admin when the front desk has not acted (30 working minutes);
employee edit or delete window (15 minutes); membership review (monthly).

Bot tokens and the secret are not settings: they are in the private site config (`cloud_outside_chat`).

**Refusal codes:** the bot's address `not_available`, `not_permitted`, `too_large`, `rate_limited`, `failed`;
rooms `room_label_needed`, `room_department_needed`, `department_taken`, `front_desk_exists`; members
`member_user_invalid`, `project_staff`, `member_duplicate`; routes `route_invalid`, `route_duplicate`; settings
`setting_out_of_range`; the kept records `service_only`, `log_unchangeable`, `kept_record`; a member's message not
sent `text_empty`, `text_too_long`; a message not passed on `telegram_blocked`, `telegram_unreachable`,
`telegram_failed`, `not_configured`, `not_test_recipient`, `chat_not_configured`, `room_not_made`, `room_not_ours`,
`chat_failed`, `no_front_desk`.

**Checked automatically:** `tests/test_outside_chat.py` fails when a setting or a refusal code in the code is
missing from this guide or the module README.

## 6. Setup checklist

- [ ] Two bots exist (production, test); tokens in the secret store.
- [ ] Chat runs; the chat stack was re-rendered so `#outside-…` is reserved for the bot.
- [ ] `cloud_outside_chat` is in the private site config; on the test site with `test_recipients`.
- [ ] `cloud_features.outside_chat` is true.
- [ ] The public route for the bot's address exists (P178, not built) and `service.connect` answered ok.
- [ ] Rooms, the front desk, members and routes are entered; each room shows a chat room after the hourly run.
- [ ] A made-up outsider shares their number, lands in the right department and is answered without a name.
- [ ] A stranger lands at the front desk; a project user cannot be put on a list.

## 7. SOPs and related guides

[Outside communication SOP](../sop/outside-communication.md); [Chat](chat.md); [Sign-in](sign-in.md);
[Inviting and onboarding](invite-and-onboard.md); [Admin alerts](admin-alerts.md); work items P178, P73, P146,
P144.

AI-assisted by Claude Code.
