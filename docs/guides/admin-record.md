# The record of what administrators do, and the owner's weekly report

Built for P398; nothing released yet. By hand: [the SOP](../sop/admin-record.md). Who the owner is:
[the owner and the administrators](owner-and-administrators.md).

## Workflow

1. **From the first start** each act of an administrator that matters becomes one line. Nobody switches this on or off.
2. **The administrators are told in writing** that their actions are recorded (the draft notice is in the SOP). Then the owner
   opens `/admin-report` and turns the report on.
3. **Every Monday** the owner gets a mail without any name or detail. The page has one part for each administrator: "Please ask",
   "Unusual", "Normal" and "Refused". Work inside a window the owner opened is one line under "Normal".
   One more page, "Who was let in", says what others decided that the owner is not told at once: who opened which second mailbox, by
   whose decision, why and until when, what was changed in the sign-in service, each 24-hour browser pass, who became or is no longer
   administrator, HR Head or head of a department, and a list of these people the owner has not confirmed. Each line begins with whose act
   it was: "(HR Head)", "(owner)", "(administrator)", "(on the server)", or only the name. A page
   that fails takes no other away. A day that was closed more than a day late is a line there too.
   Its sentences were agreed by the owner on 27 December 2026.
4. **At once** the owner is told when somebody tries to change the records, when a day is missing, when the records do not
   fit together, when one person did far more in a day than usual, and when an act could be recorded nowhere: by mail to the owner's own address and in the Desk.
5. **Every hour** another server fetches a copy, compares it and tells the owner by itself, also when the ERP is silent.

## What a line holds

Who, when (UTC), the network address, the call, the kind and name of the record or report, the answer's code, the number of
rows. **Never what was in the record.** Written down are:

- every refusal; changes, deletions, approvals, settings, passes, accounts and rights; exported reports; private files; the console;
- opening or listing personal records, reports about them, and logs. Which kinds are personal is the one list of
  `custom_hr/personal_rules.py`. Opening an Employee is daily work and is not a line; a refusal there is;
- jobs an administrator started, also one that then runs as `Administrator`, and what is done in a session opened as somebody
  else: it stands on the page of the person who did it;
- a request that ended with an error, with its code: something may have been done before the error.

Not written: ordinary reading, and requests of people who are not administrators. The same refused try or the same record opened
again within a minute is one line; a list with more rows than before is a line again.

**What counts as reading.** Pages and records asked for by GET, and the calls whose exact names stand in `admin_record/quiet_calls.txt`.
Every other call is a change, by GET too: a function can save what a GET wrote. So a new or renamed call shows up as a change until
somebody has read it; it is not lost, but it may be counted under the wrong word. Some calls that look like reading may write
(the details of an item can save its price) and are counted as changes.

**A call that runs another one.** Some calls run the function their caller names (`rules.INNER`: opening a document made from another
one, trees, link fields, uploads). The line says what that function is, and `through` which call ran it.

A method of a document is that of the document Frappe takes (`dt`, else `docs`; `document` in its second interface), whatever else is sent.

**A quiet call that names a personal kind of record** (its fields fetched for a link, its counts, its comments, its print) opened one.
Only calls that show no more than its fields, rights or a link's title do not count (`rules.NAMES_ONLY`). The calls of one screen
within a minute opened the record once.

**The door for AI tools** (`/api/v2/mcp` of Frappe) is open by Frappe's own default. Every migrate shuts it, and only the server opens it.
If it is open, the line says what the tool did, to which record, and `through` the door.

**The quiet list** (about 1200 names) is made in three steps, and again at every upgrade of an app:
1. a program reads the source of the versions in `deployment/upstream-lock.json` and follows each call: a name stays out when it is not
   there, or when something it reaches saves, deletes, commits, queues, mails or runs a name, a template or a condition of the caller;
2. what the program cannot decide is read by hand; most names were not read by a person;
3. a test says when one of our own GET calls is missing.

A program cannot follow every call, for example one whose target is chosen while it runs. So a hidden write could remain in the list.

**Not seen:** reading through a quiet call that does not name the kind of record (the rule on personal data refuses that separately),
and work done on the server itself with bench or in the database.

**Written twice.** A deletion, a change of rights and an export get a line before they start and one after. If the request is killed in
between, the first line stays and counts as done. The page and the check numbers count the two as one.

**A flood.** Above 600 lines of one person in ten minutes, repeats of the same call are counted: the 1st, 2nd, 4th, 8th ... is a line
that says for how many it stands, and the rest follows when the ten minutes are over. Deletions, rights, exports, files, approvals, settings,
passes, the console, opened personal records and tries to change the records always get their own line with the name. The numbers
stand in the sign-in registry, so a cleared cache loses none. Names
the server does not know are counted together, so nobody fills the registry with made-up ones. The page shows the flood.

**Far more than usual.** The owner is told: "MD did 2,140 things on Thursday, far more than usual. Please ask why.", and again on the
same day each time the number has doubled. It takes `admin_record_many_times` (5) times the person's usual day, and at least
`admin_record_many_least` (200) acts; from `admin_record_many_lines` (2000) on it is always told. The same is asked of the
records opened, exported or deleted, with limits of their own (`admin_record_rows_least` 1000, `admin_record_rows_new` 2000,
`admin_record_rows_lines` 5000): one export of 9,000 rows is one act and 9,000 records, and the message says 9,000. When both are high, one
message comes, with the higher number. A day is a calendar day or any 24 hours; those over midnight
are said as "on Wednesday and Thursday", in one message. The usual day is the middle one of the days with any act in the 28 days up to
the last one, the busiest fifth left out. It needs 5 such days; after a pause the last usual day that was known counts. For somebody who never had one, `admin_record_many_new` (500) counts instead. The usual day at most doubles in 28 days,
also from the start, so five wild days do not make the next one usual. Data moving in a window the owner opened counts neither way;
refused tries, rights, approvals, passes and the console count there too.

**Several accounts of one person.** Each account is judged alone. Accounts that surely belong to one person are also added up, against the
lowest usual day of those that did a quarter or more of it (one act of a seldom used account alarms nobody), and the message names them all, the one that did the most first. Sure is: the same staff record (linked to it, or
the only one on which HR wrote the sign-in name as a mail address), or the same identity at the sign-in service. A shared phone number, name or
address is not: the owner would hear the wrong name. **Two accounts with nothing of this in common cannot be known as one person: somebody
who has two such accounts can split the work between them, and each counts only for itself.** Each day's
closing line keeps the numbers of each account and its usual day, sealed like the rest: one line is read to judge, and 28 to close a day; its day is the day in UTC.
**Limit:** somebody who does more
every week can double the usual day every 28 days, up to the upper limit. Lists of records that are neither
personal nor records of what people did are not written down, so reading them is not counted; exporting or deleting them is.

**What others decided.** The HR Head is no administrator, so this record does not watch them. The module that carries the decision out
keeps it, and every ten minutes the job takes what is new by the hook `admin_record_told` and writes it as sealed lines of this record:
in the chain of marks, in the copy on the other server and kept as long. An event is taken when it is ten minutes old, so until then only
the module has it. Each run asks again for the day before, so an event stored late, or while the clock was wrong, is taken too; none is
written twice. One stored more than a day late is missed. A module that cannot be read, or says that its own record is broken, is asked
again from the same moment; until it is whole, and when an event is damaged or has no sentence, the page says that it is not complete.

**Limit: browser passes.** Their list is a plain table in the sign-in registry. No screen reaches it, but somebody with access to the server
can change it in the 10 to 20 minutes before a pass is taken; afterwards the sealed line stands. When an administrator gives a pass in the
Desk, that act is a sealed line of its own at once, without the reason; a pass made on the server has only the table.

**One personal record that was approved** for an administrator is a line on that administrator's page, one for each case: "Ravi read Meena's
salary slip on Tuesday at 11:05. Priya approved it." (owner, 27 December 2026). Whose record it is and who approved it come with the line
(`whose` and `by`, two names); what was in the record never does.

## Logic

| Rule | Why | Decided |
|:--|:--|:--|
| Facts only, compared with the same person's earlier weeks. No verdict on a person. | the owner judges, not a program | owner, 27 December 2026 |
| "Unusual": 5 reports, 10 deletions, 10 settings or 50 files at least, **and** more than three times this person's highest week of the last eight, the busiest one left out; night work on 2 days at least and more than in any of them, the busiest one left out | a few more than usual is no news, and one busy week does not hide the eight after it | default of the build |
| Under four whole weeks of records nothing is called unusual; the page says so | no comparison is possible | default of the build |
| Three refused tries of one kind in a week move from "Refused" to "Please ask" | once is a mistake | default of the build |
| Work inside a set-up or migration window stands apart and is never unusual (night work, many files, many changes); refusals inside it are shown as always. It is one line for each window with its days in that week and the number of actions, each record of a list and each row of an exported file counted (an export made in the background counts as one, and above the flood limit the number is near, not exact); changes of rights, approvals, passes and the console are still counted as always. Every line stays in the sealed record | the owner opened the window, and nobody should get too many messages | owner, 27 December 2026 |
| Mail once a week, with a check number for each day; no daily mail. A missing day is told at once | fewer mails | owner, 27 December 2026 |
| One year; never under 180 days | the time the law asks for logs | owner, 27 December 2026 |
| The report starts only when the owner turns it on, after the notice | people must know first | owner, 27 December 2026 |

## How it is protected

- Each line is encrypted and carries a keyed mark over the line before it. A line changed, removed or put in breaks the chain.
- The last number and mark stand in the database and in the sign-in registry outside it. Lines cut off at the end, or a database
  put back to an earlier day, show too.
- Every day gets a closing line, also when nothing happened. The daily check reads the whole chain and looks for each day. Lines
  broken one after the other are one break and are told once.
- The job that does this cannot be stopped, put off, renamed or deleted, and the scheduler not switched off, except on the server.
- All lines stand in one row's order, so a writer waits for the one before. The row is locked only while a line is written: four short
  statements and the commit, never during the person's own request. The nightly count reads the day before it takes the lock, and old
  lines are deleted after it. Sealing takes about 0.04 ms a line on a laptop; the time on the real database is not measured.
- The record never stops the work: if it cannot be written, the request goes on and the line waits.
- What the database cannot take (maintenance) waits in the registry and is written later.
- If the registry fails too, that act is lost: the owner gets a mail at once, one in ten minutes, and the server's log says it. If the
  mail cannot go out either, the next job that can sends it.
- No role may read the two records; the console, Insights and query reports refuse them.
- **The logs of the ERP** (Version, Activity Log, Permission Log, Access Log, Deleted Document, Console Log, API Request Log, Route
  History, View Log, Thin Client Web Log, and these two) are not changed, renamed, deleted or shared, and no right or field on them
  changes. Log Settings keeps each for 180 days at least; Frappe's own 90 days are lifted. Switching the history of changes off for
  any kind of record is refused. Only the server itself (install, migrate, bench) can do these. Code: `server_only`.
- Frappe's Error Log is left alone: it holds faults of programs and can hold personal data, so it stays short.

**What stays open.** Who has root on the server and its key can write a fitting chain. They cannot change the copy on the other
server, and that comparison shows it. Whoever has root on both is not stopped by any of this.
When the ERP is put back to an earlier day, the owner is told, and the other server starts a new copy beside the old one
(`before-<time>`), which it keeps as long as any other. When a record is deleted, its earlier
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

A refreshed **test** site starts its record again by itself (`tools/restore_test_data.py` calls `service.start_again`, which refuses
unless the server is the test tier (`CLOUD_DEPLOYMENT_TIER=test`) and the site is a test copy (`cloud_test_copy`)).

## Later: Drive, mail and chat

Their own programs are not in this record yet. What each would need: **Drive**, its audit service switched on and its lines sent to
the log store; **sign-in**, its events (kept a year) fetched once a day; **chat** and **mail**, the lines of their administrator
calls from the proxy, because no audit log was found in them. All would come in as lines here with `service.note`.
