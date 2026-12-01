# Face registration of field workers, face attendance and deleting a face

**Status:** draft, applies when built (P95; the server part is in progress) · **Owner of this SOP:** HR · **Last
reviewed:** 1 December 2026. This version carries the MD's decisions of 30 November and 1 December 2026 for the
native app, with the owner's review of 30 November (#212) and his answers of 1 December (#218 `d57a342`, P155, P156):
the acceptance at registration, every limit an admin setting, the registered face never replaced, project managers
registering no faces, hand marking only after failed face checks, no return for correction, and an exception for
every rejected attendance entry. They replace the earlier text where it differs:
- face attendance is part of the employment contract;
- recognition runs on the phone as well, because most sites have no signal;
- registration only with a connection;
- re-registration and deletion only by the rules below.

## Purpose

Supervisors mark field team attendance by photographing each worker, and the face is recognised. That works only
if each worker was registered correctly: the right person, good photographs, one face per person. Registering the
wrong person makes attendance records wrong and breaks the worker's trust and the law.

## Who

- **Registers a worker's face:** HR, the admin (Field Attendance Manager), or the worker's own **supervisor** or
  **engineer** (the engineer assigned to that supervisor; owner, 27 November 2026). **Project managers do not
  register faces** (the server refuses them) **and get no face part** (the MD and the owner, 1 December 2026). Who
  gets the face part is an admin setting, `face_part_roles`, with this list as its default (P141). The system refuses
  anyone else, and records who registered each worker.
- **Worker:** is told what face attendance is and what is kept, and accepts the agreement themselves, before the face
  is registered.
- **Supervisor:** marks attendance by face, and by hand only after 5 failed face checks in a row (step 8). A worker whose onboarding (face registration) is not finished does not
  start work, so is never marked (the MD, 1 December 2026). A phone that has not synced for the days the admin set
  (default 2 days, from 1 to 3; owner, P155) marks nobody, by face or by hand.
- **Project manager:** approves new registrations, every re-registration and every hand mark, may remove a face,
  and looks at the cases the phone or the server could not confirm (step 8). Registers none.
- **Field attendance phones:** only the people who register faces or take field attendance (supervisors,
  engineers, HR and the admin) get the app's face part (the add-on). It is removed from their phone when they no
  longer need it.
- **Admin:** sets the limits, receives the supervisor alerts with HR and the project manager.
- **HR and the admin:** review every exception (a rejected attendance entry) and close it with the cause, the action
  and the outcome (P156).

## When

- A new field worker joins, or a whole team is registered at once (bulk onboarding).
- A worker's face keeps failing at attendance and re-registration opens (step 9).
- The employment ends, or a wrong face is found (step 10).

## Face attendance is part of the employment contract

Face attendance is part of the worker's employment contract and a precondition of the employment (MD and owner, 30
November 2026). There is no consent to withdraw: withdrawing it means ending the employment. The worker is still told
in full what is kept and why, and accepts the agreement themselves at registration (step 4). The acceptance is
recorded.

## Steps: registering a face

1. Use **one good phone** for registration (a recent model with a good camera, held steady), in even light, with a
   plain background. Not the supervisor's own phone for their own team.
2. **Registration and re-registration need a connection to the server, every time** (MD, 30 November 2026).
   - Most sites have no signal, so plan it: do it at the office, at a site with signal, or with a mobile hotspot.
   - The app checks that the server answers before it starts and again before it sends. Without an answer it
     stops: "Registration needs a connection to the server. Most sites have none: go where there is signal, or use
     a mobile hotspot, then tap Check again."
   - Nothing is registered offline, and nothing is kept on the phone to send later.
   - Attendance itself works offline.
3. **Check the worker's original identity document** against the person and the employee record.
4. **Tell the worker, yourself, in a language they understand:**
   - what face attendance is;
   - what is kept: encrypted face numbers, no photographs. They are kept on the company's server, and, locked, on
     the field attendance phones so that attendance works without signal;
   - why it is kept;
   - that it is part of their employment;
   - that it is deleted when the employment ends.

   Show the agreement text the app gives (in English). If you cannot explain it in their language, do not register
   them: ask HR or someone who speaks it.

   **The worker ticks the acceptance box themselves.** Never tick it for them. The app records the acceptance with the
   agreement's version and the language it was explained in, before any photograph is taken.
5. **Capture the face from every angle the app asks for** (front, left, right, up, down, and the blink). The app
   speaks and shows the guidance in English. Repeat if the app reports that the angles do not look like the same
   person.
6. **One face per person.** If the app says the face is already registered as another employee, stop. Only HR or
   the Field Attendance Manager may go on, and only for a genuine look-alike, such as an identical twin (P125).
   They:
   - see both people in person, or the registered one by a video call HR arranges;
   - check **both** original identity documents (name, date of birth, photograph) against each person and their
     employee records;
   - confirm the two are different people with different documents. If anything does not fit (the same document,
     one person answering for both, an employee nobody has met), they do not override: they tell HR's lead, because
     it may be a ghost worker;
   - enter the reason in the app in their own words (10 to 300 characters). Never write document numbers in the
     reason.

   Anyone else does not retry with other photographs: they send the worker to HR.
7. **Bulk onboarding:** work through the team list one worker at a time. Never register from photographs brought by
   someone else, from a screen, or from a group photo.

## Steps: attendance by face

8. **The supervisor photographs each worker.** The app works offline. It takes several good frames (light, the face
   in the middle, sharp, a live face) and matches on the best of them.
   - **Recognised:** the app shows the worker's name. The supervisor accepts it, and it is recorded.
   - **Not recognised, or the wrong name:** take the photo again with the app's tips (light, face in the middle, cap
     or mask off). Only after **5 failed face checks in a row** on that worker (admin setting; default 5, from 1 to 5)
     may the supervisor pick the worker's name. **A picked name is a hand mark** (owner, P155): it always waits for the
     project manager's approval, the server checks its photo against the worker's registered face again, and it counts
     towards the 3 hand marks a week and the 10 % review below. **The phone first checks the photo against that
     worker's face by itself:**

     | The photo against the picked worker | What happens | To the project manager |
     |:--|:--|:--|
     | Matches (from the match line; owner-only admin setting, default 0.45, the owner's line of 1 December 2026 for phone and server) | Accepted as a hand mark, and counted as a **failed attempt** (step 9) | Yes, for approval (every hand mark) |
     | Resembles them, below the match line (from the floor; owner-only admin setting, default 0.30) | Accepted as a hand mark, and counted as a **failed attempt** (step 9) | Yes, for approval (every hand mark) |
     | Does not resemble them (below the floor) | Not accepted as that worker | **Yes** |
     | The phone recognised **another** registered worker, and the supervisor picked a different name | Not accepted | **Yes, and HR** (possible wrong face or ghost worker) |

   - **Limits on picking by hand:**
     - every picked name counts as a failed attempt, also when the photo matches (MD, 1 December 2026), so 3
       attempts in 7 days (admin settings; defaults 3 and 7 days) open re-registration (step 9), and the worker shows
       "Must re-register" on the supervisor's list;
     - after **5** picks for one worker without re-registration (admin setting; default 5), picking that worker's
       name is blocked, and the worker cannot be marked until registered again;
     - **every hand mark (a picked name) always waits for the project manager's approval**, also at a site that
       approves automatically, and the server compares its photo with the worker's registered face and tells the
       project manager when it is not the same person (owner, P155). Only a registered worker is ever marked by hand;
     - **3 hand marks of one worker in a week** (admin setting; default 3, from 3 to 5) open re-registration;
     - a phone whose date and time are earlier than a recorded pick, hand mark or registration stops picking and
       marking by hand until they are set right, so setting the clock back never undoes these limits (the app's rule, told to the MD on 1 December 2026).
       The server holds the counts as well.
   - **A watch on each supervisor:** when a supervisor's picked names pass **10 %** of their team in a week (admin
     setting; default 10 %), **HR, the project manager and the admin** are alerted. Picking much more often than other
     supervisors may mean misuse. When a supervisor's hand marks pass **10 %** of their marks in a week (admin setting;
     default 10 %, from 5 to 15 %), the supervisor goes on review (owner, P155).
   - **Approval:** the project manager approves or rejects. There is no return for correction, and a rejection needs
     no reason. Every rejected attendance entry opens an exception that HR and the admin review: they record the cause
     (the supervisor, the process or a technical fault), the action and the outcome, so the lapse does not repeat (the
     MD and the owner, 1 December 2026; P155, P156). The exception's alert carries no names. A rejected registration or
     re-registration opens no exception: it goes to HR or the project manager.
   - **Afterwards:** when the phone has signal again, it sends everything, and the server checks every face again.
     An entry where the server and the phone disagree, and every hand mark (all the rows above), go to the project
     manager.
   - **The face keeps itself up to date:** a capture the server confirms as a strong match (high score, live face)
     is added to that worker's face, up to a small limit per worker (admin setting; default 3). A slowly growing beard or hair is
     then followed. A picked name never changes a face. **The faces taken at registration are never replaced**, so the
     face cannot drift towards another person (owner, 30 November 2026).
   - **Limits:** 120 face checks and 120 offline captures an hour per person, 40 registrations an hour (admin
     settings; defaults 120, 120 and 40). At a limit, the app says so and waits; a limit never opens marking by
     hand.

## Steps: re-registration and deleting a face

9. **Re-registration** (MD, 30 November 2026) is possible only when either:
   - the worker's face failed at attendance in **3 attempts within 7 days** (admin settings; defaults 3 and 7 days),
     the last of those attempts **at least 1 hour after the first** (admin setting; default 1 hour), tries within 10
     minutes counting as one attempt (admin setting; default 10 minutes); or
   - the worker was marked by hand **3 times in a week** (admin setting; default 3, from 3 to 5; owner, P155).

   How it works:
   - The app tells the supervisor "try again in about N minutes", and shows a greyed "Re-register" button from the
     first failed attempt.
   - The supervisor or engineer always asks for it by hand, with a reason. The app never sends the request by
     itself.
   - The worker is registered again with a connection (step 2).
   - **The project manager approves** the re-registration, after seeing the worker in person or by a video call
     against their identity document. Until then the old face stays in use.
   - A successful recognition clears the count of failed attempts.
10. **Deleting a face** (HR, the admin, the worker's own supervisor or engineer, or the project manager) is possible only
    for two reasons:
    - **"Employment ended"**;
    - **"Wrong face found"**.

    How it works:
    - Record the reason in the app. HR and the project manager are told.
    - A face found wrong stays blocked under every name.
    - Registering the worker again (a rehire) needs HR's identity check in person and the project manager's approval.
    - A face is never deleted to change it: that is re-registration (step 9).
11. **Leavers:** the face data is deleted when the employee is no longer active ("Employment ended"). Check it in the
    leaver procedure (A14).

## The field attendance phones

- **No rooted, unlocked or custom-system phones.** The server checks each phone's hardware key. A phone that fails
  the check gets no face part.
- **Everything is locked with the phone's fingerprint key:** the face numbers, waiting photos and entries. It is
  wiped:
  - when the person signs out or the key is erased;
  - when the person's sign-in or role is removed, at the next contact with the server;
  - after 7 days without server contact (admin setting; default 7 days).
- **The phone syncs** at the start of the shift, whenever it has signal, and at the end. Deletions and
  re-registrations reach it first. After **2 days** without a sync (admin setting; default 2 days, from 1 to 3;
  owner, P155) the phone marks nobody, by face or by hand, until it syncs again, and the face data on the phone is
  wiped after **7 days** without contact with the server (admin setting; default 7 days).

## Checks

- Every open exception (a rejected attendance entry) is reviewed and closed by HR and the admin with its cause, action
  and outcome.
- Identity document seen in original.
- The worker was told what is kept and why, in a language they understand, and ticked the acceptance box themselves
  (step 4).
- A supervisor or engineer who registered their own team: the project manager looks over the new registrations in
  the next approval round (the record names who registered).
- The app confirmed the registration with the number of angles.
- Re-registrations waiting are cleared by the project manager in each approval round.
- The attendance entries sent to the project manager (step 8) are cleared in each approval round.
- Supervisor alerts (step 8) are looked into by HR and the admin the same week.
- A look-alike override: HR looks over the overrides of the month and confirms each one was checked as in step 6.

## Record

- The system keeps the registration record (the worker's acceptance with the agreement version and language, who registered,
  when, identity checked) and the encrypted face numbers; no photographs and no copy of the identity document. For a re-registration it also keeps
  who asked, the reason, who approved or rejected it, and when. For a deletion it keeps the reason, who and when.
- The app shows the agreement version and text the server gives (site config `custom_hr_face` -> `agreement`). The
  admin updates them there when a new version is approved.

## When it goes wrong

- The phone says it has not synced for too long and marks nobody: go where there is signal, let it sync, and tell the
  project manager.
- Picking a worker's name is blocked: ask for re-registration (step 9) and tell HR.
- The hourly limit is reached: wait; the app says when it can check again.
- The worker does not match their document, or someone else answers for them: stop and tell HR.
- The app keeps refusing the angles: improve the light, remove caps and dark glasses, and try again. If it still
  fails, stop and tell HR: the worker starts work only once registered.
- No connection for a registration: do not try to register offline. Arrange a connection (step 2).
- A phone is lost or stolen: tell HR and the admin at once. The admin removes the person's sign-in and the face part
  from that phone at its next contact, and the phone wipes itself after the days without contact the admin set.

## Private companion

The agreement text, its languages and the company named in it are in the private operations repository (client
identity).
