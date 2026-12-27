# Record of what administrators do (`admin-record`, P398)

Every act of an administrator that matters is one sealed line, chained to the line before. Every Monday the owner has one page for
each administrator. The logs of the ERP cannot be deleted, shared or shortened. Recording and guards are always on; the weekly
report is off until the owner turns it on.

## Purpose

An administrator runs the system and could also change its logs. This record is one they cannot read or change unseen, and only
the owner reads the report. How it works and why: [the guide](../../docs/guides/admin-record.md). What people do by hand:
[the SOP](../../docs/sop/admin-record.md).

## Contents

- `rules.py`: what is written down, the week's comparison, the agreed texts. No Frappe.
- `quiet_calls.txt`: the calls that only read, by their exact names. Every other call of an administrator is written as a change, by GET too.
- `service.py`: the lines, the chain, the days, the check, the report; `refused` and `note` for other modules.
- `guards.py`, `hooks.py`: the logs stay as they are. The app's root `hooks.py` loads them always.
- `api.py`: `report` and `switch` (owner only), `copy` (a server with the token).
- The records `Admin Record Line` and `Admin Record State`: no role has a right on them.
- Outside this folder: the page `/admin-report` (`www/admin_report.*`) and `tools/admin_record_copy.py`, the copy on another server.

## Requirements

Frappe on MariaDB with its scheduler, and `custom-hr`: who the owner is, the sealing key, the direct mail.

## Reuse

- A guard that says no calls `admin_record.service.refused(what, doctype, name, code)` just before it refuses. `what` is
  `salary`, `bank`, `id_paper`, `personnel`, `report`, `owner`, `records` or `other`; `None` finds it from the kind of record. It is written
  although the request is undone. It writes nothing for people who are not administrators.
- A new call that only reads: add its full name to `quiet_calls.txt` (a test finds our own GET calls that are missing). One that hands out a file: `rules.FILES`.
  One that runs a function its caller names: `rules.INNER`.
- `personal_window.py` writes each step of a question about one record as the kind `case` (`code`: asked, refused, opened, ended; `by`, `reason`), under the
  administrator it is about. The weekly report has no sentence for it.
- Something the HR Head or the owner approved for one record: `service.note('open', what, call, doctype, name, case=<id>, whose=<name>, by=<name>)`: whose record, and who approved.
- What somebody else than an administrator decided and the owner reads on Monday: name a function in the hook `admin_record_told`. It
  gets two moments and answers `[seconds, code, values]`, or with a fourth part that tells the event from others when `values` can change; it raises when it cannot
  read them, or adds `[seconds, 'line_broken', {}]` when its own record is broken. An event must be there within a day of its time. In `values`: `by` (the name) and `role`
  (`hr_head`, `owner`, `administrator` or `server`: as what they decided). The sentence of each code is in `rules.SAID`, and only there.
  `sources.py` does this for browser passes and installed people.
- A migration window: name a function in the hook `admin_record_window`; it gets the user and answers the window's id or `None`.

## Configuration

| Where | Name | Default | Range | Who |
|:--|:--|:--|:--|:--|
| `/admin-report` | the weekly report | off | on, off | the owner |
| site config | `admin_record_keep_days` | 365 | 180 to 3650; outside it the nearest | the person who runs the server |
| site config | `admin_record_many_lines` | 2000 acts of one person in a day are always told to the owner | 200 to 10000; outside it the nearest | the person who runs the server |
| site config | `admin_record_many_new` | 500 acts in a day, for a person with no usual day yet | 200 to 2000; outside it the nearest | the person who runs the server |
| site config | `admin_record_many_times` | 5 times the person's usual day calls for a look | 2 to 20; outside it the nearest | the person who runs the server |
| site config | `admin_record_many_least` | 200 acts: fewer in a day are never "far more than usual" | 50 to 2000; outside it the nearest | the person who runs the server |
| site config | `admin_record_rows_lines` | 5000 records opened, exported or deleted by one person in a day are always told to the owner | 1000 to 20000; outside it the nearest | the person who runs the server |
| site config | `admin_record_rows_new` | 2000 records in a day, for a person with no usual day yet | 500 to 5000; outside it the nearest | the person who runs the server |
| site config | `admin_record_rows_least` | 1000 records: fewer in a day are never "far more than usual" | 200 to 5000; outside it the nearest | the person who runs the server |
| site config | `admin_record_copy` | none: no copy is given | `{"token_sha256": "<64 hex digits>"}` | the person who runs the server |

## Tests

`tests/test_admin_record.py`, on a stand-in of Frappe with the two tables in SQLite. Not run on a real site yet.

## Licenses

AGPL-3.0-or-later. No code of others. Written with AI assistance (Claude Code).
