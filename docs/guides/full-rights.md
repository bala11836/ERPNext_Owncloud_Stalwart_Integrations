# Full rights in the sign-in service, only for a while

Nobody holds full rights in the sign-in service (authentik) in daily work. An administrator who needs them asks with a reason, the
owner approves on the key phone, and the rights end by themselves after 30 minutes (owner, 27 December 2026; P28).

## What it is for, and who uses it

- **Administrator:** asks, for example because Priya lost their passkey; does the work; ends it.
- **Owner:** approves or refuses; reads afterwards what was done.
- **Whoever runs the server:** opens a window with a command in an emergency, sets it up and moves today's administrators over.

**State:** the rules and calls are built. No screen shows them until the owner has agreed the texts (`full_rights_texts.AGREED`);
until then notices go to the error log.

## Setting it up from scratch

Steps on the server: [the module's README](../../integrations/authentik/full-rights/README.md). In order, never a moment without a way in:

1. **Beside today's setup:** `apply(profile, receipt)`. Nobody loses anything. Check: `check(profile)` is `[]`.
2. **Try both ways:** one window through the business system and one with the server's command, each used and ended.
3. **Move:** `ready(profile)` must be `[]` (every administrator has a passkey from an allowed provider and can sign in without full
   rights); then `move(profile, receipt)`. Every other group loses "full rights". Nobody leaves a group.
4. **Check:** `state()` shows `only_way_to_full_rights: True`; open one more window. The way back is `back(receipt)`.

Do it with a second person who keeps a server session open. The invitation service needs the business system's public key first
(see "Invitations" below).

## The workflow

1. The administrator asks with a reason. Nothing opens. A question nobody answers ends after 24 hours.
2. The owner answers on the key phone, signed: at the computer with "Confirm a change from the computer", or in the app once it has a
   screen for it.
3. Within 30 minutes the administrator opens the page `/if/flow/full-rights/` of the sign-in service in the browser in which they are
   signed in as themselves, and uses their own passkey. That browser is then the full-rights account.
4. The rights end at a fixed time after that sign-in. The administrator or the owner can end them earlier. More time means a new question.
5. At the end the sign-in service deletes the account's sessions and tokens, switches the account off and takes back what would keep the
   rights. Within five minutes the owner is told what was done and what was found, and the comparison of people and rules
   ([content privacy](content-privacy.md)) runs at once.

**Exceptions**

| Situation | What happens |
|:--|:--|
| The business system or its job runner is down during a window | The session still ends at its time. The clean-up follows at the next event in the sign-in service, from the business system once it is back, or with `close_on_server()` |
| The sign-in service cannot be reached for the end | The owner is told once, 15 minutes after the latest end; it is tried again every five minutes |
| The administrator is removed or paused | The window ends within five minutes |
| The owner cannot be reached, or the business system is down | [Emergency on the server](../sop/super-admin-dual-approval.md): `open_on_server(username, reason, minutes)`. The owner is told, with the reason |
| A window nobody recorded | It is ended and the owner is told |
| The administrator lost their own passkey | A recovery link from the server first (`ak create_recovery_key`), then a new passkey, then the question |

## The rules (logic)

| Rule | Who, when | Where |
|:--|:--|:--|
| Nobody holds full rights in daily work; a reason; the owner approves on the key phone; 30 minutes; everything recorded | Owner, 27 December 2026 ("can we keep it 30min?") | `custom_hr/full_rights.py` |
| ~~One session of about an hour, approved by a second person the owner names~~ | Owner, 1 December 2026; for the sign-in service replaced by the line above | |
| The end is kept in the sign-in service, not only by a job | Owner's order, 27 December 2026 | the session's own end, set by the login stage |
| A separate account with no password, passkey, token or address, off outside a window | Technical: a person's own sessions never carry the rights | `full-rights/full_rights.py` |
| One window at a time; one sign-in for each approval | Technical | the same |
| The owner may approve their own question; it is recorded | Follows from "the owner approves"; differs from "nobody approves their own" (1 December 2026) | |
| An invitation may be made by the business system's account when it is signed | 27 December 2026; people without the app go to the owner first, **not built** | `native_recovery.may_invite` |

**What the clean-up takes back:** people and groups that gained full rights during the window, tokens the account made, new tokens of
programs and of anybody with full rights, passkeys and a password put on the account. **Only listed for the owner:** other people's new
tokens, changed flows, rules and mappings, and secrets that were looked at.

**Limits**

- Whoever has the rights can change these very rules within their time. That is noticed and told, not prevented.
- A token the account made works until the clean-up, not only until the session's end.
- The clean-up at an event needs authentik's worker. The session's end does not.
- Setting the server's clock back makes a session longer. Whoever controls the server has full rights anyway: `ak create_admin_group`,
  `ak shell`, the database.
- `ak create_recovery_key` for the full-rights account gives a session that is deleted at its own sign-in event, when the worker runs. For
  a person's own account it gives an ordinary session without full rights.
- A secret that was read during a window stays known: change it when the report lists one.

## In the code

Business system: `custom_hr/full_rights.py`, its calls in `full_rights_api.py`, the record `Full Rights Window`, the job
`full_rights.tick` every five minutes. Sign-in service: `integrations/authentik/full-rights/`.

| Call | Who | Refusals |
|:--|:--|:--|
| `ask(reason)` | administrator | `administrator_unknown`, `reason_needed`, `case_waits_already` |
| `mine()` | administrator | `administrator_unknown` |
| `waiting()`, `owner_full_rights_list()` | owner | `owner_only`, `phone_only` |
| `question(case)` | owner at a computer | `computer_only`, `sign_in_again`, `not_allowed`, `owner_only`, `case_unknown`, `case_closed`, `administrator_unknown`, `signature_needed` |
| `owner_full_rights_decide(case, approve)` | owner, signed | `phone_only`, `owner_only`, `case_unknown`, `case_closed`, `administrator_unknown`, `window_open_already`, `signin_unavailable` |
| `finish(case)`, `owner_full_rights_end(case)` | that administrator or the owner | `case_unknown`, `signin_unavailable`, `phone_only` |

Notices: `notice_full_rights_asked`, `notice_full_rights_opened`, `notice_full_rights_refused`, `notice_full_rights_ended`,
`notice_full_rights_found`, `notice_full_rights_server`, `notice_full_rights_unknown`, `notice_full_rights_not_checked`.

**Setting (owner):** `full_rights_minutes` 30 (10 to 60). The sign-in service refuses anything outside this range too.

**Invitations.** After the move an administrator has no right to make one outside a window. The invitation service accepts an invitation
made by a person with full rights, or by an account of the business system's group with the business system's signature over the name,
person, address, flow, end and number of tries. It reads the public key and the group from `erp-invitations.json` beside its data.

## SOPs and related guides

- [Full rights: the owner's yes, and the emergency](../sop/super-admin-dual-approval.md)
- [The owner and administrators](owner-and-administrators.md), [content privacy](content-privacy.md), [sign-in](sign-in.md)
