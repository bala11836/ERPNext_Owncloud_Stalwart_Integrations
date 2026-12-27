# Admin impersonation in the sign-in service (A6)

**Status:** in use · **Owner of this SOP:** admin · **Last reviewed:** 27 December 2026

The workflow and its rules are in the guide [roles and access](../guides/roles-and-access.md).

## Purpose

The sign-in service lets an administrator act as another account. We use it for one thing: re-enrolling the
passkey of a service account that cannot do it itself, such as the mail archive reader (self-service recovery is
for staff only, `integrations/authentik/README.md`). Used for anything else, an administrator could act as a person
without their knowledge.

**The Desk refuses by itself** (owner, 27 December 2026): whoever acts as another account and opens the Desk or signs in to our phone
app reads "You cannot open the Desk as Ravi. Sign in as yourself." The service account is set up in the sign-in service only;
that still works.

## Who

- **Admin** (sign-in administrator): impersonates.
- **Owner:** is told each time: by the administrator for step 4, and automatically (mail and a message in the Desk) when somebody tried to open the Desk as another person.

## When

Only to set up or re-enrol a service account's passkey. Never to act as a person, to read their data or to test as
them (use a made-up account on the test site for that).

## Steps

1. Write down the reason before starting: which account, and why.
2. Impersonate the account in the sign-in service's admin screen. Do not open the Desk, Drive, mail or chat meanwhile.
3. Do only the one step (register the new passkey from an approved provider); end the impersonation at once.
4. Tell the owner: which account, when, why. The automatic message covers only an attempt to open the Desk.

## Checks

- The impersonation ended (the admin's own session is back).
- The account's new passkey works, and the old one is removed.
- After an update of the sign-in service or a change of its claims: the operator sees that the Desk still refuses (`integrations/authentik/login-claim/README.md`, step 5).

## Record

The sign-in service logs every impersonation. Write the reason, the account and the date in the private operations
repository as well.

## When it goes wrong

- **"MD tried to open the Desk as Ravi on 27 December at 14:30. It was refused." reaches the owner:** ask that administrator why. Nothing was opened in the Desk. Look in the sign-in service's
  event log whether Drive, mail or chat was opened as that person: those are not refused by the Desk.
- **The Desk opened as another person:** the claim is missing. Sign out, tell the operator (the README above) and the owner.
- **An impersonation that was not on this list appears in the event log:** tell the owner at once; treat it as an
  incident.

## Private companion

Which service accounts exist, and the log entries, are in the private operations repository.

**Decided** (owner, 1 December 2026), to be built under P28: signing in as another user follows the rule for
top-level admin rights ([A13](super-admin-dual-approval.md)): one short session, approved by a second person the owner
names, never self-approved. Until it is built, the owner is told every time (step 4). The Desk refusing by itself (27 December 2026) stays also after that.
