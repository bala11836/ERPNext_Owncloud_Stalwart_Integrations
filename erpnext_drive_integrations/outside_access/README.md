# Reading for people from outside (`outside-access`, P409)

Auditors, accountants and inspectors read chosen records of chosen projects for a time, in a browser. They change nothing, and the access ends by
itself.

## Purpose

What it does and why, every rule, setting and refusal: [the guide](../../docs/guides/outside-access.md). What a person does by hand:
[the procedure](../../docs/sop/outside-access.md). **No word a person would read is agreed yet** (`texts.py`): until then nobody can ask for an access.

## Contents

- `rules.py`: what is open. Kinds, fields and vouchers; whatever is not named is closed.
- `readers.py`: who is an outside reader and until when. The sign-in asks it too.
- `door.py`: what Frappe and `custom_hr/administrators.py` call. It asks `guards.py`; an error there stops only people from outside.
- `guards.py`: the door and what stands behind it, the account; `records.py`: the records. `hooks.py` is loaded always, whatever features are switched off.
- `reading.py`: lists, records, the ledger. `pages.py`: an attachment as pictures.
- `service.py`: asking, approving, ending, the jobs. `api.py`: the calls. `check.py`: for the test site.
- The records `Outside Access` (with `Outside Access Person` and `Outside Access Project`) and `Outside Access Event`.

## Requirements

Frappe and ERPNext on MariaDB; the common sign-in (`portal/sso.py`) and its side of this (`portal/outside_signin.py`); Pillow and pypdfium2, both
pinned for the ERP image already.

## Reuse

A further kind of record: one entry in `TYPES` in `rules.py` with its fields, and a test that a line of another project and a record without one stay
hidden. Never a kind that may hold pay.

## Configuration

Five settings in Phone App Settings, changed by the owner: `outside_days`, `outside_days_most`, `outside_session_hours`, `outside_report_rows`,
`outside_takes_per_day`. Defaults and ranges: the guide.

## Tests

`python -m unittest tests.test_outside_access tests.test_account_names`. The questions to the database run on real tables (SQLite). With `OUTSIDE_APPS`
set to the sources of the installed apps, the checks over every call and every kind of record run over those too.

## Licenses

AGPL-3.0-or-later. pypdfium2 (Apache-2.0 or BSD-3-Clause) with PDFium, and Pillow (MIT-CMU), are used as they are. Written with AI assistance (Claude Code).
