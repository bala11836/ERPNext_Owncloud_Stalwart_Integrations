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
| Administrator | prepares: types the mailbox on the person in the sign-in service. It opens nothing until the owner approves |
| Operator | has access to the server; runs the set-up and the emergency opening |

## 2. Setting it up from scratch

1. The business system reaches the sign-in service (`cloud_signup_authentik`). Its account is a service account and no administrator.
2. On the business system's server: `bench --site <site> execute erpnext_drive_integrations.custom_hr.content_guard.public_key`. Put the
   answer into the profile of [content-guard](../../integrations/authentik/content-guard/README.md); run `plan`, `apply`, `check` with
   `signed_only` false. "Impersonate" is off from here on; mail works as before.
3. `... execute erpnext_drive_integrations.custom_hr.content_guard.start`. It answers who has which mailbox and who is in which group.
   **The owner reads this list:** what is wrong in it now would be approved.
4. When `without_signature` is empty: `signed_only` true, `apply` and `check` again. The owner is told once that the claims' rules
   changed, and approves it. From here on only an approved mailbox opens.
5. Documents: the [emergency account](../sop/documents-emergency-account.md).
6. Optional, not tried: Drive's Admin only by the owner's signature (`drive_admin`, and Drive's role driver `oidc`), see the tool's README.

**An installation that already runs** takes the same steps, in the same order. **The way back:** `rollback` with the receipt of the tool, then
`content_guard.stop`; for the documents app `emergency.rollback`. Each puts back what it found.

## 3. The workflow

1. **A person gets a mailbox.** The administrator types it in the sign-in service. Within five minutes the owner is told. The owner
   approves: the business system signs it and it opens. The owner refuses: the old value is put back.
2. **A mailbox is taken away.** The administrator removes it. Nobody is asked, because nothing opens.
3. **Something else changes** (a sign-in name, a mail address, a chat name, a group that opens content, an administrator of the sign-in service, a
   claims' rule): the owner is told once. Approved, it is the new state. Refused, it stays in the list until somebody puts it back.
4. **"Impersonate" is switched on again:** told once. It cannot be approved, only switched off.
5. **Once, for something in the documents app that needs full rights:** the operator opens the emergency account for an hour, the owner types the password.

## 4. The rules

- **One person, one signature.** The signature covers the account's own number, so it works for nobody else, also not after a renaming.
  "One mailbox, one account" would be wrong: shared mailboxes are the normal case ([SOP](../sop/mailboxes-and-membership.md)).
- **Acting as somebody else gives no mail and no chat,** even if "impersonate" is on again. The Desk refuses it too (`portal/same_person.py`).
- **Taking away is free, giving is a decision.** Names of people who left stay reserved: a new account with one of them is told.
- **A sign-in service that does not answer** is no difference. After an hour the owner is told once that nothing could be compared.
- **Chat has no administrator** and no address that leads to Synapse's admin interface. **Drive's Admin is only the owner's.**
- **The documents app has one superuser,** the emergency account: off, for at most four hours at a time, at an address that works once.

**What stays open**

- Whoever administers the sign-in service can still make a recovery link for Priya's account and sign in as Priya. Priya's own passkeys stay, and
  the service's event log shows it. Nothing here stops or tells it.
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
changed since it was read), `server_only` (not started, or its state cannot be read), `content_not_read` (the sign-in service did not answer or refused).

**On the server:** `public_key`, `start`, `changes_on_server`, `decide_on_server`, `drive_admin`, `stop`.

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `cloud_content_guard.groups` (site config) | `Mail Archive Readers`, `authentik Admins` | more names; the two always count, and every administrator of the sign-in service whatever the group | operator |
| How often | every 5 minutes | fixed in code | - |
| Silence before the owner is told | 1 hour | fixed in code | - |
| Emergency account | 60 minutes, 5 tries | 1 to 240 minutes, for each opening | operator |

**What a comparison costs:** three requests up to 100 accounts and one more for each further 100, every five minutes. Nothing is written unless something changed.

## 6. Drive's own log (not built)

Drive has a service that writes down who read, shared and deleted which file. What it needs is with the owner; it is not switched on.

## 7. Not tried yet

The tool on a real authentik; a webmail sign-in with a refused and an approved mailbox; a real update of authentik (its own
mappings may change: the owner is then asked once); Drive with the role driver `oidc`; Paperless itself starting with the emergency account.

## 8. Texts that wait for the owner

Until they are agreed the owner sees the code.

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
| `content_not_read` | The sign-in service did not answer. Nothing was changed. Try again. |

The emergency page of the documents app: "Emergency sign-in", "Password", "Sign in", "This password is not right. Try again."

## 9. SOPs and related guides

- SOPs: [acting as somebody else is off](../sop/admin-impersonation.md), [mailboxes](../sop/mailboxes-and-membership.md),
  [mail archive](../sop/mail-archive-access.md), [the documents app's emergency account](../sop/documents-emergency-account.md),
  [Drive's Admin](../sop/drive-spaces-and-access.md).
- Guides: [the owner and the administrators](owner-and-administrators.md), [mail](mail.md), [documents](documents-dms.md), [chat](chat.md).
