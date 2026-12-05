# Communicating with outsiders through the company bot

**First part built, not deployed** (P178). Owner's decisions of 3 December 2026; built 5 December 2026. Steps marked
"(not built)" describe what is agreed but does not work yet. Workflow, rules and settings:
[the guide](../guides/outside-communication.md).

- **Purpose:** short communication with outsiders is answered by the right department, and the company keeps it.
- **Who:** outside-room members, the front desk, the admin, the operator.
- **When:** every message from or to an outsider; when a room, its members or the bot's secret change.

## Steps for members and the front desk

1. **Members** answer in the outsider's thread in the outside room. Everything typed in a thread there reaches
   the outsider, under the department's name, within about a minute. Discuss internally in the internal room.
2. Write only inside a thread. A message typed in the room outside a thread is not sent to anyone; the bot says
   so in the room.
3. Only text is sent for now. A file, a photo or a voice message is not sent; the bot says so. Send documents by
   mail.
4. Do not use personal numbers, personal accounts or private mail for outside communication. Project staff pass an
   outsider's request to head office and send them the bot link.
5. Do not sign with your name unless the department wants the outsider to see it. The bot adds no name; a name
   typed by hand goes out.
6. Do not type salary, bank or identity details; send the secure link.
7. A mistake cannot be taken back yet: an edit is **not** sent to the outsider (the bot says so), and deleting your
   message in the room does not delete it for the outsider. Send a correction. (Editing and deleting for 15
   minutes: not built.)
8. Send important documents by mail as well.
9. When the bot says "Not delivered on Telegram", the outsider has not received the message: reach them by mail
   or phone from the office. (Mail sent by the ERP by itself: not built.)
10. **Front desk:** the thread's first line says who Telegram says is writing, the verified number, and what
    the ERP knows ("no supplier or customer has this number", "several records have this number", "another
    Telegram account verified this number before"). Check who is writing against the ERP record before
    discussing anything; when in doubt, ask the outsider. Never decide on the name alone. Answer in the front
    desk thread. To pass the person to a department, tell the department in its internal room and ask the admin to
    correct the ERP record (the number on the supplier or customer), so the next message lands there by itself.
    (Moving a thread: not built.)

## Steps for the admin

11. **Rooms:** in the Desk, Outside Chat Room: one row per department that deals with outsiders (the department,
    and the name the outsider sees), and one row marked "Front desk". The chat room appears within the hour. A
    room is never deleted: switch it off.
12. **Members:** Outside Chat Member: the room and the person. Add and remove members only here. A person on a
    project site or team is refused. To take someone off, clear "On the list"; rows are not deleted.
13. **Routing:** Outside Chat Route: which kind of contact (Supplier, Customer) may reach which department. One
    department for a kind: the contact lands there. Several: the contact chooses from a menu of those. None: the
    front desk.
14. **Review the lists monthly** (a reminder is not built): every member still belongs, every room has at least
    two members, the front desk has two or three.
15. **Alerts in the admin inbox** (source `outside-chat`), and what to do:

    | Alert | Do |
    |:--|:--|
    | Someone not on the list in an outside room (critical) | The bot has removed them or refused their message. Find out how they got in (the chat server's admin tools) and what they could read; tell the owner |
    | An outsider's message reached no room (critical) | Open Outside Chat Message, filter "Not delivered"; answer the outsider by mail or phone; check the chat server |
    | There is no front desk room (critical) | Mark one room as the front desk and give it members |
    | A member was taken off a room's list | They left, joined a project or changed department. Add them again only if they should still answer outsiders |
    | Calls to the bot's address with a wrong secret | Tell the operator: the secret may differ between Telegram and the site, or someone is probing |
    | An outsider shared another number | Check identity with the person before anything is changed; see "When it goes wrong" |
    | One sender is writing too fast | Look at the sender in Outside Chat Contact; the limit is a setting |
    | A room address is held by a room the bot did not make | Tell the operator; nothing is posted there |

## Steps for the operator

16. **The bot's token and secret** are kept in the secret store and reach the site through the private site
    config (`cloud_outside_chat`; the names are in the module README). They are never typed into a chat, a
    ticket, a log or the repository. The test site uses its own bot and lists its enrolled test recipients.
17. **Register the address with Telegram** once, and again after the secret changes:
    `bench --site <site> execute erpnext_drive_integrations.outside_chat.service.connect`. It prints `ok` and the
    kinds of update asked for, nothing private.
18. **Changing the secret or the token** (a leak, a leaver with access, yearly): put the new value in the secret
    store, redeploy the site config, run step 17. Calls with the old secret are refused from that moment. Follow
    [secret exposure and rotation](secret-exposure-and-rotation.md) when it was exposed.

## What is recorded, and where

The ERP keeps every message received and sent (Outside Chat Message: direction, department, thread, the employee
who wrote, the time, Telegram's ids; an outsider's edit as a second row), every outsider with their verified
number (Outside Chat Contact), every thread (Outside Chat Thread), and every change of rooms, members, routes and
settings (their versions). Nobody can edit or delete a message. Consents, moves and deletions: not built.

## When it goes wrong

- **Landed in the wrong department:** answer that you will pass it on, tell the right department in its internal
  room, and tell the admin if its content was sensitive. (Moving the thread: not built.)
- **Someone unexpected in an outside room:** tell the admin at once.
- **Telegram or the bot down:** use mail from the ERP; tell the admin.
- **An outsider changes number or account:** the bot does not change the record and does not join histories. The
  admin checks identity (a call to the number on the ERP record) before the ERP record is corrected.
- **The bot does not answer at all:** the operator checks that the feature is on, the secret matches (alert
  "wrong secret"), and that Telegram can reach the address.
