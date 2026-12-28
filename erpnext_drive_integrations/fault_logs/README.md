# Fault reports of our PCs (`fault-logs`)

A thin client or Windows client reports by itself when something hangs, crashes or does not start (P198). The ERP checks who sent it, keeps codes,
numbers and cleaned technical lines, and makes one numbered problem of the same fault for the administrators. The rules, the message, the settings and
the setup are in the [guide](../../docs/guides/fault-logs.md). Written with AI assistance (Claude).

- `api.report`: the one call, open to PCs without a sign-in; the PC proves itself with its approval's key or its session's ticket.
- `rules.py` and `tech.py` need no Frappe. `tech.py` imports nothing of ours: the thin client carries the same file.
- `events.json`: the codes. A client's new code goes in here first; until then it is kept as `other`.
- `words.py`: every word on the administrators' screens. Change them there only.
- PC Fault Report: deleted daily after `fault_keep_days`.

Needs `admin-alerts` (the numbered problems), `private-network-devices` (the PCs' keys) and `thinclient-sessions` (the ticket).

Tests: `python -m unittest tests.test_fault_logs`.
