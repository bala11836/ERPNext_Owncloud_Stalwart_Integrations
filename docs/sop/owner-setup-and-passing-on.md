# Setting up the owner, passing ownership on, adding and removing administrators

**Status:** draft, applies when built (P398: the server's part is built; the phone app's screens are not) · **Owner of this SOP:** owner ·
**Last reviewed:** 27 December 2026

The rules are in the guide [the owner and the administrators](../guides/owner-and-administrators.md).

## Purpose

The system lets only the owner decide who runs it. It cannot see whether the right person was named, whether the master password was written
down, or whether somebody holds the administrator role who should not.

## Who

The first administrator (the person who sets the system up), the owner, and later each new administrator. Meet in person for A and B.

## When

A: once per system. B: when ownership changes hands. C: when an administrator joins or leaves. D: when the owner's phone, mail or password changes.

## Steps

### A. The first owner

1. **The first administrator lists who holds System Manager,** service accounts too, and takes the role from everyone who should not have it.
   Do this before the release that brings these rules: afterwards only the owner can.
2. Check that the owner has an account, a key phone ([founding phone keys](first-admin-phone-key.md)) and a registered face.
3. The administrator names the owner on the phone. Read the name aloud together before the fingerprint. It is asked for once and ends by
   itself after 7 days.
4. The owner, on their own phone: confirms with the fingerprint and makes the master password. **The owner writes it on paper alone** and keeps it
   in a safe place, not with the phone. Nobody else sees it, the administrator neither.
5. The owner adds a recovery email **outside the company's own mail** and enters the code sent there. It must be a mailbox only the owner opens.
6. The owner accepts their registered face.
7. **The owner goes through the list of installed people** (name, role, by whom, when), alone, not over the shoulder of the first administrator. Whoever they do not know or
   want is taken off. Then they confirm. Until then the list comes back and stands in the weekly report; nobody's work waits for it.
   **Heads who are administrators** have ended with the handover, unless the owner had chosen them; the list names them. For each, the owner chooses somebody else, or the same person again, the same day: without a head nobody lets people into that department.
8. **If the list says that there is no HR Head,** the owner installs one the same day (section E): one person who set everything up loses that role at the handover, and what needs an HR Head waits until then. The administrators and the owner also get a message at once.
9. The owner names the HR Head's account in Phone App Settings ("Accounts whose link of an Employee record
   to a user counts") and links the HR Head's own employee record ([how](hr-requests-for-someone.md)). Only now do the people of the company come in ([personal data](personal-data.md)).
10. If the owner will also do administration, they add themselves as an administrator. An owner who is the HR Head takes that role off first and chooses somebody else: nobody holds both.

**Before step 3 the first administrator installs** the heads of the departments, the HR Head and any further administrator (section E). After step 4 they can install nobody.

**A system that already names its owner on the server** starts at step 4 after the update. If several people are named there, the operator leaves
one first.

### B. Passing ownership on

1. The owner and the next owner meet. The next owner has an account, a key phone and a registered face.
2. The owner passes it on, on their own phone. The next owner does A4 to A6.
3. Until the next owner has confirmed, the present one stays the owner and can take it back. What an owner chose stays; any other head who is an administrator ends then, and stands on the new owner's list.
4. Go through the phones that approve updates together ([SOP](update-approval-phones.md)): add the new owner's, remove the old one's.
5. The new owner links the employee records again that the former owner linked: the HR Head's and the administrators'
   ([how](hr-requests-for-someone.md)). Until then those people are refused on their own requests.

### C. Administrators

1. **Adding:** the owner, on the phone, after the person has a key phone. Speak to them first.
2. **Removing:** the owner, on the phone.
3. **Stepping down:** the administrator, on the phone. The last one can leave only when the owner's phone is set up; the owner is then the
   administrator, and no longer the HR Head if they were: they choose a new one the same day.
4. **After every removal or stepping down,** the same day: take the person's phone off the phones that approve updates
   ([SOP](update-approval-phones.md)), take them off "Who may view screens for support", and out of the sign-in service's and the control
   server's administrators. The system does none of these by itself.

### D. Changes of the owner's own

A new master password or recovery email: the owner, on their own phone, at any time. Destroy the old paper.

### E. Heads of departments and the HR Head

1. **Who:** the owner; before the handover the first administrator. On the phone; until the app has its screen nobody can (the server's calls exist).
2. The person needs an account and an active employee record. For the HR Head choose somebody who is no administrator; a second account of an administrator is refused as well. The one exception: the first administrator, who sets everything up, may choose themselves until the handover.
3. Speak to the person first. Install them, for a head with the department. One person may head several departments.
4. When the person leaves or changes work: choose the next one, then take them off, the same day. From the day after the leaving date in the staff record they no longer count, also while the account is still on. An HR Head first of all: with none left everybody responsible gets a message, and approvals wait.
5. A designation or a row in Team Task Scope no longer makes a head (until 27 December 2026 it did).

### F. The owner's own staff record says that they have left

A state "Left" or a leaving date entered by mistake. It is from before this release, or was entered before there was an owner, by the owner, or on the server: nobody else can change these two in the owner's record. The owner stays the owner: no staff
record changes that, and nobody has to be named or confirmed again. But chat rooms, tasks and mailboxes follow the staff record.

1. **The owner corrects it on a computer,** if they are an administrator or the HR Head: open their own Employee record, empty the leaving date ("Relieving Date"), set the state back to Active, save. The HR Head cannot do it for them (`owner_only`).
   **Otherwise the operator does it on the server,** after speaking to the owner, and writes down who asked and why.
2. The owner looks whether their chat rooms and tasks are there again, within the hour at the latest.
3. Look in the record's history who entered it and ask them. If nobody can explain it, treat it as an attempt to shut the owner out: look through the administrators and HR people together.

## Checks

- The list of administrators, HR Head and heads holds exactly the people expected, and one HR Head.
- The owner's page shows that a master password, a recovery email and an accepted face are there.
- Once a year the owner looks whether the paper is still where it should be and the recovery mailbox still opens.

## Record

Date, who named whom, who confirmed, in the private records. **Never** the master password, the code or the recovery address.

## When it goes wrong

- **The wrong person was named:** the administrator takes the naming back before it is confirmed. After that only the new owner can pass it on.
- **"The owner's phone is not set up yet. Set it up first, then you can leave.":** do that first.
- **The server says that the record cannot be read** (`owner_record_unreadable`): [the last resort on the server](ownership-last-resort-on-the-server.md).
- **Somebody on the list is marked as unknown:** their role was written into the database, not given on the phone. Ask the person who runs the server. Take them off, or choose them if it was right.
- **"One person cannot be administrator and HR Head. Choose another person." (`two_roles`):** the person is an administrator already, or the HR Head, perhaps with another account. If two people really share a mobile number, correct their records first.
- **`role_profile`:** the person has the administrator role through a role profile. Take the profile from them first.

## Private companion

Who the owner and the administrators are; the date of the last yearly check.
