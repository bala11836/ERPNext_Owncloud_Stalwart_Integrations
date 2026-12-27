# SOP: The record of administrators: the notice, the switch, a missing day (P398)

**Status:** draft, applies when released (P398) · **Owner of this SOP:** the owner · **Last reviewed:** 27 December 2026

**Purpose:** the administrators know that their actions are recorded, the owner gets the weekly report, and an alarm is followed up.
**Who:** the owner; the person who runs the server. **When:** once at the start; for each new administrator; at an alarm.
How it works: [the guide](../guides/admin-record.md).

## 1. Before the report is turned on (owner)

1. Have a lawyer confirm the notice below. It is a **proposal**, not legal advice.
2. Give it to every administrator, on paper or by mail, and keep the signed or answered copy with the person's papers.
3. Open `/admin-report`, press "Turn on" and confirm. The first report comes on the next Monday.
4. A new administrator gets the notice **before** they get the role.

> **Notice to administrators (proposal; a lawyer must confirm it)**
>
> You administer our systems. To protect the people whose data they hold, what administrators do is recorded: who, when, from which
> address, which action, and which record or report. What is in a record is not recorded.
>
> The record is kept for one year, also as a copy on a second server. Only the owner reads it. Every Monday the owner sees a summary
> for each administrator, compared with that person's earlier weeks. No program judges you: when something needs an explanation, the
> owner asks you. The owner is told at once when somebody tries to change the record.
>
> You can ask the owner what is recorded about you and have a mistake put right.

## 2. Every Monday (owner)

1. Open the page from the mail. Read "Please ask" first and **ask the person**; there is often a plain reason.
2. Keep the mail: its check numbers prove later that no day was changed.

## 3. "The record of ... is missing", "... was closed more than a day late" (Monday report), "Something administrators did could not be recorded" or "The records about administrators were changed"

1. The owner calls the person who runs the server, not the administrators.
2. That person checks, and writes down with the time:
   - was the ERP or its scheduler off, or its database put back from a backup? Then this is the reason; note it and stop here. After a
     backup was put back, the copy on the second server from before stands in `before-<time>`: keep it;
   - otherwise keep everything as it is: save the database, the registry and the copy on the second server; compare the check
     numbers of the Monday mails with the copy;
   - on the ERP server, `bench execute erpnext_drive_integrations.admin_record.service.read_copy --args '["<file of the copy>"]'`
     shows the lines of the copy.
   - "Something administrators did could not be recorded" means that the database and the sign-in registry both refused a line, for
     example because the disk is full. Put that right first; the mail comes again every ten minutes while it goes on. What was done
     in that time is not in the record: look into the web server's log.
3. The owner decides what follows. Each alarm comes once; the next one is a new event.

## 4. "... tried to change the records"

It was refused and nothing was changed. The owner asks the person. A try during an agreed upgrade has a plain reason: such work is
done on the server, not in the Desk.

## 5. When it goes wrong

- No Monday mail: open `/admin-report`. If the page works, check the owner's mail address; a mail that could not be sent is tried again
  every ten minutes.
- The timer on the second server fails (`ERROR the copy could not be checked`): the token, the mail password or the folder.

**Recorded:** the notices, the alarms and their reasons, in the owner's private records.
