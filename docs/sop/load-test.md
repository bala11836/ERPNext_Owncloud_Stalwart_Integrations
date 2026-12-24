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

On a day the owner names, when nobody else uses the test ERP. Before the first production release of the phone app (P144), and again after a change to the face sync or the
server's size.

## Steps

1. Check that nobody else is using the test ERP (the shared test site; ask the other sessions first).
2. Make sure the made-up QA accounts and site exist (the private seed tool). Their addresses end in
   `@attendance-qa.example.net` (P220); the stand-in ignores every other account, and `make_accounts` makes
   `fake-load-supervisorNN@attendance-qa.example.net`. Accounts left at the old `attendance-qa.example.invalid` domain: `remove_keys`
   closes the load accounts among them (test copy only); remove the seed's old accounts by hand, if any.
   The site's mail must be muted (`mute_emails` in its config, the default of a test copy), and only made-up people may
   be at the seed's QA site: `make_accounts` refuses otherwise.
3. Switch the stand-in on until a time at most 8 hours ahead, in the test site's config:
   `custom_hr_face_test_stand_in_until: "<date> <time>"` (the site's local time). A later time does nothing; the
   stand-in also ends at the next deploy. It has no effect unless the site is a marked test copy (tier `test`,
   `cloud_test_copy`).
4. Make the load accounts, a made-up worker in each one's team, their sites and their keys:
   `bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.make_accounts --kwargs
   '{"count": 40}'`. The accounts are spread evenly over ten made-up sites ("Mobile Attendance QA load 01" to "10";
   `"sites"` from 1 to 20). The keys file is written in the folder the ERP containers share with the host
   (`/var/lib/cloud-integration` inside, `<runtime>/mounts/erp_configurator_1` on the host); it must not exist yet.
   The call answers counts only. The workers, their teams and the sites are written directly, not through a team
   request, its approval and the notices to HR: made-up data on the test site only, never a way to set up a real team
   or site.
5. Run `python3 tools/load_test_field.py --base https://<test site> --keys <runtime>/mounts/erp_configurator_1/p144-load-keys.json`
   from the test server, and at the same time note the server's CPU, memory, web workers and queue length (monitoring
   dashboard). If it says "stopped", nothing was timed: fix the cause (step 3 or 4) and run it again.
6. Close the run: `bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.remove_keys`. It
   takes the load accounts' keys away, disables them, sets their workers to Left, ends the teams, switches the made-up
   sites off (no members, no map), deletes the accounts' alerts addresses and notices, and takes the face part from
   every stand-in phone (they wipe). It must answer `still_open: 0` and `real_people_told: 0`. The disabled accounts,
   the workers, the switched-off sites and the request and face-check records stay in the test database as records; a
   later run uses the same ones again.
7. Remove the site config key and delete the keys file on the host.

## The morning (up to 200 phones)

`tools/load_test_field.py` above starts at most 60 supervisors at the same moment and times the face sync.
`tools/load_test_morning.py` plays a whole morning of up to 200 phones instead: the start answer with the site list, the
cards, the Inbox, the alerts address, the check-in's step, the own check-in and a team face check with a photo, the site
map and its file, an approval, and quiet reads of the Inbox. Every save goes twice under one request ID.

**Where it runs.** The script takes processor time itself, so on the test server it changes what it measures.

- **First choice: another computer on the private network.** It needs Python 3.9 or later, the one file
  `tools/load_test_morning.py`, the keys file, and an operator who may already sign in to the test server with SSH. The
  operator opens a port forward there: `ssh -N -L 127.0.0.1:8080:127.0.0.1:<the test ERP's web port> <the test server>`
  (the ERP publishes that port on the test server's own loopback address only; its number is in the private
  configuration). The script then uses `--base http://127.0.0.1:8080`. Nothing is opened or changed on the server, the
  line is encrypted, and neither gateway is in the way. The forward itself costs the test server a little processor
  time (its SSH service), much less than the script. If the server's SSH refuses port forwards, that is left as it is
  and the second choice is taken.
- **Never through the public address.** It reaches the test server through production's gateway, so production would
  carry the load, and that gateway takes no API key. The script therefore accepts this computer's loopback address only.
- **Second choice: on the test server itself**, with `--base http://127.0.0.1:<the web port> --on-the-server`: the
  script puts itself last in the queue for the processor (`nice` 10) and stays on one processor.

In both cases it prints the processor time it used itself and its share of one processor.

**The runs.**

1. Rehearse on your own computer, without any server: `python3 tools/load_test_morning.py --practise --phones 20
   --ramp 20 --pause 0.5 --quiet 20 --quiet-gap 5`.
2. **The first real run is a small one, 10 accounts:** steps 1 to 4 above with `"count": 10`, then `python3
   tools/load_test_morning.py --base http://127.0.0.1:<port> --i-may-load <test site> --keys <keys file> --phones 10
   --ramp 60`, then steps 6 and 7. Look at the table, at the refusals it lists, and at the answer of `remove_keys`.
   The larger runs wait until this one has been looked at.
3. On the owner's day: the same with `"count": 200`; first `--phones 50`, then `--phones 200` with the default ramp of
   15 minutes, each with the server's load noted.
4. After a run that stopped early: the same command with `--clean-up`, then steps 6 and 7.

**It stops by itself** when, of the last 50 answers, more than 5 percent are errors (`--stop-errors`) or 5 percent took
longer than 10 seconds (`--stop-slow`). Nothing new is sent then; the calls on their way end, and the table is still
printed. Ctrl+C does the same. It never has more than 20 calls open at once (`--parallel`).

**Nobody real is reached.** Checked twice, by the server and by the script:

- `make_accounts` refuses while mail is not muted, while a person outside the made-up domain is at the QA site the
  made-up sites are copied from, and when a made-up account or worker has a phone number or another address. It counts
  the notices, alerts and mails for anyone outside that domain before and after its own work, and takes everything back
  if there is one more. The keys file carries the result.
- The script starts only with that result in the keys file and with accounts of the made-up domain. It first asks one
  account of each site for its start answer, one after the other: it must be that account, without a mailbox, a chat
  name, an employee record or an office role, at a site led by made-up people only. Every phone checks its own start
  answer the same way before it saves anything, and one wrong answer stops the whole run.
- The alerts address each phone registers is made up; Google knows no such phone. `remove_keys` counts the notices the
  accounts' own calls made for real people (`real_people_told`).

**The made-up files.** Nobody has to supply one; both are made by the tools and show no person and no place.

| File | What the server takes | What is used, and how to make one |
|:--|:--|:--|
| Face picture | JPEG, PNG or WebP; at most 4,000,000 characters as base64 (about 3 MB); at least 100 pixels on the shorter side, at most 20 megapixels; exactly one clear face, its box at least 80 pixels | A drawn grey face of nobody, PNG, 540 x 720, about 0.4 MB, made at the start. To look at it: `python3 tools/load_test_morning.py --write-face face.png`. Another made-up one: `--photo <file>`, never a real person's |
| Site map | PMTiles version 3, JPEG tiles, details plain or gzip with the text "Contains modified Copernicus Sentinel data", covering the site's point, at most `max_mb` (25 by default) | 5 MB of random bytes with a valid header, open sea at latitude 0, longitude 0; made by `make_accounts` (`"map_mb": 5`), one for all made-up sites. To look at it: `python3 erpnext_drive_integrations/custom_hr/load_test_map.py out.pmtiles 5` |

**What the report says it did not measure**, every time: the gateway, its encryption, the sign-in service and the phone
network; production (the numbers are the test server's); the own check-in's comparison with the person's own face and its
saving, a key phone's step and a decided approval (the accounts are no key phones and have no employee record, so the
rules refuse them: `phone_only`, `no_employee`); alerts arriving, mail, chat, calls, the office pages and weak signal.
Doubles count as proved only on request IDs the server kept.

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
