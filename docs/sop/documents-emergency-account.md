# The emergency account of the documents app

**Status:** draft, applies when built is released · **Owner of this SOP:** owner · **Last reviewed:** 27 December 2026

The rules are in the guide [content privacy](../guides/content-privacy.md).

## Purpose

An account with full rights in the documents app sees every document. So no person has one in daily work. One account, `emergency-access`, holds the
rights: it is off, and its password is with the owner. The operator can open it but does not know the password; the owner knows it but cannot open it.

## Who

- **Owner:** keeps the password, decides each opening, types the password.
- **Operator:** opens and closes it on the server.

## When

- Once: when this version is released (also on an installation that already runs).
- Afterwards only for a task nothing else can do, such as a workflow or a setting for everybody, or a person's rights.

## Steps

All commands run in the documents app's container. `manage.py shell -c "from cloud_session import emergency as e; print(<command>)"` is written as `<command>`.

**Once, on an installation that already runs:**
1. Take `CI_DMS_PAPERLESS_PAPERLESS_ADMIN_USER`, `_PASSWORD` and `_MAIL` out of the private deployment profile. The renderer leaves them out and
   warns while they are there.
2. Deploy. The account is made by itself, off and without a password. The named administrators still have their rights.
3. The owner sets the password, at the operator's screen or over a shared terminal, typing it themselves:
   `manage.py changepassword emergency-access`. At least 16 characters, kept in the owner's password manager.
4. Try the opening below once, **before** anybody loses rights.
5. `e.plan()`, then `e.apply('/usr/src/paperless/data/superusers-receipt.json')`. The named administrators become ordinary people: they see their own
   documents and the shared ones. Keep the receipt with the release record.
6. `e.check()` must be `[]`. A line "may change people or groups" names somebody who could set another person's password: take that right away.
7. The document worker still files a new document of the shared office space.

**Each opening:**
1. The owner says yes, for one task and one hour. Write down both.
2. `e.open_for(60)` prints an address. Put the documents app's address before it. It works once.
3. The owner opens it and types the password. The task is done with the owner present.
4. `e.close()`. Forgotten, it closes by itself when the time is over, and at every restart.

## Checks

- `e.state()` says `open` false and `to_do` empty.
- Quarterly: the same, and the documents app's log (`paperless.auth`) shows no opening that is not written down.

## Record

The date, the task, who opened it and when it was closed: in the private operations repository. The app's log keeps openings, wrong passwords and closings.

## When it goes wrong

- **The way back to the old rights:** `e.rollback('<receipt>')`.
- **The password works only on that page,** not in another program (Basic). A session from an earlier opening does not come back.
- **"Ended: ... became a superuser" or "had another name" in the log:** somebody tried to keep the rights beyond the hour. They are gone; tell the owner. Lines
  "After the emergency account was open" name what is still to be put right.
- **Five wrong passwords:** it closes. Open it again; it needs a new address.
- **The owner lost the password:** the owner sets a new one, as in step 3.
- **"Refused: ... was to become a superuser" in the log:** somebody tried it. Tell the owner.

## Private companion

The openings, the receipt's place and the app's address.
