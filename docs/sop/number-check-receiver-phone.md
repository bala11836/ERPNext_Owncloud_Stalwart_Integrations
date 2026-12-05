# SOP: The number check's receiver phone (P184)

**Purpose:** keep the phone that receives people's verification messages working. People verify their mobile number
by sending an SMS with a one-time code to a company SIM. That SIM sits in a company phone that runs our own app as
the receiver: the app hands every SMS it gets to the business system, which decides whether it matches. The phone
decides nothing and keeps no code. While the phone is off, out of signal or signed out, nobody's number check can
complete (the project manager's [in-person check](number-check-in-person.md) still works).

**Who:** the admin sets it up and handles its alerts. One named keeper (a role the admin appoints, with a deputy)
looks after the phone day to day. The receiver account and the people behind these roles are in the private
companion.

**When:** once at set-up; a look every working day; at once when the alert "The number check's receiver phone is
not checking in" arrives; whenever the phone, the SIM or the keeper changes.

## Setting it up (admin)
1. Use a company phone kept for this only, with the company SIM whose number is the site's receiving number
   (the deployment profile's `cloud_number_check`, `to`). No personal accounts, no other apps, a screen lock only
   the keeper and the admin know.
2. The receiver account is an account of its own, not a person's daily account. Give it the role **SMS Receiver**
   and nothing else. It approves nothing and sees no business data.
3. Sign the app in on that phone as the receiver account. The phone becomes that account's key phone through the
   usual phone sign-up, so its approvals are recorded like anyone's. Only a key phone is accepted: a tablet, a
   browser or a second device is refused.
4. In the app, switch on the receiver mode and allow it to read SMS when Android asks. Switch off battery saving
   for the app, so Android does not stop it.
5. Keep the phone on a charger, in a locked place with good mobile signal and Wi-Fi.
6. Test it: start a number check on another phone and send the SMS. The check shows "Verified" within a minute.
   Then look at the admin inbox: no open alert about the receiver phone.
7. Record in the private companion: the phone, the SIM's number and plan, its renewal date, the keeper and the
   deputy, and where the phone is kept.

## Every working day (keeper)
- The phone is on, charging, shows mobile signal and data, and the app is open in receiver mode.
- The SIM is active: it can receive an SMS (send one from your own phone once a week; any text will do).
- Nothing else was installed and nobody else used the phone.

## The SIM (keeper, admin)
- Renew or recharge the SIM before its date; an expired SIM receives nothing and the system cannot tell why. Put the
  date in the admin's calendar when the SIM is bought.
- The SIM is never moved to another phone except by this SOP ("Changing the phone").

## When the alert arrives (admin, with the keeper)
The business system expects a check-in from the phone every few minutes (`number_check_receiver_beat_minutes`,
default 5). After three missed check-ins the admin gets the alert, by mail at once. It closes by itself at the next
check-in.
1. Is the phone on and charged? Start it; open the app.
2. Does it have data (Wi-Fi or mobile)? Without data the SMS still arrive on the phone and are handed over when the
   data returns: a code counts from when its SMS arrived, so people who sent in time are still verified.
3. Is the app signed in and in receiver mode? Sign in again as the receiver account if it was signed out.
4. Did Android stop the app? Open it and check the battery setting of step 4 above.
5. If the alert says no account holds the role, or the phone never checked in: do "Setting it up" from step 2.
6. If it cannot be fixed within the hour: tell the project managers, who verify waiting people
   [in person](number-check-in-person.md).

## Changing the phone, the SIM or the keeper
- **A new phone:** sign the receiver account out on the old phone, move the SIM, and do "Setting it up" from step 3
  on the new one (a re-key of the receiver account, confirmed like any re-key). Wipe the old phone.
- **A new SIM or number:** the operator changes the receiving number in the deployment profile and deploys; then
  test as in step 6. Codes sent to the old number are lost; people start again.
- **A new keeper:** change the phone's screen lock, and record the change in the private companion.

## The phone is lost or stolen
1. Tell the admin at once. The admin takes the role SMS Receiver away from the receiver account and ends its
   sessions, and blocks the SIM with the provider.
2. Nothing can be verified from a stolen receiver phone: it holds no codes, and a code only counts when it comes
   from the number on the person's record. Messages it received may be read by whoever holds it: they hold a
   sender's number and a used or expired code, nothing else.
3. Set up a new phone with a replacement SIM as above.

## What is recorded
- Each number check keeps what happened to it (matched, wrong number, expired) and when; the admin reads them in
  the Desk (Phone Number Check).
- The alert and its closing are in the admin inbox. Set-up, changes and losses are recorded in the private
  companion.

## Not checked yet
- Whether the SIM's provider puts any condition on receiving verification messages on an ordinary SIM.
- The receiver mode on a real phone: Android's SMS permission, and the app staying awake for days.

AI-assisted by Claude Code.
