# Approving a website

**Status:** draft, applies when built (P374, P397): built 26 December 2026, not yet on the test site · **Owner of this SOP:** admin ·
**Last reviewed:** 26 December 2026

## Purpose

People reach only the websites on our list, on the thin client and on the Windows client. The list keeps our files in our hands: a site where somebody
can sign in with a personal account and send files out is a way out for them. The system asks the questions and refuses private mail, file transfer,
personal storage and social media by itself. Whether a site is really for our work, and whether the answers are true, only a person can judge.

## Who

- **Anybody at the Desk** asks for a site and writes why, best from the page that says it is not on the list: the full address comes with it.
- **An administrator** (System Manager) decides on the page **Websites**.
- It is done on the page only, without the phone (owner, 27 December 2026; an exception to the rule for approvals). So never leave the page open on a
  computer you walk away from.
- **The other administrators** read each approval that breaks a guideline.

## When

- A line "... asks for ..." in the alert inbox: the same working day.
- An administrator needs a site for others: they add it on the page, with the same questions.
- Every three months: go through the whole list.

## Steps

1. Open **Websites**. Read who asks, for which address, from which page and why. The full address tells you what they wanted there; it may hold private things, so
   do not copy it into a mail or a chat. It is deleted by itself after the answer. If the reason does not say what the work is, ask the person first.
2. Read the address letter by letter. Approve the exact site (`shop.example.com`), not a host where anybody can have a site beneath it (`amazonaws.com`); the page refuses the known ones (`co.in`, `github.io`). One that starts with `xn--` stands for letters that can look like ours: refuse it unless you know the site.
3. Open the site on your own computer, **not** from a link in a mail: type its host. The full address may carry somebody's own sign-in. Is it the organisation it says it is?
4. Answer the three questions from what you see:
   - **Is it for our work?** Yes only when a task of ours needs it.
   - **Can people sign in with a personal account?** Yes when anybody can make an account or sign in with a private mail address.
   - **Can files be sent out through it?** Yes when it has an upload, an attachment, a chat or a form that takes files. Not sure: Yes.
5. Set the ticks. **Upload files** only when the work is to hand files in there (a tax return, a tender). **Download files** when people need papers from
   it. **Camera and microphone** only for calls.
6. Give it a name people know, and press **Approve**, or **Refuse** with a reason the person can use ("Use Drive to share this").
7. The page warns that it does not follow the guidelines: go back, unless there is no other way to do the work. Then write which work, for whom and until
   when.
8. **Addresses it needs** (marked "blocked" beneath a site): add one only when the site does not work without it and you know whose it is. This asks no
   questions, so take the same care: everything the site may do, that address may do too.

**Another administrator approved against a guideline:** read the reason in the alert inbox. If you do not agree, talk to them the same day; if you still do not
agree, the owner decides.

**Every three months:** remove sites nobody needs; take away "Upload files" where it is not used; look again at every site from before 26 December 2026,
which kept both file ticks without the questions.

## Checks

- The person can open the site, and sees nothing they should not.
- Files go up and come down only where the tick is on.

## Record

Nothing to write by hand. **Thin Client Web Request** keeps who asked and what was decided; **Thin Client Web Log** keeps every decision, tick and
file. Both can only be read, and are kept `log_days` (365) days.

## When it goes wrong

- **"This site cannot be approved. It is for private mail, file sharing or social media."**: it is on the never list. Offer Drive, our mail or Chat. If work truly
  needs the site, bring it to the owner; the list changes only with a release.
- **"People will be able to upload files to ... too."**: the site has "Upload files", and so will this address. **Add** only when you know whose it is and the work needs it.
  When you tick "Upload files" later, it is asked for each address beneath the site. After one **Cancel** the tick stays
  off: remove that address first if the site needs the tick.
- **An alert "The list of websites has an error: ..."**: tell the operator; it is put right in the settings profile, not on the page.
- **An alert "co.in is on the list of websites. ..."**: add the exact sites people need, then remove that entry.
- **"This is our own site. It does not need to be on this list."**: Drive, the ERP and our other sites open in the Desk. Remove it from the page.
- **"co.in is not one website. ..."**: enter the full address of the one site.
- **An alert "The list of websites has an entry that is not allowed: ..."**: until it is removed, no change of the list reaches the clients. Open the list, **Remove**
  the entry and **Save**.
- **"Not saved. Nothing was changed. Try again."**: somebody else changed the list meanwhile (the page shows it anew), the list is full, or the settings server
  did not answer. After the second time, tell the operator.
- **A site was approved by mistake:** press **Remove** and **Save** at once; the thin clients follow within a minute. Then look in the log which files went up.

## Private companion

None: the list itself is in the ERP.
