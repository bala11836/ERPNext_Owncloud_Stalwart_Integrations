# The last resort: naming the owner on the server

**Status:** draft, applies when built (P398; the commands are built and tried with stand-ins, never on a server) · **Owner of this SOP:** owner ·
**Last reviewed:** 28 December 2026

The rules are in the guide [the owner and the administrators](../guides/owner-and-administrators.md).

## Purpose

When nothing on the phone helps, full access to the server does. It goes past every rule, so nothing but people guards it.

## Who

The operator, together with the owner in person. A second person watches and signs the record.

## When

- The owner lost the phone, the master password and the recovery email, and the administrators cannot vote.
- The record of the owner is damaged: calls of administrators answer `owner_record_unreadable`.
- The database was restored or repaired by hand.
- Ownership went to the wrong person.

## Steps

`<site>` and the container are in the private companion.

**A. Naming the owner**

1. The operator sees the person and an identity document. By phone alone is not enough.
2. Back up the database and the site's configuration.
3. **First the keys, then the command.** In the sign-in service somebody with full rights there ([emergency](super-admin-dual-approval.md)) opens the
   owner's account, removes every phone key that is not in the owner's hand (the lost phone's, a stranger's) and ends all its sessions. After the command
   whoever holds a key of that account could confirm as the owner. If a wrong person became the owner under an account of their own, that account is
   blocked first ([lost phone](lost-phone-end-all-sessions.md)).
4. Put exactly one account, the owner's, into `custom_hr_owners` in the site's configuration, through the deployment profile.
5. Run `bench --site <site> execute erpnext_drive_integrations.custom_hr.ownership.take_from_server`.
6. **The owner's new phone gets its key,** if there is none yet. From the command until the owner confirms, the owner's account is treated as everybody's: the
   owner asks for a new key on the new phone and does the face check, and the project manager (without one the line manager or the HR Head)
   confirms it with the owner in front of them ([a new phone](app-key-enrolment-and-rekey.md)). An owner who also administers the sign-in service gets
   it there from another of its administrators.
7. The same day the owner confirms on their own phone, makes a master password, adds the recovery email and accepts their face
   ([SOP](owner-setup-and-passing-on.md), A4 to A6). Until then the phone's ways of getting ownership back are closed.

**B. After a restored or repaired database**

1. Look at who holds System Manager now. Take it from everyone who should not have it.
2. Run `bench --site <site> execute erpnext_drive_integrations.custom_hr.ownership.accept_on_server`. It takes the administrators **as they are at that
   moment**; without it people whose role was changed around the owner are refused (`admin_not_confirmed`).

## Checks

The owner's phone shows them as the owner; the administrators are the ones expected; each of them can sign in.

## Record

Date, reason, who ran it, who watched, both commands' answers, in the private records. The owner is told in writing, also when they were there.

## When it goes wrong

- **The owner cannot confirm (`several_owners`):** more than one person is named in the configuration. Leave one.
- **The command says that the owner must be named first:** step A4 is missing.
- **Somebody ran it without the owner:** treat the server as broken into ([secret exposure](secret-exposure-and-rotation.md)).

## Private companion

The site, the container, who has full access to the server.
