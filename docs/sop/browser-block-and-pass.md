# The browser is off: a pass, and the way back

**Status:** draft, applies when P198 is released and `browser_signin_block` is on · **Owner of this SOP:** admin · **Last reviewed:** 27 December 2026

## Purpose

With the owner's switch on, everybody signs in only with ERP Desktop, a thin client or our phone app (guide [sign-in](../guides/sign-in.md)). A pass opens any browser
for one person for at most 24 hours. Given to the wrong person, it opens what the switch closes.

## Who

An administrator gives a pass, never to themselves: another administrator or the owner does, and with one administrator only the owner or the operator. The owner switches the block on and off, decides who is in the Apple group, and reads every pass in the weekly report (27 December 2026; until then at once), at once only one for an administrator, the HR Head or the owner. The operator has the way back on the server.

## When

Before the switch is turned on; somebody has no PC for a day; all our clients fail; the iPhone app or the Apple client is out.

## Steps

1. **Before the switch (owner and operator):** read `report` in the business system and `browser_only` at the sign-in service: nobody may be left who has only a browser. People with only an
   Apple device must be in the Apple group. Tell everybody that ordinary browsers, a phone's too, and Drive's own programs stop, and that chat, and perhaps mail, on their phone will ask for a
   sign-in once. The owner signs in once through ERP Desktop or a thin client, stays there, then turns `browser_signin_block` on.
   **API keys (operator and owner, at the release that brings this rule):** on the test site, just refreshed from production, `bench --site <site> execute erpnext_drive_integrations.custom_hr.api_keys.with_a_key`
   names every account with a key. A program that still needs one gets an account of its own. In production the owner names these accounts in `api_key_accounts` right after `bench migrate`, before anything
   else: from the release on every other key is refused. A new key is made by the owner, or on the server.
   **Old Drive app tokens (operator, at the switch, in a quiet moment):** the front door must refuse them already (`https://<Drive>/auth-app/tokens` answers 403). Stop Drive, move `appauth.json` out of its data
   folder (`/var/lib/ocis` in the container), start Drive. This deletes everybody's, ours too: make the photo store's anew ([SOP](photo-store-drive-account.md)), enrol the document worker's people again
   ([SOP](document-worker-enrolment.md)) and run `host_check.py editor-setup`. Then delete the old file. (Read from Drive's code; not tried yet.)
2. **Give a pass (administrator):** make sure it is really that person who asks (see or call them; a mail or a chat message is not enough). In "PC Browser Block" add a row for them, or open the
   one they had, and write until when (at most 24 hours) and why. A longer pass needs a new reason. It ends by itself; deleting the row ends it at once. At its end the phone's chat, and
   perhaps its mail, ask for a sign-in once more: tell the person.
3. **All our clients fail (operator, on the server):** `let_in` for one administrator, or `off` for everybody (guide, point 6 of the closed browser). The owner is told by the system at once of `off` and of a pass for an administrator; call them too.
4. **Our app for an Apple device is out (owner):** turn `browser_apple_phone` or `browser_apple_mac` off. Open browser sign-ins on that kind of device end at once.
5. **Every month (owner):** read `browser_block.passes` (how often each administrator gave a pass, to whom and why) and `browser_block.apple_sign_ins`.

## Checks

`report` shows `signin_service: told`. `not_whole` for more than some minutes, or `unavailable`: see below.

## Record

The system keeps each pass with who, when and why for two years, where only the owner sees it. The owner has the weekly report.

## When it goes wrong

- **"Ravi's pass works, but the owner could not be told. Please tell them.":** the pass counts, but the owner has not heard of it (no owner is named, or the notice failed). Tell the owner yourself.
- **"Normal browsers are open again for everybody. This was done on the server. Did you know about this?"** (to the owner and the alert inbox, at once)**:** somebody on the server switched it off with `off`. Ask who and why; `on_again` when the clients work.
- **`browser_block_not_everywhere`, or `not_whole` in the report:** the sign-in service does not hold what the switch says for an hour: it was switched off there, it is still ending what was open, or
  chat does not answer. The operator looks at `check` there and at chat's sign-in service.
- **"... has not used ERP Desktop yet" when the owner turns it on:** the owner signs in through ERP Desktop or a thin client first. Do not work round it.
- **"They would be locked out. Nothing was changed." when the owner turns it on:** the sign-in service would refuse the owner's own computer, or did not answer. The operator compares the gate addresses in
  its profile with the login event of the owner's last sign-in there. With the code `gate_windows_not_seen` or `gate_thin_not_seen`: somebody signs in through that gate, and the client address of
  that login event must stand in the profile. Never switch on around it.
- **The owner reads that an administrator tried to open something as somebody else:** [acting as somebody](admin-impersonation.md). For Drive, mail and chat the notice comes within the hour.
- **`signin_person_check_day_limit`:** ten people's sessions were ended in 24 hours because they differed from the sign-in service. No more end that day. It is a fault in the set-up or an attack: the operator looks at once.
- **"This PC could not be confirmed":** ERP Desktop closed and opened again; then the PC's approval in the waiting list.
- **An administrator lost their passkey while the switch is on:** the new passkey can be made as ever ([first administrator](first-administrator-and-emergency-sign-in.md)); they then sign in on a
  client of ours, or the operator lets them in.

## Private companion

The addresses of the gates and the profile's place.
