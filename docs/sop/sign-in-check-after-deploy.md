# The sign-in and sign-out check after a deploy (A8)

**Status:** in use · **Owner of this SOP:** owner · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guides [sign-in](../guides/sign-in.md) and [the Desk](../guides/desk-portal.md).

## Purpose

The unit tests cannot see the live sign-in mapping or the browser's redirects. A deploy of the business system or
the sign-in service can break the approval claim, the passkey prompt or the sign-out path without any test failing.
A person checks it in a browser.

## Who

- **Owner** (or the operator, who reports the result to the owner).

## When

After **every** deploy of the business system or the sign-in service, on the test site first and on production after
promotion.

## Steps

1. In a fresh browser session (a private window), open the company website, then "Employee Zone".
2. The sign-in service asks for the passkey **once**; sign in with it.
3. The Desk opens. Open the business system, Drive, the document system and mail from the bar; none asks to sign in
   again.
4. Sign out from the person's button. You land on the company website.
5. Open the Desk's address again: the sign-in service asks for the passkey; nothing opens without it.
6. On the phone app: sign in and sign out once.

## Checks

- One passkey prompt per sign-in; no application asks again.
- After sign-out, no application opens without a new sign-in.
- A made-up account outside the approved-user group is refused.

## Record

The result, with the deployed commit, in the pull request (test) or the release record (production).

## When it goes wrong

- **A second prompt, a loop, or an application that stays signed in:** roll back the release on that stack
  ([production release](production-release.md)) and record what was seen.
- **"This identity is not approved":** check the approval claim mapping and `cloud_approved_claim`
  ([sign-in](../guides/sign-in.md), section 5).

## Private companion

The addresses to open are in the private operations repository.
