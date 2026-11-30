# Face registration of field workers, face attendance and deleting a face

**Status:** draft, applies when built (P95; the server part is in progress) · **Owner of this SOP:** HR · **Last
reviewed:** 30 November 2026. This version carries the MD's decisions of 30 November 2026 for the native app. They
were discussed with the owner and replace the earlier text where it differs:
- face attendance is part of the employment contract;
- recognition runs on the phone as well, because most sites have no signal;
- registration only with a connection;
- re-registration and deletion only by the rules below.

## Purpose

Supervisors mark field team attendance by photographing each worker, and the face is recognised. That works only
if each worker was registered correctly: the right person, good photographs, one face per person. Registering the
wrong person makes attendance records wrong and breaks the worker's trust and the law.

## Who

- **Registers a worker's face:** HR, the **project manager** of the worker's site, or the worker's own
  **supervisor** or **engineer** (the engineer assigned to that supervisor; owner, 27 November 2026). The system
  refuses another team's supervisor or engineer, and records who registered each worker.
- **Worker:** is told what face attendance is and what is kept, before the face is registered.
- **Supervisor:** marks attendance by face, and by hand for a worker who has no face registered yet.
- **Project manager:** approves every re-registration, and looks only at the cases the phone or the server could
  not confirm (step 8).
- **Field attendance phones:** only the people who register faces or take field attendance get the app's face
  part (the add-on). It is removed from their phone when they no longer need it.
- **Admin:** sets the limits, receives the supervisor alerts with HR and the project manager.

## When

- A new field worker joins, or a whole team is registered at once (bulk onboarding).
- A worker's face keeps failing at attendance and re-registration opens (step 9).
- The employment ends, or a wrong face is found (step 10).

## Face attendance is part of the employment contract

Face attendance is part of the worker's employment contract (MD, 30 November 2026). There is no separate consent
to give or to withdraw. Withdrawing it means ending the employment. The worker is still told in full what is kept
and why (step 4), and the record of that is kept.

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
     or mask off). If it still fails, the supervisor picks the worker's name. **The phone then checks the photo
     against that worker's face by itself:**

     | The photo against the picked worker | What happens | To the project manager |
     |:--|:--|:--|
     | Matches (above the match line) | Accepted | No |
     | Resembles them, below the match line (from 0.30) | Accepted, and counted as a **failed attempt** (step 9) | No |
     | Does not resemble them (below 0.30) | Not accepted as that worker | **Yes** |
     | The phone recognised **another** registered worker, and the supervisor picked a different name | Not accepted | **Yes, and HR** (possible wrong face or ghost worker) |

   - **Limits on picking by hand** (admin settings):
     - every picked name counts as a failed attempt, so 3 attempts in 7 days open re-registration (step 9), and the
       worker shows "Must re-register" on the supervisor's list;
     - after **5** picks for one worker without re-registration, picking that worker's name is blocked. The worker
       can then only be marked by hand with a photo, which goes to the project manager, until re-registered;
     - after **5 failed checks on one worker within 10 minutes**, the worker is marked by hand with a photo; the
       project manager sees it.
   - **A watch on each supervisor:** when a supervisor's picked names pass **10 %** of their team in a week (an admin
     setting), **HR, the project manager and the admin** are alerted. Picking much more often than other supervisors
     may mean misuse.
   - **Afterwards:** when the phone has signal again, it sends everything, and the server checks every face again.
     Only an entry where the server and the phone disagree, and the two "Yes" rows above, go to the project manager.
   - **The face keeps itself up to date:** a capture the server confirms as a strong match (high score, live face)
     is added to that worker's face, up to a small limit per worker. A slowly growing beard or hair is then followed.
     A picked name never changes a face.
   - **Limits:** 120 face checks and 120 offline captures an hour per person, 40 registrations an hour. At a limit,
     the app says so and offers marking by hand.

## Steps: re-registration and deleting a face

9. **Re-registration** (MD, 30 November 2026) is possible only when:
   - the worker's face failed at attendance in **3 attempts within 7 days**;
   - the last of those attempts was **at least 1 hour after the first**;
   - tries within 10 minutes count as one attempt.

   How it works:
   - The app tells the supervisor "try again in about N minutes", and shows a greyed "Re-register" button from the
     first failed attempt.
   - The supervisor or engineer always asks for it by hand, with a reason. The app never sends the request by
     itself.
   - The worker is registered again with a connection (step 2).
   - **The project manager approves** the re-registration, after seeing the worker in person or by a video call
     against their identity document. Until then the old face stays in use.
   - A successful recognition clears the count of failed attempts.
10. **Deleting a face** is possible only for two reasons:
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
  - after 7 days without server contact (an admin setting).
- **The phone syncs** at the start of the shift, whenever it has signal, and at the end. Deletions and
  re-registrations reach it first. Face marking stops after **3 days** without a sync, until it syncs again, and the
  face data on the phone is wiped after **7 days** without contact with the server (both admin settings).

## Checks

- Identity document seen in original.
- The worker was told what is kept and why, in a language they understand (step 4).
- A supervisor or engineer who registered their own team: the project manager looks over the new registrations in
  the next approval round (the record names who registered).
- The app confirmed the registration with the number of angles.
- Re-registrations waiting are cleared by the project manager in each approval round.
- The attendance entries sent to the project manager (step 8) are cleared in each approval round.
- Supervisor alerts (step 8) are looked into by HR and the admin the same week.
- A look-alike override: HR looks over the overrides of the month and confirms each one was checked as in step 6.

## Record

- The system keeps the registration record (agreement version, who registered, when, identity checked) and the
  encrypted face numbers; no photographs and no copy of the identity document. For a re-registration it also keeps
  who asked, the reason, who approved or rejected it, and when. For a deletion it keeps the reason, who and when.
- The app shows the agreement version and text the server gives (site config `custom_hr_face` -> `agreement`). The
  admin updates them there when a new version is approved.

## When it goes wrong

- The worker does not match their document, or someone else answers for them: stop and tell HR.
- The app keeps refusing the angles: improve the light, remove caps and dark glasses, and try again. If it still
  fails, mark the worker by hand and tell HR.
- No connection for a registration: do not try to register offline. Arrange a connection (step 2).
- A phone is lost or stolen: tell HR and the admin at once. The admin removes the person's sign-in and the face part
  from that phone at its next contact, and the phone wipes itself after the days without contact the admin set.

## Private companion

The agreement text, its languages and the company named in it are in the private operations repository (client
identity).
