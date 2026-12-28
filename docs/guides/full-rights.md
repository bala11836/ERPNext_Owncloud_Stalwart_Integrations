# Full rights in the sign-in service, only for a while

Nobody holds full rights in the sign-in service (authentik) in daily work. An administrator who needs them asks with a reason, the
owner approves on the key phone, and the rights end by themselves after 30 minutes (owner, 27 December 2026; P28).

## What it is for, and who uses it

- **Administrator:** asks, for example to connect the new mail program; does the work; ends it.
  **A lost passkey is never a reason:** the person asks for a new key on their own phone, or shows their ID in person.
- **Owner:** approves or refuses; reads afterwards what was done.
- **Whoever runs the server:** opens a window with a command in an emergency, sets it up and moves today's administrators over.

**State:** the rules, the calls and the page for a computer are built; the phone app has no screen of its own yet. The owner agreed every sentence (27 December 2026; `full_rights_texts.TEXTS`, `SCREEN`,
`AGREED`), so notices go out and the move is no longer held back by the texts. A new sentence is agreed first.

## Setting it up from scratch

Steps on the server: [the module's README](../../integrations/authentik/full-rights/README.md). In order, never a moment without a way in:

1. **Beside today's setup:** `apply(profile, receipt)`. Nobody loses anything. Check: `check(profile)` is `[]`.
2. **Try both ways:** one window through the business system and one with the server's command, each used and ended.
3. **Move:** `ready(profile)` must be `[]`: every administrator is in the administrators' group, has a passkey from an allowed provider
   and can sign in without full rights; the owner agreed the texts (`texts_agreed`); no invitation is open that an administrator made with
   today's rights, because it stops working at the move. Then `move(profile, receipt)`. Every other group loses "full rights". Nobody
   leaves a group.
4. **Check:** `state()` shows `only_way_to_full_rights: True`. Within five minutes the business system remembers it too. Open one more
   window. The way back is `back(receipt)`, then `full_rights.forget_move` on the business system. Until
   that second step no window opens there (`others_have_full_rights`); nobody loses rights by forgetting it.

Do it with a second person who keeps a server session open. The invitation service needs the business system's public key first
(see "Invitations" below).

## The workflow

1. The administrator asks with a reason: in the Desk under Admin, tab "Full rights for a short time" (`/full-rights`). The page says first that a lost passkey needs a new key and no full rights. Nothing opens. A question nobody answers ends after 24 hours.
2. The owner finds the question on the same page. Approve shows a QR code; the key phone reads it with "Confirm a change from the computer" and
   signs. Refuse needs no phone, because it opens nothing. The app shows "Confirm a change from the computer" to administrators only: an owner who
   is none needs the app's own screen first; the server lets them already.
3. Within 30 minutes the administrator opens the page `/if/flow/full-rights/` of the sign-in service in the browser in which they are
   signed in as themselves, and uses their own passkey; the page has a button for it, "Open full rights". That browser is then the full-rights account.
   **In the Windows client** the button opens the sign-in service inside our one window (below): sign in there as yourself, then use the passkey once more.
   The other administrators are told of every window that is open, also when the owner answered their own question. The owner gets no such message.
4. The rights end at a fixed time after that sign-in. The administrator or the owner can end them earlier. More time means a new question.
5. At the end the sign-in service deletes the account's sessions and tokens, switches the account off and takes back what would keep the
   rights. That it ended, with the number of changes, is a line in the owner's Monday report (`report_lines`), no message.
   What was left behind, or changed rules, is told to the owner at once, also an open link for the owner or an administrator. The comparison of people and rules
   ([content privacy](content-privacy.md)) runs at once.

**Exceptions**

| Situation | What happens |
|:--|:--|
| The business system or its job runner is down during a window | The session still ends at its time. The clean-up follows at the next event in the sign-in service, from the business system once it is back, or with `close_on_server()` |
| The sign-in service cannot be reached for the end | The owner is told 15 minutes after the latest end and again every day; it is tried again every five minutes |
| The administrator is removed or paused | The window ends within five minutes |
| In the Windows client the person signs out of the Desk | The space and its sign-in are gone at once, and a job ends the rights at the sign-in service |
| The same, but the sign-in service cannot be reached | The sign-out goes on. "To be ended" stays on the record and is tried every five minutes; the fixed time ends them in any case |
| Another person signs in, the sign-in ended elsewhere, the program or the PC stops, or the PC sleeps | The space is gone, or cannot say anything. The business system hears nothing for five minutes and ends the rights at its next look: about ten minutes after the last word at most, while that look runs every five minutes. When every look comes more than eight minutes after the one before, silence ends nothing and the fixed time does |
| The network stands still for up to three minutes (another Wi-Fi) | Nothing ends: the Desk is asked again every ten seconds until an answer comes |
| The owner cannot be reached, or the business system is down | [Emergency on the server](../sop/super-admin-dual-approval.md): `open_on_server(username, reason, minutes)`. The owner is told, with the reason |
| A window nobody recorded, or the account is on without one | It is ended and the owner is told |
| The record on the account shows times outside the limits | The sign-in service lets nobody in with it; the business system ends it |
| The sign-in service says "ended" but the window still runs | The owner is told at once and again every day; it is tried again every five minutes |
| Another window runs in the place of the one we know | Both are ended. After a real emergency the window is opened again on the server |
| After the move somebody else has full rights while no window is open | The owner is told once of each change, with the names. No window opens until that is put right |
| What stands on the account has a form nobody can read | Everything open is ended and the owner is told. Each window and each later step is looked at on its own, so one that cannot be read stops no other |
| A time on the account no calendar can show | It counts as no time: the window is over, and the line in the list stays without it |
| The owner gets no warning (switched-off account, a notice that cannot be written) | It does not count as told. It is tried again every hour until the owner has it; meanwhile the other administrators it is not about hear it once, and the error log has it once (`_warn`) |
| The administrator lost their own passkey | A recovery link from the server first (`ak create_recovery_key`), then a new passkey, then the question |

## The rules (logic)

| Rule | Who, when | Where |
|:--|:--|:--|
| Nobody holds full rights in daily work; a reason; the owner approves on the key phone; 30 minutes; everything recorded | Owner, 27 December 2026 ("can we keep it 30min?") | `custom_hr/full_rights.py` |
| ~~One session of about an hour, approved by a second person the owner names~~ | Owner, 1 December 2026; for the sign-in service replaced by the line above | |
| The end is kept in the sign-in service, not only by a job | Owner's order, 27 December 2026 | the session's own end, set by the login stage |
| A separate account with no password, passkey, token or address, off outside a window | Technical: a person's own sessions never carry the rights | `full-rights/full_rights.py` |
| The business system counts how long full rights are open without a break (`full_rights_until`), whatever number, state or list the account shows; at the limit it ends whatever is open. Only an end it asked for itself stops the count | Technical: the record in the sign-in service can be rewritten by whoever has the rights | `full_rights._go_round`, `_close` |
| An end needs only the business system's signature, works for any number the account shows and finds the account by its own number | Technical: a renamed account, an odd number or changed groups of the business system's account do not keep a window open | `command`, `wipe` |
| Every step of the clean-up stands alone; one that fails is told | Technical | `take_back` |
| What is signed names the business system's site | Technical: a test site made from a copy holds the same key | `proof`, `proven` |
| After the move the clean-up asks no list: everybody else's full rights go | Technical; `move` and `back` write it into the sign-in service's own rule, and `close-all` is only a `close` while it says no | `MOVED`, `take_rights` |
| Only somebody in the administrators' group can get a window, whatever the business system signs | Technical | `open_window` |
| After the move the group "authentik Admins" and the business system's own list say who is an administrator | Technical: `is_superuser` is false for everybody then | phone sign-up, browser block, thin client group, mail archive reader, content privacy |
| The other administrators are told of every window | Technical, against a window opened unseen | `_tell_the_others` |
| One window at a time; one sign-in for each approval | Technical | the same |
| In the Windows client full rights open inside our one window, below the bar, and end after the time, with "End full rights now" or with the sign-out of the Desk | Owner, 28 December 2026 ("build A") | `space`, `signed_out`, `end_wanted`; `src/rights.js` |
| Only the Desk sign-in that has the space open keeps the window alive, or ends it by its sign-out; the same person's sign-in elsewhere does neither. A window in a plain browser, or opened on the server, has no such Desk and ends by its time | Technical | `_this_signin`, `_desk_gone` |
| After a break of the business system's own of more than eight minutes a silent Desk gets one more look | Technical: nobody could say anything meanwhile | `REST_MINUTES` |
| The owner may approve their own question; it is recorded | Follows from "the owner approves"; differs from "nobody approves their own" (1 December 2026) | |
| An invitation may be made by the business system's account when it is signed | 27 December 2026. For somebody without the phone app: the HR executive sees their ID, two say yes, and what carries that out makes the invitation with `invitation_proof` after the second yes; no full rights and no question to the owner. **That part is not built here** | `native_recovery.may_invite` |

**What the clean-up takes back:** people and groups that gained full rights during the window, tokens the account made, new tokens of
programs and of administrators (also a recovery link for one, whoever's page made it), old tokens that got another key, new or changed blueprints (switched off), new roles, new holders and new permissions of authentik's own roles, passkeys and a password put
on the account. **Only listed for the owner:** new administrators, who else got a role through a group, other people's new tokens and passkeys, open invitations and recovery links, every
new, changed or deleted policy, mapping, flow, step, provider, sign-in page and blueprint, and secrets that were looked at.

**What others wrote in a message:** a reason or a name stands on one line, without double quotes; a name has at most 60 characters and
nothing in it ends a sentence, so that nobody can write their own behind it (`ownership.short`, for every message). Ten names stand in one
message; more come in further ones. At most 20 warnings of each kind wait for an owner who cannot be reached; more stand in the error log.

**Messages during set-up:** until the first owner has confirmed the handover nobody is told, except the warnings to the owner (`WARNINGS`: something
was left behind; full rights without an approval; opened on the server; an end nobody could check; somebody with full rights all the time; an open link
for the owner or an administrator). While the owner's window for moving data is open for an administrator, neither that administrator's question nor
their full rights are told of; the question stands on the owner's list, and the administrator still gets the answer. Everything is written down as
always (owner, 27 December 2026).

**Who hears what**

| Message | To | How often |
|:--|:--|:--|
| `notice_full_rights_asked` | owner | once for each question |
| `notice_full_rights_opened`, `notice_full_rights_refused` | the administrator who asked | once |
| `notice_full_rights_open_others` | the other administrators, not the owner | once for each window; not for one that was over when it was first seen |
| `notice_full_rights_server` | owner | once for each window opened on the server |
| `notice_full_rights_not_checked` | owner | at once, then every day until the end was seen |
| `notice_full_rights_others` | owner | once for each change of who it is |
| `notice_full_rights_link` | owner | once for each window |
| `notice_full_rights_found`, `notice_full_rights_unknown` | owner | once for each window |

An approval whose answer was lost is closed again, and "Nothing was opened" is said only after the sign-in service showed that nothing is open. Otherwise the
owner reads that the end could not be checked, the question stays with that sentence, and the next five-minute look ends what was opened.

When ending fails, the page says that the end could not be checked, not "Nothing was opened": the rights may still be open.

**Limits**

- Whoever has the rights can change these very rules within their time. That is noticed and told, not prevented. The same holds for the
  list of before: who spoils it can keep a role, and the owner is told that the clean-up was not complete. The end names a digest of the
  list it used (`compared`), which the business system checks against its own from the opening; an end the sign-in service did not write
  itself has no valid mark (`seal`) and is told as well.
- **The mark can be forged in theory:** somebody with full rights can run a rule text of their own inside the sign-in service and so use its
  key. New and changed rules are listed for the owner. This is told, not prevented.
- **While the business system is down** the sign-in service checks a window's times only against "now": somebody with the rights can write
  new ones and go on until the business system is back.
- The business system looks every five minutes: a change that is made and undone between two looks is seen only in the event log.
- **An administrator's own app password made during somebody's window is deleted too.** Make it again after the end.
- **The business system's account in the sign-in service must never be in "authentik Admins"** or have full rights: it could then open
  nothing, and its key would be worth full rights. `check` says so.
- **Whoever controls the business system's server can say yes for the owner:** the signing key comes from that server. The sign-in service
  then still gives a window only to a person in the administrators' group with their own passkey, for at most 60 minutes, notes it in its
  own event log, and sends its own mail to `alert_group` where that is set up.
- That mail needs authentik's worker and mail server, and somebody with the rights could switch it off for the next time.
- The new access key of a program is told from the list on the account. A changed list is told to the owner.
- A token the account made works until the clean-up, not only until the session's end.
- The clean-up at an event needs authentik's worker. The session's end does not.
- Setting the server's clock back makes a session longer. Whoever controls the server has full rights anyway: `ak create_admin_group`,
  `ak shell`, the database.
- `ak create_recovery_key` for the full-rights account gives a session that is deleted at its own sign-in event, when the worker runs. For
  a person's own account it gives an ordinary session without full rights.
- A secret that was read during a window stays known: change it when the report lists one.

## The page on the computer

`/full-rights` (`www/full_rights.py`, `public/custom_hr/full-rights.js`), an entry of Admin for administrators who are not paused and for the owner;
everybody else reads "Only the admin can do this." The server asks again at every call, and the words come from `full_rights_texts.SCREEN`.

| Situation | Administrator | Owner |
|:--|:--|:--|
| Nothing asked | "Ask the owner": the sentence about a lost passkey, the reason, "Ask the owner" or "Cancel" | nothing stands there |
| A question waits | "The owner was asked...", "Take it back" | the question with its reason, "Approve", "Refuse" |
| Approved, not used yet | the message with the 30 minutes, "Open full rights", "End full rights now" | who has them, "End full rights now" |
| In use | the time left, "End full rights now" | the same |
| Refused or over, for a day | the agreed sentence, and "Ask the owner" again | nothing |

- It looks again every ten seconds. That a window is in use, and its time left, comes with the five-minute look at the sign-in service, so up to five minutes
  late; the end itself is kept by the sign-in service.
- After an answer that was lost the page reads what stands on the server. It never says "nothing was changed" then.
- In a browser "Open full rights" opens a new window. **In the Windows client** it opens the space below, when the program says that it can (`full-rights`).
  An older program and a thin client have no such button: the sign-in service in the Desk's place counts there as a sign-out, which wipes what is open.
- A look that is refused, or finds no connection, clears the page: no reason, no time and no link stay. Without a connection it goes on looking.
- **No words yet, so not shown:** what was done with the rights (`ended` in `waiting()`); a question nobody answered or that was taken back.

## Inside the Windows client's window

- The sign-in service stands below the Desk's bar while Admin is in front, under a strip: "Full rights for a short time", "Time left", "End full rights now".
  Another application, or an open menu of the Desk, puts it aside; it stays as it is.
- It has a memory of its own, new each time and never on the disk, so the Desk's sign-in there is not touched. The program builds the address itself.
  It reaches that one address only. No download, upload, new window, camera or microphone; text can be copied. The name stands over it and copies of the
  screen are blocked, as over an outside website.
- The Desk says every minute that it is open (every ten seconds until the first sign-in there) and gets the seconds left, so the time is there at once.
  No connection does not close it: the program counts on its own clock, sleep included, and never longer than the business system said, or 90 minutes.
- "End full rights now" ends them at the server first. When no answer comes in 20 seconds the space closes all the same.
- **Place not yet agreed** (the sentences are): when nobody could check the end, the Desk shows "We could not check that ..." in its box; when the space does not open, the page shows
  "No answer. Nothing was changed. Try again."
- Locking Windows ends nothing. Sleep does, because the Desk is silent then.
- **A way around that stays:** an approved window can still be used in a plain browser while browsers are not refused ([sign-in](sign-in.md)); that one ends by its time.

## In the code

Business system: `custom_hr/full_rights.py`, its calls in `full_rights_api.py`, the record `Full Rights Window`, the job
`full_rights.tick` every five minutes. Sign-in service: `integrations/authentik/full-rights/`.

| Call | Who | Refusals |
|:--|:--|:--|
| `ask(reason)` | administrator, on the own computer signed in with the key phone | `administrator_unknown`, `computer_only`, `sign_in_again`, `not_allowed`, `reason_needed`, `case_waits_already` |
| `mine()` | administrator | `administrator_unknown` |
| `waiting()` | owner, on the own computer signed in with the key phone | `computer_only`, `sign_in_again`, `not_allowed`, `owner_only` |
| `owner_full_rights_list()` | owner, in the app | `phone_only`, `owner_only` |
| `question(case)` | owner at a computer | `computer_only`, `sign_in_again`, `not_allowed`, `owner_only`, `case_unknown`, `case_closed`, `administrator_unknown`, `signature_needed` |
| `owner_full_rights_decide(case, approve)` | owner, signed | `phone_only`, `owner_only`, `case_unknown`, `case_closed`, `administrator_unknown`, `window_open_already`, `others_have_full_rights`, `signin_unavailable` |
| `space(case)` | that administrator's Desk in the Windows client, every minute | `case_unknown` |
| `finish(case)`, `owner_full_rights_end(case)` | that administrator or the owner; an owner who ends somebody else's question has refused it | `case_unknown`, `signin_unavailable`, `phone_only` |

**What needs the own computer, and what does not.** Asking, the owner's list with the reasons and the owner's yes need the person's own computer, signed in
with the key phone; the owner's phone has a list of its own. `mine` and `finish` stay free on purpose: `finish` only takes rights away, and that must never
fail because a sign-in is too old; `mine` shows an administrator only their own questions, and without it they could not find what to end. An owner who is an
administrator too and signed in too long ago keeps their own part of the page, with "Sign in" below it.

Notices: `notice_full_rights_asked`, `notice_full_rights_opened`, `notice_full_rights_refused`,
`notice_full_rights_found`, `notice_full_rights_link`, `notice_full_rights_open_others`, `notice_full_rights_others`, `notice_full_rights_server`, `notice_full_rights_unknown`, `notice_full_rights_not_checked`.

**Fixed numbers, no settings:** `SILENT_MINUTES` 5 and `REST_MINUTES` 8 in `full_rights.py`. They follow from the Desk's word every minute and the look every five minutes.

**Setting (owner):** `full_rights_minutes` 30 (10 to 60). The sign-in service refuses anything outside this range too.

**Invitations.** After the move an administrator has no right to make one outside a window. The invitation service accepts an invitation
made by a person with full rights, or by an account of the business system's group with the business system's signature over its site, the name,
person, address, flow, end and number of tries. It reads the public key, the site and the group from `erp-invitations.json` beside its data.

## SOPs and related guides

- [Full rights: the owner's yes, and the emergency](../sop/super-admin-dual-approval.md)
- [The owner and administrators](owner-and-administrators.md), [content privacy](content-privacy.md), [sign-in](sign-in.md)
