# Fault reports of our PCs (`fault-logs`)

## Purpose

A thin client or Windows client reports by itself when something hangs, crashes or does not start (P198). The ERP checks who sent it, keeps codes,
numbers and cleaned technical lines, and makes one numbered problem of the same fault for the administrators. The rules, the message, the answers and
the setup are in the [guide](../../docs/guides/fault-logs.md). Written with AI assistance (Claude).

## Contents

- `api.report`: the one call, open to PCs without a sign-in; the PC proves itself with its approval's key, or with the ticket of a session it opened.
- `rules.py` and `tech.py`: what a report may hold. No Frappe in either; `tech.py` imports nothing of ours, because the thin client carries the same file.
- `events.json`: the codes. A client's new code goes in here first; until then it is kept as `other`.
- `service.py`: who sent it, the store, the text and weight of the problem, the daily deletion.
- `words.py`: every word on the administrators' screens. Change them there only.
- `doctype/pc_fault_report/`: one report. System Manager reads it; nobody edits or deletes it.
- `../www/pc_faults.py` and `.html`: the page behind "Show log".

## Requirements

`admin-alerts` (the numbered problems), `private-network-devices` (the PCs' keys) and `thinclient-sessions` (the ticket). `host_name` with `https` in the
site configuration, and the proxy's route for the one call.

## Reuse

`tech.py` alone: which sentences of a kernel, a window system and a browser engine may leave a PC. For another client, add its name to `CLIENTS` in `rules.py`, its
proof to `service.sender`, and its words to `words.py`.

## Configuration

| Setting (Phone App Settings) | Default | Range |
|---|---|---|
| `fault_keep_days` | 30 | 7 to 90 |
| `fault_serious_pcs` | 3 | 2 to 50 |
| `fault_serious_times` | 3 | 2 to 50 |

Feature switch `fault_logs` in `cloud_features`, on by default. The deletion runs also while it is off. The limits (`ALLOWED`) and the 400 days a report's
number is kept (`IDS_KEPT`) are fixed in `rules.py`: they are guards, not choices.

## Tests

`python -m unittest tests.test_fault_logs`. Not covered: a real database and two workers at the same moment, the public proxy, and a real PC: check these on
the test site.

## Licenses

- Frappe Framework — MIT — https://github.com/frappe/frappe
