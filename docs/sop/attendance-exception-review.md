# Review a rejected attendance (attendance exception)

**Status:** draft, applies when built (P156) · **Owner of this SOP:** HR · **Last reviewed:** 1 December 2026

## Purpose

A rejected attendance means something went wrong somewhere: the supervisor marked the wrong person or the wrong
day, the process let it happen (an unclear shift list, a worker on two sites), or something technical failed (a
phone clock, a location, a face check). The project manager only rejects; the system then opens one **attendance
exception** for the entry (owner, 1 December 2026). HR and the admin find the cause and record what was done, so
the same lapse does not repeat. Without this review a rejection only takes a day's pay away and teaches nobody
anything.

The system also opens a **supervisor review** exception when a supervisor marked many workers by hand in a rolling
seven days (at most one per supervisor in seven days). It names the supervisor, the site, the seven days and the
counts, and is reviewed the same way.

## Who

- **HR manager** and **admin** (System Manager): review and close exceptions. These are the default review roles;
  the admin may change them in **Field Attendance Exception Settings** (never the field team's own roles).
- **Project manager:** rejects; does not open, edit or close the exception, and cannot review one they rejected.
  Answers HR's questions about what they saw.
- **Supervisor or engineer** who marked the entry, or the supervisor under review: answers HR's questions;
  cannot review it.
- Nobody reviews an exception about their own attendance.

## When

- As soon as one appears: HR and the admin get a notice in the bell, an item in their Inbox ("Attendance waiting")
  and, for the admin, an alert in the admin alert inbox.
- An exception still open after the days set in **Field Attendance Exception Settings** (3 by default) is reminded
  of, and again every so many days until it is closed.
- Aim to close each exception within that time.

## Steps

1. Open it: Desk, **Field Attendance Exception** (filter by kind, site, cause or state), or the Inbox item, or the
   app.
2. Set **State** to **Under review** when you start (saving a cause or a note does this by itself).
3. For a **rejection**, look at the rejected entry (the link on the exception): the photograph, the place and its
   accuracy, the times, whether it was captured offline, how the worker was chosen (face match, picked, by hand)
   and the face score, the engineer's flag if any, and the project manager's remark if they wrote one (a rejection
   needs no reason). For a **supervisor review**, look at the supervisor's team marks in those seven days: which
   workers were marked by hand, and why (no registered face, a phone problem, a face that does not match).
4. Ask the project manager what they saw, and the person who marked it what happened. Keep it factual.
5. Decide the **Cause**:
   - **Supervisor**: the person who marked it made the mistake (wrong worker, worker not there, wrong shift);
   - **Process**: the way we work allowed it (assignment lists, shift plans, unclear instructions);
   - **Technical**: the phone, the app, the location or the face check failed;
   - **Other**: none of these; say what in the action taken.
6. Write the **Action taken**: what was done so it does not repeat (a talk with the supervisor, training, a change
   to the assignment, a bug report with its number, a phone replaced). At most 2,000 characters.
   - **If the worker did work** (a rejection only): a rejected day is not counted by the system. HR records the
     attendance in HR's own **Attendance** screen (employee, the same date, status, and the reason in its remarks),
     while the exception is still open. Then link it on the exception (**Attendance recorded by HR**) and write
     **Why it was recorded** (at most 500 characters). The system checks that it is the same employee and date and
     not cancelled; it never creates attendance itself.
7. Set **State** to **Closed** and save. Closing needs a cause and the action taken; **a closed exception is final**.

## Checks

- No exception stays open past the reminder without a note in "Action taken" on what is being done.
- The same supervisor, site or cause coming back is raised with the project manager and the admin (look at the
  list grouped by cause and site once a month).
- Nothing in the action taken that belongs in a personnel file only (health, private matters).

## Record

The exception keeps who rejected, when, the remark, the cause, the action taken, who reviewed it and when; every
change is in its version history. The admin alert is resolved and the Inbox items close when it is closed.

## When it goes wrong

- **You rejected or marked the entry yourself, or it is your own attendance:** the system will not let you review
  it; another HR manager or the admin does.
- **The rejection itself was a mistake:** record it (cause "Process" or "Other", and what happened), record the
  day in the Attendance screen and link it as in step 6, before closing the exception.
- **The Attendance screen refuses the day:** the exception is closed, or it is for another employee or date, or you
  rejected or marked it yourself. Another reviewer does it while the exception is open.
- **An exception was closed with the wrong cause:** it cannot be reopened. Write to the admin; they note the
  correction in the private records.
- **Nobody receives the notices:** check **Field Attendance Exception Settings** (the roles) and that at least one
  enabled person holds one of them.

## Private companion

Who holds the review roles on each deployment is in the private operations repository.
