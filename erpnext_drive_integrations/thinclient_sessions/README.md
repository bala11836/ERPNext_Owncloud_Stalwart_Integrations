# Thin clients: Work and Personal, and the session log (P236)

## Purpose

A thin client offers two profiles at its start screen: **Work** (the Desk, as always) and **Personal**, a separate
browser for the person's own use that reaches only the internet and is wiped at sign-out, at idle and at restart.
Either way the person signs in with their company account first, only so the company knows who used its connection
and when. This module is the server's side: who may open Personal, where and when (the admin's settings), and one
session log for both profiles, with a page for the admin. The thin client's side (the start screen, the Personal
browser, its firewall and wipe, the events it sends) is in `integrations/thinclient/`. Development is assisted by AI
agents (Claude Code).

**What is recorded:** who, which thin client, which site, which profile, the start, the end, the duration and how it
ended. **Never** the sites visited, page titles or anything typed (owner, 13 December 2026).

## Contents

- `rules.py`: the settings with their defaults and ranges, the checks of a save, who may open Personal where and when
  (`offer`, `decide`, `policy`), the ticket, and the session log's arithmetic (events, stale sessions, totals,
  retention). No Frappe; unit-tested.
- `api.py`: the calls (below) and the two jobs.
- `desk.py`: the Desk menu entry "Thin client sessions", only for the log's readers.
- `hooks.py`: the daily retention job and the hourly job for sessions no longer heard from.
- Doctypes (in `cloud_integrations/doctype/`): **Thin Client Profile Settings** (single, System Manager; Frappe's
  version history records who changed what and when), its tables **Thin Client Personal Rule** and **Thin Client
  Device**, and **Thin Client Session** (read only; written by the calls).
- `../www/thin-client-sessions.html`, `../www/thin_client_sessions.py`, `../public/thin_client_sessions/sessions.js`: the
  admin page `/thin-client-sessions`.
- `../www/place_holder.html` (block "P236") and `place_holder.py`: the Desk page's half on a thin client.

## Requirements

- Thin clients with the P236 image (`integrations/thinclient/`: `thinclient-profile-ctl` and the helper's `/session/*`
  calls); an older image never asks for a ticket, and its sessions are not logged.
- The Desk page on thin clients (`?thinclient=1`, P219).
- The ERP reachable from the thin clients at the Desk's own address (the `offer` and `event` calls carry no sign-in).

## Configuration

Everything is in the admin screen below; there are no site_config keys. The feature can be switched off with
`cloud_features.thinclient_sessions: false`.

## Settings (Thin Client Profile Settings; System Manager)

| Setting | Default | Allowed | What it does |
|:--|:--|:--|:--|
| `personal_enabled` | off | on or off | The company switch: Personal is offered on thin clients. A Company or Site rule wins over it. |
| `personal_days`, `personal_from`, `personal_to` | no restriction | days: empty or a comma list of Mon..Sun; from and to both empty or both times, not equal; to before from runs overnight | When Personal is open, everywhere (a more specific rule's window wins). The thin client's own local time. |
| `idle_minutes` | 10 | 2 to 60 | No key or mouse input in Personal for this long ends it and wipes it. |
| `personal_rules` (table) | none | Applies to Company, Site, Role or Person; a value; Personal empty, Allowed or Not allowed; a window as above; one rule per level and value | See "Who, where, when". |
| `devices` (table) | none | a thin client's name (`thinclient-…`, as the Devices page shows it), a site of 1 to 80 characters, a company (optional); each thin client once | Which site and company each thin client is at. |
| `extensions_allowed` | empty (every extension) | at most 200 extension IDs (32 letters a to p) | Only these extensions in Personal. |
| `extensions_blocked` | empty | at most 200 extension IDs; none also in the allowed list | Never these extensions in Personal. |
| `retention_days` | 90 | 30 to 365 | Session rows that started earlier are deleted every day. |
| `log_reader_roles` | empty | existing role names, one per line | Who may read the session log, besides System Manager. |

A stored value out of range falls back to its default; a rule or thin-client row that does not pass the checks is left
out. Refusals when saving: `tc_setting_out_of_range`, `tc_setting_not_a_number`, `tc_bad_time`, `tc_bad_days`,
`tc_bad_extension_id`, `tc_bad_role`, `tc_bad_user`, `tc_bad_device`, `tc_duplicate_rule`.

## Who, where, when

- **Offered at a thin client** (its start screen, before anyone signs in): the Site rule's Personal if set, else the
  Company rule's, else `personal_enabled`; and the window of the Site rule if it has one, else the Company rule's, else
  the general one. A thin client not in `devices` has no site or company.
- **For a person** (after the company sign-in): the switch above must be on (`tc_personal_off`). A Person rule's
  Personal wins; without one, any of the person's roles with "Not allowed" refuses (`tc_personal_not_for_you`);
  otherwise allowed (the default). The window: the Person rule's, else those of the person's roles (open when any is
  open; it ends at the latest end), else the site's, the company's, the general one (`tc_personal_outside_hours`).
- **A running Personal session** learns at its start and at every beat (5 minutes) its idle time, when its window
  closes (`ends_at`), the extension lists and whether the person may still use it (`allowed`). The thin client warns
  five minutes before `ends_at` and then wipes the session ("time-window"); `allowed: false` ends it at once.

## Calls (`erpnext_drive_integrations.thinclient_sessions.api`)

| Call | Who | Answer |
|:--|:--|:--|
| `offer` GET `device`, `tz` | anyone (the thin client, before sign-in) | `{personal, until}` and nothing else |
| `ticket` POST `profile` (`work`, `personal`), `session_id` (32 hex), `device`, `tz` | the person signed in (the Desk page on a thin client) | `{ok, ticket, user, full_name, profile}`; the session's row is written now; any other open session on that thin client is closed as `unknown` |
| `event` POST `ticket`, `kind` (`start`, `beat`, `end`), `at` (unix seconds), `reason` (for `end`: `sign-out`, `idle`, `restart`, `time-window`, `unknown`) | the thin client, with the ticket | `{ok, policy}`: `{}` for Work; for Personal `{allowed, idle_minutes, ends_at, extensions_allowed, extensions_blocked}` |
| `live` GET | readers | open Personal sessions heard from in the last 15 minutes |
| `totals` GET `period` (`day`, `week`) | readers | seconds per person, Work and Personal, today or this week (Monday first, the site's time zone) |
| `sessions` GET `limit` (1 to 500), `offset`, `user` | readers | the latest sessions |

Refusals: `tc_not_signed_in` (403), `tc_bad_request` (400), `tc_session_taken` (409, the session id is another
person's), `tc_personal_off`, `tc_personal_not_for_you`, `tc_personal_outside_hours` (403), `tc_bad_ticket` (403, not
signed by this site, or not for this session), `tc_not_allowed` (the reads, for anyone but System Manager and the
roles named).

**The ticket** is `v1.<contents>.<signature>`: the session id, the person, the profile, the thin client, its time zone
and when it was issued, signed (HMAC-SHA256) with a key derived from the site's own encryption key, used for nothing
else. Only this server can make or check one; the thin client keeps it for the session's events.

**Every event may come more than once** (the thin client keeps it until it gets an answer, also across a lost network
and a restart): a start keeps the earliest time, a beat the latest, an end only the first; a session the server closed
as `unknown` gets the thin client's own end when it arrives. A time more than two minutes ahead of the server's clock is
held back. A row missing (deleted) is written again from the ticket.

## Jobs

- **Hourly** `close_stale`: an open session not heard from for 30 minutes is closed as `unknown` at its last beat
  (a power cut, a lost network).
- **Daily** `purge`: sessions that started more than `retention_days` ago are deleted.

## Tests

`tests/test_thinclient_sessions.py`: the settings, their defaults, every refusal code; who, where and when (the default
allows, a blocked person, the person over the role, the site over the company over the general switch, windows,
overnight windows, the thin client's time zone); the ticket (a changed or foreign one refused); Work and Personal
sessions logged, every end reason, resends without duplicates, a cut connection, the stale and retention jobs, the live
view, totals per day and week, readers only; the Desk page's calls in order (run with node).

## Reuse

Independent of the rest of the add-on apart from the Desk menu entry and the Desk page's block. `rules.py` can be used
by another Frappe app as it is.

## Licenses

Our own code, under the repository's licence (AGPL-3.0-or-later). The thin client's block list and its sources' licences
are in `integrations/thinclient/blocklist-lock.json`.
