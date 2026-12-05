# SOP: The first admin's phone key (one-time bootstrap)

**Purpose:** give the first admin of a system their phone key. Verify and approve happen only on a key phone (P172),
and on the first day nobody has one, so the first sign-up cannot be decided the normal way. The owner approves that
one request on the server. After it, every approval happens on a key phone.

**Who:** the owner, or a person the owner names for that day, together with the operator who has access to the
server. The first admin is present with their phone.

**When:** once per system (production; a rebuilt system; a test system that is reset), before anyone else signs up.
Never to replace a key: a person who had a key re-keys the normal way.

## Before starting
1. The first admin has an active account in the business system with the admin role, and an active account in the
   sign-in service (not a sign-in administrator: those get their key from a sign-in administrator).
2. The owner (or the named person) meets the admin and sees an original identity document.
3. On the admin's phone, check the list of fingerprints and faces with them: only their own.

## Steps
1. The admin installs the phone app and presses **Request access**. The phone shows a 6-digit check code.
2. The operator finds the request's name in the business system (Phone Sign-up Request, newest, state "Pending
   identity") and checks the name and mail address on it with the admin.
3. The operator runs, on the business system's server (the site name and container are in the private companion):

       bench --site <site> execute erpnext_drive_integrations.phone_app.signup.bootstrap_first_admin \
         --kwargs "{'name': '<request>', 'check_code': '<code on the phone>', 'id_document': '<document seen>', 'issued_by': '<owner, or the named person and their role>'}"

4. The answer says `Approved` and `bootstrap: True`. Within moments the app receives its invitation and makes its
   key; the admin confirms with their fingerprint.
5. The admin signs in on the phone and approves the next people (the project managers) there.

## What is recorded
- On the request: "First admin bootstrap", who issued it, the document seen, the time, and a line on its timeline.
- An alert to the admins' inbox.
- The operator writes the date, the system and who issued it in the private records (release log).

## When it goes wrong
- **`bootstrap_closed`:** someone already has a phone key, or an earlier bootstrap approval is still waiting for its
  phone. Use the normal approval on a key phone; or wait until the earlier invitation has run out, or refuse that
  request in the business system, then run it again.
- **`not_an_admin`:** the account does not hold the admin role. The bootstrap is for the first admin only.
- **`check_code_wrong`:** read the code again from the phone that asked. A new request has a new code.
- **`expired`:** the admin presses Request access again.
- **`signin_admin_account`, `no_signin_account`, `no_erp_user`:** set the accounts right (see "Before starting").
- **The phone was lost before anyone else enrolled:** remove its key in the sign-in service, refuse the old request,
  and start again from step 1.

AI-assisted by Claude Code.
