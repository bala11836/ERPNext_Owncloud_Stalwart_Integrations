# Mailboxes: who may use which, and send as whom

**Status:** in use · **Owner of this SOP:** admin · **Last reviewed:** 27 December 2026 (steps of the HR Head: built, not released)

## Purpose

Being allowed into Mail in the sign-in service does not by itself give anyone a mailbox or the right to send as one.
Both are decided by the HR Head for each person and set by our program. A wrong membership lets someone read or send
mail meant for others, so the steps are written here.

## The kinds of mailbox

- **Shared mailboxes** (owner, 26 November 2026): a mailbox for a role or an office, used by its named members.
  This is the normal case: "mailboxes are shared in the present setup".
- **Personal mailboxes:** the owner decided on 27 November 2026 that three mailboxes moving from the old provider
  move as personal mailboxes (P19, paused until sign-up and enrolment are ready). **Both kinds are kept** (owner,
  1 December 2026, "as recommended"): shared mailboxes stay the normal case, and these personal mailboxes are used by
  their one person. When that person leaves, the personal mailbox is **kept under the mail retention rule, nobody
  signs in to it any more, and only the HR Head decides who may read it** (owner, 27 December 2026; replaces ~~only the
  owner opens it~~, 1 December 2026; `leaver-offboarding.md` step 5). The phone app lists every
  mailbox a person reaches, shared or personal.
- **`noreply`:** the shared sender address of the ERP and the sign-in service; only their two service accounts are
  members ([sender accounts](mail-sender-accounts.md)).

## Who

- **HR Head:** decides who opens each mailbox, on the key phone (owner, 27 December 2026; replaces ~~the owner decides~~). No
  administrator holds this role too.
- **Owner:** decides about an HR Head's own mailbox, also a former one's and a former owner's, and for the only HR Head who should read one.
- **Admin:** makes the mailboxes on the mail server and types each person's own mailbox in the sign-in service. Adds no members.

## When

- A person joins, changes role or leaves ([joiner access](joiner-access.md), [leavers](leaver-offboarding.md)
  step 5).
- Once a quarter: compare each mailbox's members with the people who should be there. **HR Head:** go through the readers without an Active staff record too; link their record, or
  close the mailbox when they no longer need it.

## Steps

1. **Another mailbox than their own:** the HR Head opens it on the key phone: the mailbox, the person, and for somebody's personal mailbox the
   reason. It opens beside the person's own mailbox within about a minute. A member of a shared mailbox may also send as it.
   - Somebody's personal mailbox: only after the staff record says Left and the person's account is switched off, or as an emergency for 24 hours. Read only.
     What the reader copies meanwhile stays with them.
   - **One person follows another:** open the leaver's mailbox for the successor and say that they take over. It stands beside their own as "Priya (left)" for 90 days. A week before the
     end you are reminded: extend it with a reason, or let it close. Forward or copy nothing.
   - A new shared mailbox: the HR Head first puts it on the list of shared mailboxes. The archive and the accounts of programs never open.
   - **The person reads your reason:** at once, when an emergency opens (or when it is over, as the administrator has set it), they get a message with who, from when to when, and
     why. For an investigation ask the owner to hold it back, in the same step as you open the mailbox: a minute later they may know. Only the owner can.
   - Nobody for themselves. An emergency that is over is asked for again, with a new reason.
2. **Closing it:** the HR Head closes it on the key phone. The administrator adds nobody by hand on the mail server: it stands in the owner's
   report on Monday, and with the protection on it is taken away again. **Until the phone app has the screen** nothing changes: members are set by
   hand on the mail server, on the HR Head's word.
3. **Give the person the mailbox in the sign-in service** (one list, owner, 18 December 2026): in its admin screens,
   Directory, Users, the person, edit, Attributes, add the line `office_mailbox: <their mail login>` (the mail
   server account they sign in as, **their own mailbox, never a shared one or somebody else's**) and save. That one field lets them into
   webmail (the `office_mail` scope mapping reads it), and the HR Head is told within five minutes (with the release of
   [content privacy](../guides/content-privacy.md); with the owner's setting `mailbox_approval` at `on`, webmail refuses the person until the HR Head's yes), and tells the ERP they have a mailbox: the Desk's Mail opens
   webmail and the phone app offers Mail, within five minutes. **Taking a mailbox away** is removing that line. A
   person without it is refused at webmail and sees "You don't have a mailbox yet. Ask your administrator." in the
   Desk's Mail. Only on a site whose ERP has no sign-in service account (`cloud_signup_authentik`) does the ERP fall
   back to `cloud_mail_logins` and the mail server's list; keep that the same there.
4. **Never give a person a password, an app password or an API key on a mailbox**: people sign in only through the
   sign-in service, in our own clients (owner, 29 November 2026, P18).
5. Check: the person sees the mailbox in the webmail, and the phone app lists every mailbox they reach.

## Checks

- Each mailbox has the members the HR Head named, and no one else.
- No person holds a password, app password or API key on the mail server.

## Record

The mailbox, its members and send-as rights, who asked and when: in the private companion.

## When it goes wrong

- **Someone reads a mailbox they should not:** the HR Head closes it at once and tells the owner; the archive reader's log and
  the mail server's sign-in log show what was opened.
- **The HR Head does not know the mailbox they are told about:** refuse it. The business system puts the old value back; ask who typed it.
- **The owner gets a message about who may open mail and files** (guide [content privacy](../guides/content-privacy.md), section 8):
  - It asks "Did you know about this?" or "Do you agree?": look in the list in the phone app, ask the person it names, then answer there. Nobody knows of it: treat it as an incident
    and pause that administrator.
  - It says "Have it switched off": see [admin impersonation](admin-impersonation.md).
  - It says "Call the person who runs the server": do that the same day; they look in the error log ("Content guard: ...") and tell the owner what it was.
  - It says that somebody is HR Head and administrator: take one of the two roles away.
  - On the first day after an update or after set-up there is one message, then one a day, until what was there before is told.
- **A person asks for a mail app on another device:** refused; only our webmail and our phone app can sign in.
- **A person with a mailbox sees "You don't have a mailbox yet. Ask your administrator." in the Desk's Mail:** their
  `office_mailbox` is missing or empty on their person in the sign-in service (step 3), or they are a different
  person there (another account with the same address). Set it, then wait up to five minutes (the ERP keeps the
  answer that long).
- **A person without a mailbox reaches the sign-in service's error page from Mail:** the ERP could not ask the sign-in
  service (it was away, or the ERP's account there is missing: the ERP's error log says "The sign-in service did not
  say whether this person has a mailbox"), and then fell back to the mail server's list. The refusal itself is right.

## Decisions behind this SOP

- 26 November 2026 (owner): mailboxes are shared; nothing is redirected for a leaver.
- 27 November 2026 (owner, P19): three existing mailboxes move as personal mailboxes; mail only, contacts and
  calendars stay out of scope.
- 29 November 2026 (owner, P18): mail only in our own clients.
- 1 December 2026 (P141, P149): the phone app lists every mailbox a person reaches, and a new-mail alert, without
  content, goes to everyone who reaches that mailbox.
- 18 December 2026 (owner, P294, option B): one list of who has which mailbox, the person's `office_mailbox` in the
  sign-in service, read by both the webmail sign-in and the ERP. Replaces the hand-written table in the scope mapping
  and, where the ERP can ask the sign-in service, `cloud_mail_logins`.

- 27 December 2026 (owner, "build"): after somebody left, their mailbox opens for the successor for 90 days and may be extended; the address takes no mail and sends none.
- 27 December 2026 (owner): the HR Head decides about shared mailboxes, and about somebody's personal one after they left or in an
  emergency; the owner about an HR Head's own. A second mailbox opens beside the own one. Replaces the owner's word of 26 November and 1 December.

## Private companion

The mailboxes, their members and the sign-in mapping are in the private operations repository.
