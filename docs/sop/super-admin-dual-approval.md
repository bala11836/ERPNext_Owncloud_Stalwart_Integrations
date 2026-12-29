# Dual approval for super-administrator access (A13)

**Status:** decided 1 December 2026 (P28); for the sign-in service built 27 December 2026, not in use yet · **Owner of this SOP:** owner · **Last reviewed:** 27 December 2026

## Purpose

Super-administrator access to the business system can change anything. P28 plans that two independent people
approve it, with their own passkeys. Two open sessions or two authenticators on one identity are not two people.

## Who

- **Owner:** decides the model, and who may request and approve.
- **Two approvers:** named by the owner.

## When

Before a privileged session or a sensitive change, once the model is built.

## Steps (today)

Until P28 is built there is no second approval in the system. Today:
1. Super-administrator work is done only by the people the owner names, and only for the task at hand.
2. The owner is told **every time**, before it starts, and the work is recorded afterwards.
3. Direct `Administrator` sign-in, API tokens and impersonation ([A6](admin-impersonation.md)) follow the same rule.

## Full rights in the sign-in service (owner, 27 December 2026)

In use after the move ([guide](../guides/full-rights.md)). Until then the steps above hold.

**The administrator**
1. In the Desk: Admin, "Full rights for a short time", "Ask the owner". Give a reason that says what for, for example "connect the new mail program". A lost passkey is no reason: that person asks for a
   new key on their own phone, or shows their ID in person.
2. After the owner's yes, within 30 minutes: press "Open full rights" on the same page, in the browser you are signed in with, and use your passkey.
3. A program needs access: make its account in the window, then have its access made on the server **after** the end, with
   `program_token(account, name, file)` ([README](../../integrations/authentik/full-rights/README.md)). One made in the window is deleted at
   its end. Bring the file to where the program reads it, then delete it.
4. Do only that work. End it when done; it ends by itself after 30 minutes.
5. An app password you made for yourself while somebody else's window was open is deleted at its end too: make it again afterwards.
6. Never put the business system's account into "authentik Admins", also not for a moment.

**The owner**
1. Before the yes: do you know this administrator asked, and does the reason fit? When in doubt, call them.
2. After the end: read what was done. Something that does not fit the reason: ask the administrator the same day.
3. An open invitation or recovery link for you or an administrator that you did not ask for: call at once. Whoever has the link can sign in
   as that person. Have it deleted.
   A new passkey that is not yours or that person's: the same.
4. "Opened full rights on the server, not through you": if you did not know about it, call that administrator at once.
5. "We could not check that ... have ended" (it comes every day until the end was seen) or "These people have full rights all the time": call the
   person who runs the server the same day.
6. Something was found and taken back, or the rules were changed: treat it as an incident. Run `check(profile)` on the server, then the
   comparison's list ([content privacy](../guides/content-privacy.md)). Change every secret the list says was looked at.

**Emergency on the server** (the business system is down, or the owner cannot be reached and it cannot wait)
1. Tell the owner first, or as soon as they can be reached.
2. `open_on_server('<username>', '<reason>', 30)`: the same page, passkey and end. The owner is told, with the reason, when the business
   system runs.
3. `close_on_server()` when done.
4. The administrator has no passkey any more: `ak create_recovery_key 10 <username>`, they add a passkey, then step 2.

**Every three months,** with the recovery check: open one window each way, and `check(profile)` is `[]`.

## Checks

- Every privileged session has a named person, a reason and a record.

## Record

Who, when, why and what changed, in the private operations repository.

## When it goes wrong

- **A privileged session nobody announced:** tell the owner at once; treat it as an incident.

## Private companion

The named people are in the private operations repository.

## The decided rule (owner, 1 December 2026; to be built under P28)

- Top-level admin rights are given for **one short session, about an hour**. In the sign-in service: 30 minutes (owner, 27 December 2026).
- Each session is approved by **a second person the owner names**; nobody approves their own. In the sign-in service: by the owner (27 December 2026).
- **Signing in as another user** (impersonation, [A6](admin-impersonation.md)) follows the same rule.
- **The same rule covers the server, deployment-tool and database administrators**, not only the business system.
- **Until it is built, the owner is told every time** (the steps above).
