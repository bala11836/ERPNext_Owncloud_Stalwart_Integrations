# Acting as somebody else in the sign-in service is off (A6)

**Status:** draft, applies when the release that brings it is live; until then no administrator uses it either · **Owner of this SOP:** owner · **Last reviewed:** 27 December 2026

The rules are in the guides [content privacy](../guides/content-privacy.md) and [roles and access](../guides/roles-and-access.md).

## Purpose

The sign-in service can let an administrator act as another account ("impersonate"). With it an administrator could open anybody's mail, files or chat.
So it is off, for everybody. Its only use, the passkey of an account nobody signs in to by themselves, is done from the server.

## Who

- **Owner:** decides that the account gets a new passkey, and is told when "impersonate" is on again.
- **Operator:** makes the recovery key on the server.
- **The person who will use the account** registers the passkey, never the operator.

## When

A service account a person signs in to (the mail archive reader) needs its first or a new passkey.

## Steps

1. The owner says yes: which account, why, and who will hold the passkey. Write it down.
2. From a root shell on the server: `docker exec <server container> ak create_recovery_key 10 <username>`. It prints a path that works for 10 minutes.
3. The person who will hold the passkey opens the path at once, in a private window, and is signed in as that account. They add a passkey from an approved
   provider under their own MFA devices, remove the old one, and sign out. Nothing else is opened.
4. Sign in once with the new passkey.

## Checks

- The account has exactly one passkey, and it works.
- On the server, `check(profile)` of `integrations/authentik/content-guard` is `[]`: "impersonate" is off.
- The path is in no log, ticket or chat.

## Record

The account, the reason, who made the key and who registered the passkey, with the date: in the private operations repository. The sign-in service's event log has
the recovery key's use.

## When it goes wrong

- **The owner is told that administrators can sign in as other people again:** ask who switched it on and why, and run `apply` of the content guard. An incident
  when nobody can say.
- **"MD tried to open the Desk as Ravi on 27 December at 14:30. It was refused.":** the second lock of the business system worked. "Impersonate" must have been on: do both.
- **The key ran out:** make a new one; the old one is void.
- **A recovery key in the event log that is not written down:** somebody may have signed in as that person. Tell the owner at once; an incident.

## Private companion

Which service accounts exist, and the log entries, are in the private operations repository.

**Replaced:** until 27 December 2026 an administrator impersonated the account for this and told the owner. The decision of 1 December 2026 (a second person approves,
[A13](super-admin-dual-approval.md)) is not needed while it is off.
