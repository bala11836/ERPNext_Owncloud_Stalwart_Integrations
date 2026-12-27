# The record of what administrators do, and the owner's weekly report

Built for P398; nothing released yet. By hand: [the SOP](../sop/admin-record.md). Who the owner is:
[the owner and the administrators](owner-and-administrators.md).

## Workflow

1. **From the first start** each act of an administrator that matters becomes one line. Nobody switches this on or off.
2. **The administrators are told in writing** that their actions are recorded (the draft notice is in the SOP). Then the owner
   opens `/admin-report` and turns the report on.
3. **Every Monday** the owner gets a mail without any name or detail. The page has one part for each administrator: "Please ask",
   "Unusual", "Normal", "Refused", and "During the migration" for work inside a window the owner opened.
4. **At once** the owner is told when somebody tries to change the records, when a day is missing and when the records do not fit
   together: by mail to the owner's own address and in the Desk.
5. **Every hour** another server fetches a copy, compares it and tells the owner by itself, also when the ERP is silent.

## What a line holds

Who, when (UTC), the network address, the call, the kind and name of the record or report, the answer's code, the number of
rows. **Never what was in the record.** Written down are:

- every refusal; changes, deletions, approvals, settings, passes; exported reports; private files; the console;
- opening or listing personal records and logs. Opening an Employee is daily work and is not a line; a refusal there is;
- jobs an administrator started, and what is done in a session opened as somebody else.

Not written: ordinary reading, and requests of people who are not administrators. The same refused try or the same record opened
again within a minute is one line. A call nobody has classified counts as a change, so nothing new is missed.

## Logic

| Rule | Why | Decided |
|:--|:--|:--|
| Facts only, compared with the same person's earlier weeks. No verdict on a person. | the owner judges, not a program | owner, 27 December 2026 |
| "Unusual": 5 reports, 10 deletions, 10 settings or 50 files at least, **and** more than three times this person's highest week of the last eight; night work on 2 days at least and more than in any of them | a few more than usual is no news | default of the build |
| Under four whole weeks of records nothing is called unusual; the page says so | no comparison is possible | default of the build |
| Three refused tries of one kind in a week move from "Refused" to "Please ask" | once is a mistake | default of the build |
| Work inside a migration window stands apart and is never unusual; refusals inside it are shown as always | the owner opened the window | owner, 27 December 2026 |
| Mail once a week, with a check number for each day; no daily mail. A missing day is told at once | fewer mails | owner, 27 December 2026 |
| One year; never under 180 days | the time the law asks for logs | owner, 27 December 2026 |
| The report starts only when the owner turns it on, after the notice | people must know first | owner, 27 December 2026 |

## How it is protected

- Each line is encrypted and carries a keyed mark over the line before it. A line changed, removed or put in breaks the chain.
- The last number and mark stand in the database and in the sign-in registry outside it. Lines cut off at the end, or a database
  put back to an earlier day, show too.
- Every day gets a closing line, also when nothing happened. The daily check reads the whole chain and looks for each day.
- What the database cannot take (maintenance) waits in the registry and is written later.
- No role may read the two records; the console, Insights and query reports refuse them.
- **The logs of the ERP** (Version, Activity Log, Permission Log, Access Log, Deleted Document, Console Log, API Request Log, Route
  History, View Log, Thin Client Web Log, and these two) are not changed, renamed, deleted or shared, and no right or field on them
  changes. Log Settings keeps each for 180 days at least; Frappe's own 90 days are lifted. Switching the history of changes off for
  any kind of record is refused. Only the server itself (install, migrate, bench) can do these. Code: `server_only`.
- Frappe's Error Log is left alone: it holds faults of programs and can hold personal data, so it stays short.

**What stays open.** Who has root on the server and its key can write a fitting chain. They cannot change the copy on the other
server, and that comparison shows it. Whoever has root on both is not stopped by any of this. When a record is deleted, its earlier
history goes with it; the deletion is a line here and the last version stays in Deleted Document.

## Code

| Part | What |
|:--|:--|
| `erpnext_drive_integrations/admin_record/` | the module; settings in its README |
| `admin_record.api.report`, `switch` | the owner only; refusal `owner_only`. A try to use the switch is told at once |
| `admin_record.api.copy` | sealed lines for a server with the token (`X-Admin-Record-Token`), 600 calls an hour |
| `www/admin_report.html` | the page |
| `tools/admin_record_copy.py`, `deployment/admin-record-copy.*.example` | the copy outside |
| `deployment/config/proxy/cloud-alert-report.yaml` | the private route of the copy |

## Set-up

1. Release the ERP and migrate. The record starts with the first act.
2. On the second server: put `tools/admin_record_copy.py` and `tools/host_check.py` in `/opt/cloud-alerts`, make a random token
   in `/etc/admin-record/token` (root only), the config from the example with **the owner's own address**, and the timer.
3. In the ERP's site config: `admin_record_copy` with the SHA-256 of the token. Install the private route.
4. Run the service once: it prints `ok`. Include `/var/lib/admin-record` in that server's backup.
5. Send the notice; then the owner turns the report on.

The nightly backup of the ERP holds the lines too, sealed.

## Later: Drive, mail and chat

Their own programs are not in this record yet. What each would need: **Drive**, its audit service switched on and its lines sent to
the log store; **sign-in**, its events (kept a year) fetched once a day; **chat** and **mail**, the lines of their administrator
calls from the proxy, because no audit log was found in them. All would come in as lines here with `service.note`.
