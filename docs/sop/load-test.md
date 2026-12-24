# The launch load test on the test site

**Status:** draft, applies when built (P144; on #218's line, not yet on main) · **Owner of this SOP:** operator ·
**Last reviewed:** 24 December 2026

## Purpose

At the start of a shift, every supervisor's phone syncs at about the same moment. The load test shows, before the
first release, whether the server answers in time with 30 to 50 supervisors at once. The face sync accepts only
phones that pass Google's hardware check, so the test uses a stand-in for that check, which works only on the test
site and only for made-up accounts (owner, 1 December 2026, decision 12). If the stand-in were left on, or reached
production, a phone without the hardware check could receive face data: so it is switched on only for the run and
off straight after.

## Who

The operator (the owner's agent or the admin), on the test server. Never on production.

## When

Before the first production release of the phone app (P144), and again after a change to the face sync or the
server's size.

## Steps

1. Check that nobody else is using the test ERP (the shared test site; ask the other sessions first).
2. Make sure the made-up QA accounts and site exist (the private seed tool). Their addresses end in
   `@attendance-qa.example.net` (P220); the stand-in ignores every other account, and `make_accounts` makes
   `fake-load-supervisorNN@attendance-qa.example.net`. Accounts left at the old `attendance-qa.example.invalid` domain: `remove_keys`
   closes the load accounts among them (test copy only); remove the seed's old accounts by hand, if any.
3. Switch the stand-in on until a time at most 8 hours ahead, in the test site's config:
   `custom_hr_face_test_stand_in_until: "<date> <time>"` (the site's local time). A later time does nothing; the
   stand-in also ends at the next deploy. It has no effect unless the site is a marked test copy (tier `test`,
   `cloud_test_copy`).
4. Make the load accounts, a made-up worker in each one's team, and their keys:
   `bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.make_accounts --kwargs
   '{"count": 40}'`. The keys file is written in the folder the ERP containers share with the host
   (`/var/lib/cloud-integration` inside, `<runtime>/mounts/erp_configurator_1` on the host); it must not exist yet.
   The call answers counts only. The workers' teams are written directly, not through a team request and its
   approval: made-up data on the test site only, never a way to set up a real team.
5. Run `python3 tools/load_test_field.py --base https://<test site> --keys <runtime>/mounts/erp_configurator_1/p144-load-keys.json`
   from the test server, and at the same time note the server's CPU, memory, web workers and queue length (monitoring
   dashboard). If it says "stopped", nothing was timed: fix the cause (step 3 or 4) and run it again.
6. Close the run: `bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.remove_keys`. It
   takes the load accounts' keys away, disables them, and takes the face part from every stand-in phone (they wipe).
7. Remove the site config key and delete the keys file on the host.

## The morning (up to 200 phones)

`tools/load_test_field.py` above starts at most 60 supervisors at the same moment and times the face sync.
`tools/load_test_morning.py` plays a whole morning of up to 200 phones instead: the start answer with the site list, the
cards, the Inbox, the alerts address, the check-in's step, the own check-in and a team face check with a photo, the site
map and its file, an approval, and quiet reads of the Inbox. Every save goes twice under one request ID.

1. Rehearse on your own computer, without any server: `python3 tools/load_test_morning.py --practise --phones 20
   --ramp 20 --pause 0.5 --quiet 20 --quiet-gap 5`.
2. Steps 1 to 4 above, with `"count": 200`.
3. Ten phones first, then 50, then 200, each with the server's load noted: `python3 tools/load_test_morning.py --base
   <address> --keys <keys file> --phones 10`. The address is a loopback one on the test server (`--site <test site>`
   sends the site's name), or `https://<test site>` with `--i-may-load <test site>`. By the public proxy file the
   gateway takes an API key nowhere (only the app's own `Bearer` sign-in), so the public address is expected to
   be refused at the first call; the loopback address leaves the gateway out of the numbers.
4. After every run that stopped early: the same command with `--clean-up`, then steps 6 and 7 above.

It stops by itself at too many errors or slow answers, refuses other addresses and real accounts, and begins with one
call that only a server with the made-up accounts answers. **What it cannot measure:** the made-up accounts are no key
phone and have no employee record, so the check-in's step, the own check-in and the approval are refused by the rules
(`phone_only`, `no_employee`); the team face check carries the weight of the photo and the face engine, and needs a
made-up face (`--photo`) to reach the comparison. Doubles count as proved only on request IDs that were kept.

## Checks

- Every call kind has errors = 0: any answer other than 200 is an error, except the deliberate refusals of
  `save_capture` (the made-up worker has no registered face and the mark carries no photo or location:
  `face_not_registered`, `mark_by_hand_not_open`, `photo_needed` or `location_needed`, listed in the tool). On the
  first run, confirm in the table which of these codes the server answered; if it is another one, find out why
  before counting the run.
- `face_sync` answers within the time the app waits (its p95 well below the app's timeout).
- After step 7, `test_stand_in_state` on the test site answers `switch: false` and `stand_in_phones: 0`, the keys
  file is gone, and the load accounts are disabled with no API key.

## Record

The private handover of the day: the commit tested, the number of accounts, the table the tool printed, the server's
load at the time, and that steps 6 and 7 were done.

## When it goes wrong

- Errors or slow answers: keep the table, find the slow call in the server's logs, and open a work item before the
  release.
- The stand-in found on anywhere but during a run on the test site, or the drift check reporting it or a stand-in
  phone on production: treat it as an incident. Remove the key at once, run `load_test.remove_keys` on that site
  (it ends every stand-in phone there), tell the owner, and record it.

## Private companion

The test site's address and server paths are in the private operations repository.
