# The launch load test on the test site

**Status:** draft, applies when built (P144; on #218's line, not yet on main) · **Owner of this SOP:** operator ·
**Last reviewed:** 1 December 2026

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
2. Make sure the made-up QA accounts and site exist (the private seed tool).
3. Switch the stand-in on in the test site's config: `custom_hr_face_test_stand_in: true`. It has no effect unless the
   site is a marked test copy (tier `test`, `cloud_test_copy`).
4. Make the load accounts and their keys, as root, into a new file:
   `bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.make_accounts --kwargs
   '{"count": 40, "keys_path": "/root/p144-load-keys.json"}'`. It answers counts only.
5. Run `python3 tools/load_test_field.py --base https://<test site> --keys /root/p144-load-keys.json` from the test
   server, and at the same time note the server's CPU, memory, web workers and queue length (monitoring dashboard).
6. Take the keys away again: `bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.remove_keys`.
7. Switch the stand-in off (remove the key from the site config) and delete the keys file.

## Checks

- Every call kind has errors = 0 (no 5xx, no timeouts). Refusals with a code (for example `mark_by_hand_not_open`
  on the deliberately refused `save_capture`) are expected and are not errors.
- `face_sync` answers within the time the app waits (its p95 well below the app's timeout).
- After step 7, `test_stand_in_state` on the test site answers `switch: false`, the keys file is gone, and the load
  accounts have no API key.

## Record

The private handover of the day: the commit tested, the number of accounts, the table the tool printed, the server's
load at the time, and that steps 6 and 7 were done.

## When it goes wrong

- Errors or slow answers: keep the table, find the slow call in the server's logs, and open a work item before the
  release.
- The stand-in found on anywhere but during a run on the test site, or the drift check reporting it on production:
  treat it as an incident. Switch it off at once, revoke every phone registered with `test_stand_in` on that site
  (`face_phone_revoke`), tell the owner, and record it.

## Private companion

The test site's address and server paths are in the private operations repository.
