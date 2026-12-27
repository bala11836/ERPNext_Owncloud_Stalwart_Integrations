# Mail, files, chat and documents: no administrator opens them

**State:** built on 27 December 2026, not released, **not tried with the real sign-in service, mail server, Drive or documents app**; the
phone app's screen for the owner's decision does not exist yet. Tried with stand-ins, and the documents part with a real Django.
Development is assisted by AI agents.

## 1. What it is for, and who uses it

An administrator runs the systems and has no business in personal content (owner, 26 December 2026: Drive, mail and chat follow the
same rule as personal records). The sign-in service was the way around it: whoever administers it could act as somebody else, or
write Priya's mailbox on their own account.

| Role | Does |
|:--|:--|
| Owner | approves who gets which mailbox, who reads the archive, and every change of a name; keeps the emergency password of the documents app; alone holds Drive's Admin |
| Administrator | prepares: types the mailbox on the person in the sign-in service. With `mailbox_approval` at `on` it opens nothing until the owner approves |
| Operator | has access to the server; runs the set-up and the emergency opening |

## 2. Setting it up from scratch

1. The business system reaches the sign-in service (`cloud_signup_authentik`). Its account is a service account and no administrator.
2. On the business system's server: `bench --site <site> execute erpnext_drive_integrations.custom_hr.content_guard.public_key`. Put the
   answer into the profile of [content-guard](../../integrations/authentik/content-guard/README.md); run `plan`, `apply`, `check` with
   `signed_only` false. "Impersonate" is off from here on; mail works as before.
3. `... execute erpnext_drive_integrations.custom_hr.content_guard.start`. It answers who has which mailbox and who is in which group.
   **The owner reads this list:** what is wrong in it now would be approved.
   A name in `without_signature`: run `start` again; it stores only what is missing.
4. `signed_only` true, `apply` and `check` again. The claims' rules changed by that: the owner approves it. Mail still works as before,
   because the owner's setting `mailbox_approval` is `watch`: a mailbox that is not approved opens, and the owner is told.
   **It stays at `watch` in production until the texts of section 8 are agreed and the phone app has a screen for the decision.** Until then
   what the owner should read stands only in the administrators' error log ("Content guard: ..."), and the operator shows it to the owner.
   Before the owner sets `on`: `content_guard.changes_on_server` lists the mailboxes that would close.
5. Documents: the [emergency account](../sop/documents-emergency-account.md).
6. Optional, not tried: Drive's Admin only by the owner's signature (`drive_admin`, and Drive's role driver `oidc`), see the tool's README.

**Before a planned stop of the business system** (an update, a move), because `watch` ends an hour later: run `content_guard.start`, whose `without_signature` must be empty, and
`content_guard.changes_on_server`, whose mailboxes would be closed meanwhile: the owner decides about them first. Compare the clocks of the two servers (`date -u` on each, not more than a
minute apart), also after the stop.

**An installation that already runs** takes the same steps, in the same order. **The way back:** `rollback` with the receipt of the tool, then
`content_guard.stop`; for the documents app `emergency.rollback`. Each puts back what it found.

## 3. The workflow

1. **A person gets a mailbox.** The administrator types it in the sign-in service. Within five minutes the owner is told. The owner
   approves: the business system signs it. The owner refuses: the old value is put back. Before the owner's answer it opens at `watch` and
   `off`, and stays closed at `on`. Our own onboarding gives nobody a mailbox (an invitation fixes only the sign-in name and the mail
   address), so nothing counts as approved by itself.
2. **A mailbox is taken away.** The administrator removes it. Nobody is asked, because nothing opens.
3. **Something else changes** (a sign-in name, a mail address, a chat name, a group that opens content, an administrator of the sign-in service, a
   claims' rule): the owner is told once. Approved, it is the new state. Refused, it stays in the list until somebody puts it back.
4. **"Impersonate" is switched on again:** told once. It cannot be approved, only switched off.
5. **An administrator does something in the sign-in service** that leaves no difference: changed and put back, a password set, a secret key
   looked at, a sign-in flow, policy, source, provider, access key or passkey changed, somebody signed in by a recovery flow. Read from the
   service's own event log and told; the same administrator at the same thing again only after an hour. It stays in the list until the owner
   has decided; there is nothing to put back.
6. **Once, for something in the documents app that needs full rights:** the operator opens the emergency account for an hour, the owner types the password.

## 4. The rules

- **One person, one signature.** The signature covers the account's own number, so it works for nobody else, also not after a renaming.
  "One mailbox, one account" would be wrong: shared mailboxes are the normal case ([SOP](../sop/mailboxes-and-membership.md)).
- **Acting as somebody else gives no mail and no chat,** even if "impersonate" is on again. The Desk refuses it too (`portal/same_person.py`).
- **Taking away is free, giving is a decision.** Names people have or had stay theirs: somebody else with one of them is told. A first
  chat name, sign-in name or mail address nobody has or had is not. A first mailbox always is: it may hold mail without having a person.
- **The gravest first, and one of each kind in turn.** At most ten notices at one comparison: "impersonate", rules and administrators first, then
  one of each other kind in turn, the oldest accounts first. So no flood of made-up changes holds back a real one. "More changes wait" says so, at most
  once an hour. Of made-up or set-up things 200 of a kind stand in the list, and one line says there were more; accounts that exist always stand in it.
- **A lost signature** of an approved mailbox is stored again at the next comparison.
- **A missing, altered or old setting at the sign-in service counts as `on`,** and is put back within five minutes. `off` and `watch` are signed
  for one hour and renewed every half hour, because every site begins at `watch`: without an end, an administrator could keep that signature and put it back for
  good. **When the business system is away for days,** the setting therefore becomes `on` after at most an hour. The signatures of approved mailboxes have no end: they
  stay open. Closed is only a mailbox that the owner has not approved, until the business system is back.
  An end more than two hours ahead does not count either, so a wrong clock of the business system makes the setting `on`, never `watch` for a year.
- **Without the event log the comparison goes on:** people, rules and the setting. That the log cannot be read is told after an hour and every day.
  An empty log is no proof: the business system stores the setting every half hour, also at `on`, and the log must show that. When it does not for an hour, it
  counts as not read.
- **Until a text is agreed the owner sees nothing,** never a bare code; the administrators' error log has it, and it is told as soon as the
  text is there.
- **A sign-in service that does not answer** is no difference. After an hour the owner is told that nothing could be compared, and again every day it lasts.
- **Chat has no administrator** and no address that leads to Synapse's admin interface. **Drive's Admin is only the owner's.**
- **The documents app has one superuser,** the emergency account: off, for at most four hours at a time, at an address that works once.

**What stays open**

- Whoever administers the sign-in service can still make a recovery link for Priya's account and sign in as Priya. Priya's own passkeys stay, and
  the service's event log shows it. Nothing here stops or tells it.
- Making a recovery link leaves nothing in the event log; only its use is told. The switch "impersonate" is compared, but on and off again
  between two comparisons is seen only when somebody used it.
- They can delete events. One that was read before (the last ten minutes) is missed and told; a change, its undoing and the deletion of both
  events within five minutes is not seen.
- What is changed on the server itself (`ak shell`, blueprints, the database) is not in the event log. What the business system's own account
  does is not told; looking at its key is.
- A signature of the setting `watch` from the last hour can be put back after the owner chose `on`: up to five minutes, and the owner is told.
- They can rewrite the claims' rules. The owner is told within five minutes.
- A mailbox a person had, with the owner's approval, and lost can be put back with its old signature. The owner is told within five minutes.
- A changed chat name or sign-in name counts at once in chat and Drive. The owner is told within five minutes; it is not prevented.
- Until Drive's role driver is changed, an Admin of Drive can make another one, and nothing here sees it.
- The person with access to the server can do everything.

## 5. In the code

| Part | Where |
|:--|:--|
| The approved state, the signature, the comparison | `erpnext_drive_integrations/custom_hr/content_guard.py` (kept sealed in the sign-in registry, outside the database) |
| The sign-in service's half | `integrations/authentik/content-guard/content_guard.py` |
| The documents app | `integrations/dms/cloud_session/emergency.py` |
| Tests | `tests/test_content_guard.py`, `tests/test_content_privacy_setup.py`, `integrations/dms/test_native.py` (a real Django) |
| Register | AUTHENTIK-24, DMS-7 |

**Calls** (phone app, the owner): `content_guard.content_changes` (GET) and `content_guard.content_change_decide` (POST: `ids`, `approve`, `request_id`; answers
`stays`, what only the sign-in service can put back). Refusals: `phone_only`, `owner_only`, those of every owner decision, `not_found` (the list
changed since it was read), `server_only` (not started, or its state cannot be read), `signin_service_error` (the sign-in service did not answer
or refused), `request_too_old` (a comparison was faster: ask again).

**On the server:** `public_key`, `start`, `changes_on_server`, `decide_on_server`, `drive_admin`, `stop`.

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `cloud_content_guard.groups` (site config) | `Mail Archive Readers`, `authentik Admins` | more names; the two always count, and every administrator of the sign-in service whatever the group | operator |
| `mailbox_approval` (Phone App Settings) | watch | off: nobody is told of a mailbox; watch: it opens, the owner is told; on: it stays closed until the owner approved it | owner |
| `cloud_content_guard.recovery_flows` (site config) | our own recovery flow and the brand's | more slugs; the two always count | operator |
| How often | every 5 minutes | fixed in code | - |
| How long a signed `off` or `watch` counts | 1 hour, renewed at half | fixed in code | - |
| Silence before the owner is told | 1 hour, then daily | fixed in code | - |
| Emergency account | 60 minutes, 5 tries, only on its own page; a session ends with its opening; it keeps its name and number, and whoever became a superuser meanwhile is none afterwards | 1 to 240 minutes, for each opening | operator |

**What a comparison costs:** four requests up to 100 accounts and 100 events and one more for each further 100, every five minutes; one more
when somebody signed in. The number of accounts has no limit.

## 6. Drive's own log (not built)

Drive has a service that writes down who read, shared and deleted which file. What it needs is with the owner; it is not switched on.

## 7. Not tried yet

The tool on a real authentik; a webmail sign-in with a refused and an approved mailbox; a real update of authentik (its own
mappings may change: the owner is then asked once); Drive with the role driver `oidc`; Paperless itself starting with the emergency account.

## 8. Texts that wait for the owner

Until they are agreed the owner sees none of these, and no code either: they stand in the administrators' error log.

| Code | Proposal |
|:--|:--|
| `notice_content_mailbox` | {name} was given the mailbox {value}. Used by: {others}. Do you agree? |
| `notice_content_username` | {name} now has the sign-in name {value}. Used by: {others}. Do you agree? |
| `notice_content_email` | {name} now has the mail address {value}. Used by: {others}. Do you agree? |
| `notice_content_chat` | {name} now has the chat name {value}. Used by: {others}. Do you agree? |
| `notice_content_groups` | {name} is now in: {value}. Do you agree? |
| `notice_content_drive_admin` | {name} became Drive's administrator without your approval. |
| `notice_content_rules` | The rules for opening mail, files and chat were changed: {name}. Did you know about this? |
| `notice_content_impersonate` | Administrators can sign in as other people again. Have it switched off. |
| `notice_content_silent` | We could not check for 1 hour who may open mail and files. Call the person who runs the server. |
| `notice_content_unreadable` | The list of who may open mail and files is missing or was changed. Call the person who runs the server. |
| `notice_content_account` | {by} changed {name}'s account in the sign-in service. Did you know about this? |
| `notice_content_setup` | {by} changed the sign-in service: {name}. Did you know about this? |
| `notice_content_secret` | {by} looked at or renewed a secret key of the sign-in service. Did you know about this? |
| `notice_content_recovery` | {name} signed in with a recovery link. Did you know about this? |
| `notice_content_log` | Part of the sign-in service's record is missing. Call the person who runs the server. |
| `notice_content_more` | {count} more changes wait in the list. |

`{by}` is "Somebody" where the service does not say who. `{name}` of a set-up is, for example, "sign-in flow default-authentication".

The emergency page of the documents app: "Emergency sign-in", "Password", "Sign in", "This password is not right. Try again."

## 9. SOPs and related guides

- SOPs: [acting as somebody else is off](../sop/admin-impersonation.md), [mailboxes](../sop/mailboxes-and-membership.md),
  [mail archive](../sop/mail-archive-access.md), [the documents app's emergency account](../sop/documents-emergency-account.md),
  [Drive's Admin](../sop/drive-spaces-and-access.md).
- Guides: [the owner and the administrators](owner-and-administrators.md), [mail](mail.md), [documents](documents-dms.md), [chat](chat.md).
