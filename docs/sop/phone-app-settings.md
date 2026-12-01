# Change the phone app's settings

**Status:** draft, applies when built (P141) · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

## Purpose

The phone app takes every operational number and choice from the server: which modules people see, lock times,
how dates and times are written, chat and mail choices, the automatic check-out, how old a location may be, and the
face numbers. A change reaches every phone at its next start, so a person decides it on purpose and checks it.

## Who

- **Admin** (System Manager): changes the settings.
- **Owner:** the security settings (marked "the owner only": the lock numbers, the photo size, the days a phone key
  may stay unused, the release's SHA-256, and the face numbers on Field Face Settings). The owner is a user listed in
  the server's private site config `custom_hr_owners` (set on the server, never from the Desk) who also holds the
  System Manager role.
- **HR managers** can read the settings.

## When

When the organisation decides to work differently (a module for a role, a longer automatic check-out), never to get
around a refusal for one person.

## Steps

1. Open **Phone App Settings** in the Desk (`/app/phone-app-settings`). Every field says its default and its allowed
   range. The face numbers are on **Field Face Settings** (`/app/field-face-settings`).
2. Change the value. To give a role its own modules, add a row under **Modules by role** (the role and its modules,
   one per line). A person with several listed roles sees all their rows' modules together; a person with none of
   them sees the company-wide list.
3. Save. The page refuses a value outside its range and names the setting.
4. Open **Phone App Settings Version** and check that a new version was written with your change.

## Checks

- A new settings version exists, with the time and your name.
- On a phone: after the app's next start, the change shows (for example the module appears or disappears).
- The automatic check-out and the location's age apply to new check-ins and captures only: an open entry keeps the
  check-out time it got at its check-in.

## Record

Frappe's version history (who, what, when) and the numbered settings versions, which are never changed or deleted.
Note why a security setting was changed in the private records.

## When it goes wrong

- Set the value back to the earlier one (the settings version shows what it was) and save. The phones take it at
  their next start.
- **An admin alert "A security setting was changed outside its page"** (or "A face security number ..."): someone
  wrote a security value without the page. It is not used. Find out who (the database and server logs), tell the
  owner, and have the owner save the page with the right value.
- **An admin alert "A phone app setting is out of range":** a stored value is outside its range, so its default
  applies. Open the page, correct it and save.

## Private companion

Who is listed in `custom_hr_owners` on each server.
