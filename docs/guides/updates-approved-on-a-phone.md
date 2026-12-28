# Updates approved on a phone (P198)

**State:** built on the server and in the updater (25 December 2026), not released. The administrators' page is `/admin-updates`
(26 December 2026), and every step of an administrator is on it. The Windows client's updates use it; the thin client's part is there but switched
off. Tried with made-up keys and the same example files on both sides; not with a real phone (section 7). Development is assisted by AI agents.

## 1. What it is for, and who uses it

Every PC runs what an update gives it, so somebody must say yes to each update. That is an administrator, on their own phone, with the fingerprint,
once for all PCs. No signing key of ours lies on a server, on GitHub or on a computer.

| Role | Does |
|:--|:--|
| Operator | builds a version; puts package and list on the update server |
| Administrator, one | compares the code and approves on the phone, alone |
| Owner | approves updates too, and **only the owner changes the list of phones** |
| Second administrator | signs no update; helps the administrator to put in the owner's new phone when the old one is lost |

## 2. Setting it up from scratch

1. **Which phones** (owner, 27 December 2026): a test site's list holds only the owner's phone. Production has the owner's and one administrator's; **either one approves an update alone.** A second
   administrator should stand beside them for the day the owner's phone is lost. The server asks for no approval in production before the administrator is on the list (`admin_needed`).
   ~~1 to 20 phones, nothing enforced~~ (replaced 27 December 2026).
2. The owner, on their own signed-in computer, opens `/admin-updates` and chooses "Use my phone". **Today only an owner who is an administrator too can do
   this** (section 6). Its `product` is the operator's `desktop_updates_product` (section 5); without it, the shown name without spaces.
3. **Production: first do step 4,** at least the administrator; the page offers "Download" only then. "Download" gives `trusted_phones.json`. The operator puts what is in it into `config.json` in the private deployment profile as `trusted_phones`; `product` there **must be the same word**
   as `product` in the file. It reaches the PCs with the setup file. The button stays until a build that knows these phones was added.
4. **Production only:** the owner adds the administrator's phone on `/admin-updates` and approves that on their own, then the second administrator's ([SOP](../sop/update-approval-phones.md)). On a test site
   leave this out (`test_site`); when that one phone is lost, every test PC needs a visit. A site is a test site when its site config says `cloud_test_copy` or `onboarding_test_copy`, or its
   server says `CLOUD_DEPLOYMENT_TIER=test`.
5. The update server has a name of its own on the ordinary internet ([release SOP](../sop/windows-client-release.md)). The operator names the
   folder `desktop_updates_folder` in the site config, serves it there (or a copy of it), and starts `write_published` every 5 minutes by the server's timer (section 5). Try it once: it answers
   `nothing approved`.
6. The first version is built, approved and published by the same SOP.

Check at the end: `overview` shows the phones of step 1 and the version that is out; a test PC installs it, and its `update-status.json` says `"reason": "ok"`.

## 3. The workflow

1. A build on GitHub makes the package, the setup file and `release-<version>.json`, and prints a **code** like `7F3K-92QM-4T6P-XW2H`.
2. An administrator opens that build **on GitHub itself**, not through the business system, and notes the version and the code.
3. On their own signed-in computer they open `/admin-updates`, add `release-<version>.json` with "Choose file" and start the approval with a reason.
4. Their phone shows what will be signed. They compare version, code and pause with the note, then give the fingerprint.
5. The server checks the approval as a PC would and the list is out. The server's timer writes it into the update server's folder. **So the package must lie
   there before the approval.** No call gives the list to a guest.
6. Every PC checks everything again by itself before it installs.
7. **Before 60 days are over** the version that is out is approved again. The code stays the same.

**On the computer, `/admin-updates`** (texts: owner, 26 and 27 December 2026; versions, codes, names and dates are examples; the name is the setting `windows_client_name`):

| Situation | Text | Buttons |
|:--|:--|:--|
| The owner, first day | "Use your phone to approve updates? It will be the first one that counts." | Use my phone, Cancel |
| Set up (the owner) | "Your phone can approve updates now. Give this file to the person who builds the setup file." | Download |
| No version yet | "No version has been approved yet." | Choose file |
| Add a build | "Add the release file of a finished build." | Choose file |
| Wrong file | "This is not a release file of ERP Desktop. Nothing was changed." | Choose file |
| Nothing new | "All approved. Version 1.4 is out." | Pause |
| A new version; or the one that is out needs a phone again, because its phone was removed or its days are over | "Version 1.5 is ready. Code: 7F3K-92QM-4T6P-XW2H. Compare it with the code on the build's page on GitHub. If they differ, do not approve." | Approve on my phone |
| Waiting | "Open the request on your phone and approve it with your fingerprint." with the QR code, how to scan it and the time left, as on `/admin-computer` | Cancel |
| Approved | "Version 1.5 is approved. PCs get it at their next check." | Close |
| The approval ends within `update_approval_remind_days` | "Approve version 1.4 again before 23 February. After that, PCs stop getting updates." | Approve on my phone |
| This phone does not count (`phone_not_trusted`) | "Your phone cannot approve updates yet. Ask an administrator whose phone can." | Close |
| Add a phone (the owner) | "Add Ravi's phone? Call them first and compare the code on their phone." and the code | Approve on my phone, Cancel |
| Phone added | "Ravi's phone can approve updates now." | Close |
| Another administrator in the place of the present one (the owner) | the text for adding, then the text for removing the one before, with their names | Approve on my phone, Cancel |
| ~~Remove the administrator's phone~~ | *no button any more (27 December 2026):* the place is never empty, so another administrator is added instead | |
| Choose the second administrator (the owner) | "If Ravi's phone is lost, Meena and MD can put in the new one together. Meena cannot approve updates. Call Meena first and compare the code on their phone." and the code | Approve on my phone, Cancel |
| Chosen | "Meena can help now if your phone is lost." | Close |
| Take the second administrator off (the owner) | "Remove Meena? Then only MD is left if your phone is lost, and every PC needs a visit." and the code | Approve on my phone, Cancel |
| Taken off | "Meena can no longer help if your phone is lost." | Close |
| An update waits for an approval, and production has only the owner on the list | "Add an administrator's phone first. Updates need two people here." | |
| Anybody but the owner | "Only the owner can change this list." | |
| Pause | "Pause ERP Desktop on all PCs? People have to stop working in it." | Approve on my phone, Cancel |
| Paused | "ERP Desktop is paused. PCs stop at their next check." | End the pause |
| End the pause | "End the pause? Do this only if version 1.4 is safe after all." | Approve on my phone, Cancel |
| Ended | "The pause has ended. PCs start again at their next check." | Close |
| The owner's new phone, for the administrator and the second one | "Priya has a new phone. Call Priya first and compare the code on their phone. Then approve it. MD and Meena must both approve." and the code | Approve on my phone |
| One of the two approved | "You approved Priya's new phone. Meena has to approve it too." | |
| Both approved | "Priya's new phone counts from 11 February at 14:30. Until then it can be stopped." | Stop Priya's new phone? |
| Stop it (each phone on the list) | "Stop Priya's new phone? The old one stays on the list." and the code | Approve on my phone, Cancel |
| Stopped | "Priya's new phone for updates was stopped. The old one stays on the list." | Close |
| The two cannot help (the owner) | "MD and a second administrator cannot put in your new phone. Start again with your phone? Every PC then needs a visit with a new setup file." | Approve on my phone, Cancel |
| All phones lost (the owner) | "No phone on the list can approve any more. Start again with your phone? Every PC then needs a visit with a new setup file." | Approve on my phone, Cancel |
| Failure, and a request that ended without the phone | "It did not work. Nothing was changed. Try again." | Try again, Close |

- **"Nothing was changed" is said only when it is known.** A refusal is known. When an answer is lost, the page says "No connection. Look on your phone to see if it was saved. This page
  looks again by itself." and reads the overview until it has it; then it says what holds.
- **The page only asks.** The server checks each request, the phone decides, and approving the same version again keeps its pause and its last day for older versions.
- **Pause is there whenever a version is out and not paused,** also while a new version waits or an approval ends. It always means the version that is out.
- **Every newer version that was added is listed,** the highest first, each with its own code: a file with a very high number hides neither the real new version nor what the one that is out needs.
- **What the phone gets is what the page showed.** Before the QR code is shown, the page compares the text that will be signed with the version, the code, the pause or the phone the person just read. If they differ,
  it takes the request back and says that it did not work. The server makes version and code out of the stored release file, never out of a field beside it. This does not replace the comparison with GitHub.
- **A release file is untrusted:** at most 4,096 characters, one exact form, every name once, of this product and channel. Anything else changes nothing. It gives no right by itself.
- **A person nobody knows any more** stands there with their phone's code instead of a name.
- **Three more texts** (owner, 27 December 2026): the button "Add Meena as second administrator?"; "Remove Meena? Every PC needs a visit if your phone is lost.", while no administrator is on the list; and on the old
  owner's page after the ownership was passed on "Priya is the owner now. Put Priya's phone in place of yours? Call Priya first and compare the code on their phone.", with the phone's code below.
- **Another second administrator** can be chosen only after the one before was taken off, and nobody is offered for both places.
- **Only the owner, on the phone that is on the list, sees the buttons that change it.** The server and every PC check the same.
- **Not on the page, because no text is agreed:** a last day for older versions (`too_old_after`) and the PCs without a good check. These are calls.
- **The phone app shows no code of its own phone yet,** so "compare the code on their phone" cannot be done until it does.

**On the phone.** The heading is "Updates of the Windows client" or "Updates of the thin client" (owner, 26 December 2026). The lines:

| Line | Meaning |
|:--|:--|
| `WindowsClient 1.2.3` | product and version |
| `Code 7F3K-92QM-4T6P-XW2H` | the package's; the same as on GitHub |
| `Channel stable` | |
| `Pause: none` | or `every version`, `every version older than 1.2.0`, or both |
| `Older versions stop after 2027-01-31` | only when a last day is given |
| `List ...` | the mark of the whole list; it binds the rest and need not be compared |

For a list of phones the lines are `Phones that approve updates of ...`, the channel, `Owner <code>`, `Administrator <code>`, `Second administrator, signs no updates <code>` and `List ...`. For the owner's new phone the
first line is `New phone of the owner, counts after 24 hours`, for its stop `Stop the owner's new phone` (all agreed: owner, 27 December 2026).

**Pausing** goes the same way: the approval says that every version stops ([late browser fix](../sop/windows-client-late-browser-fix.md)). It ends with the approval
of a newer version, or of the same one as a false alarm ("End the pause"). After a pause every later list names the lowest good version by itself.

**What an ended false alarm does:** it frees exactly the version that was paused, and nothing older.

| Was out | Paused | Ended as a false alarm | Later |
|:--|:--|:--|:--|
| 1.4, nothing paused before | 1.4 | every version goes on; no lowest good version | the next versions name none |
| 1.4 as the fix for a flawed 1.3 (lowest good version 1.4) | 1.4 | 1.4 goes on, **1.3 and older stay paused** | every later list names 1.4 or higher |

An old list cannot undo it either way: each PC refuses a list with a lower serial, so a list from before the pause ends no pause, and one from before the flaw was known does not bring the old version back. The server refuses
a false alarm for another version, one without a pause, and one that also asks for another lowest good version (`pause_invalid`).

**The owner's phone is lost** ([SOP](../sop/update-approval-phones.md), D). First the owner gets their account back and sets up a new key phone ([owner and administrators](owner-and-administrators.md)). Then the administrator
and the second one each open `/admin-updates` on their own computer and approve the owner's new phone on their own. It counts 24 hours after the second approval. Until then the old list holds, nobody changes it
(`recovery_waiting`), and the administrator goes on approving updates. Within that time the administrator, the second one or the owner's old phone can each stop it alone. A first approval that nobody joins ends after 3 days.

The owner is told by mail and on the Desk when both have approved, with the time from which it counts. When it is stopped, all three are told. A notice at the first approval already is built, but goes out only once a sentence for it is agreed.

**Without a second administrator, or when one of the two cannot act,** the owner starts a new beginning on the page and approves it on the new phone. It is refused with `recovery_possible` while the two can help, and
with `phones_exist` while the owner's phone on the list works. A paused administrator counts as one who cannot act. **After a new beginning every PC needs a visit** with a new setup file; until then it goes on with the
version it has.

**Which PCs get no updates.** The Desk on a PC tells once an hour when its updater last looked. For a PC in use without a good look for 7 days the
administrators get "A Windows PC gets no updates." and "PC-12, used by Ravi, last checked for updates on 18 December. Check that ERP Desktop is
running and connected on it." (agreed; the names are examples). A PC that never had a good check counts from its approval: "PC-12 has never looked for updates."

**Whose phone is it?** `overview` shows for each phone the person, its role, and whether they can act as an administrator now. The administrators get an alert each day while the administrator's phone on the list belongs to
nobody who can (owner, 26 and 27 December 2026):

| Case | Text |
|:--|:--|
| No longer an administrator | "Ravi's phone still approves updates, but Ravi is no longer an administrator. Take the phone off the list." |
| Paused | "MD is paused, but the PCs still accept updates from MD's phone. The owner can take it off the list." |
| Has a new phone | "MD has a new phone. The PCs still accept updates from the old one. The owner can change that." |
| Not known | "Nobody knows whose phone this is, but the PCs accept updates from it. The owner should take it off the list." |

The owner's own phone cannot be taken off, only replaced. So its alert is the first sentence or two of the case above, without what follows, and one of two endings:

- the administrator and the second administrator can both act: "MD and Meena can put in the owner's new phone on the updates page."
- they cannot: "The owner has to start again on the updates page. Every PC then needs a visit with a new setup file."

The second administrator's phone approves no updates, so its alerts say what is missing:

| Case | Text |
|:--|:--|
| No longer an administrator | "Meena is no longer an administrator and can no longer help if Ravi's phone is lost. The owner should choose somebody else." |
| Paused | "Meena is paused and cannot help if Ravi's phone is lost. The owner can choose somebody else." |
| Has a new phone | "Meena has a new phone and cannot help if Ravi's phone is lost. The owner can add the new phone." |
| Not known | "Nobody knows whose phone the second administrator's is. The owner should take it off the list." |

A person whose name is not known stands there with their phone's code.

**The owner is told of every change** (owner, 27 December 2026), by mail and in the Desk's fixed place for notices, until they have seen it, for 30 days at most:

- "Meena's phone can now approve updates. MD approved this on 27 December at 14:30. If this is not right, open the updates page and take the phone off the list."
- "Meena's phone can no longer approve updates. MD approved this on 27 December at 14:30."

- At the first of the two approvals of the owner's new phone: "MD approved a new phone for you to approve updates. Meena has to approve it too. If this is not right, call Meena now." The notice at the second one takes its place.

A mail that cannot be sent stops nothing. The notice is made by the server, so a server in wrong hands can leave it out.

**The other alerts to the administrators** (owner, 26 December 2026), looked at once a day:
- "Approve version 1.4 again before 23 February. After that, PCs stop getting updates.", from `update_approval_remind_days` before the end.
- After the last day, until somebody approves: "Version 1.4 was not approved again by 23 February. PCs no longer get updates. Approve it again."
- "Calls with people on other Matrix servers was changed. It takes effect after the server has been updated.", once for each change of that setting.

## 4. The rules (logic)

### The three phones, and how each PC checks them

**State:** decided by the owner on 27 December 2026, built, not released. It replaces "any phone on the list may change the list".

The list of phones says who is who, and every PC reads it that way:

| On the list | Signs updates | Changes the list | Puts in the owner's new phone |
|:--|:--|:--|:--|
| `owner` | yes, alone | yes, alone | |
| `admin`, the administrator | yes, alone | no | together with `helper` |
| `helper`, the second administrator | **no** | no | together with `admin` |

No phone stands in two places. A real site has an owner and an administrator, and should have a helper; a test site has the owner alone. A new administrator takes the place of the old
one in the same step. The first administrator is the server's rule: a real site asks for no approval of an update without one (`admin_needed`), except for a pause. **Once a list has an administrator, no PC takes a later one without**
(`chain_broken`), whoever signed it. So nobody is only taken off: another administrator takes the place in the same step.

**They are different people:** the server compares the employee records, when somebody is put on the list and again when the two help. A second account has no employee record of its own, so nobody is put on while one of
the people on the list has none, **the owner included** (`person_unknown`), nor when two have the same (`person_same`). The page says "It did not work. Nothing was changed. Try again." to both; no better text is agreed. A PC sees phones only and cannot check this.

**A real site's setup file names two people.** Packing and every PC refuse one with the owner alone (`config_phones`), except for a test site and a trial build. So the page gives the file only after the administrator was added.

**A test site has its own channel.** Its lists and builds say `test`, a real site's say `stable`, and each PC takes only what its `update_channel` says. A test site is a copy of the real database with the same
phones, so without this its owner could sign there, alone, what real PCs would take. In a copy the real lists, builds and waiting requests stay unseen: the owner begins with "Use my phone" again.

**A change of the list counts** when the owner's phone of the list before signed exactly the new one. That covers a new administrator or helper, the helper taken off, and an owner who passes the
ownership on while the old phone still works. **One other change counts:** the owner's phone replaced and nothing else, signed by `admin` **and** `helper`. It counts 24 hours after the later
of the two signatures **and 24 hours after this PC first read it**, and never when a stop is in the file that `owner`, `admin` or `helper` of the old list signed within those hours. One "no" is enough. Until it
counts, the old list holds, so updates go on.

**What each PC does, whatever the server says**

- It keeps the last list that an owner's phone signed, and beside it a replacement and its stop, once read. A file that leaves out the stop later does not undo it.
- **The change becomes final.** When the PC's own 24 hours are over and the file it reads then has no stop, the new list is the one it keeps, and it takes no stop any more, whatever time the stop names. A restart, a changed clock
  or an update of the client does not open it again. A PC that was off when its hours ended still takes a stop from the first file it reads. ~~"A stop that comes late still takes the new phone back"~~ (replaced 27 December
  2026: a thief with the old phone and a clock set back could have brought the lost phone back.)
- **Each PC counts the 24 hours itself too.** The phones' own times are not enough: two clocks set back, or a server that lies about how wrong they are, would skip them. So the PC keeps in `phones.json` when it first
  read the replacement and how long that is ago. It goes by the time since Windows started, sleep counted, which nobody can change; only over a restart it uses the clock, and never counts backwards. A restart or an
  update of the client begins nothing anew. ~~"A lying server cannot make a signature older"~~ (wrong, corrected 27 December 2026).
- **Only a setup file brings other phones.** A person starts it at the PC. An update may carry an older list of the same chain, which changes nothing; one with any other list is refused (`package_phones`), whoever approved it.
- One replacement at a time; a second one counts only after the first was stopped or counts itself. A signature is for one list and one purpose (`phones`, `recovery`, `recovery_stop`).

| Case | What happens |
|:--|:--|
| A PC was off for weeks | the file has every step since the beginning; it reads them in order. A replacement of long ago counts 24 hours after this PC read it. Till then the administrator's updates go on there; one that the new phone signed waits (`list_not_yet`) |
| The PC's clock is behind | the new phone counts later there; the administrator's updates go on. Over a day behind: `list_not_yet`, as before |
| The PC's clock is ahead, or is moved | nothing is shortened while Windows runs. Moved ahead and then restarted, that PC can count too early, and the change can become final there too early. Then only a visit takes it back |
| The owner changes the phone as planned | the account's new key phone ends the old one on the server, so it goes the way of a lost phone: two signatures, 24 hours, no visit |
| Ownership is passed on | the old owner's phone signs the new owner in; if it does not, the two do |
| One person would be both `admin` and `helper` | refused: one phone cannot stand twice, and the server compares the people |
| The owner's phone is lost and there is no helper, or one of the two cannot sign | a new beginning, and a visit to every PC. The administrator goes on signing updates until then |
| A list in the older form, without roles | refused (`config_phones`, `chain_broken`). No version was ever released, so no Windows PC has one |

**Open by design:**

- **A hacked server can withhold a stop.** It can keep a new list, a replacement or its stop from a PC; the PC cannot know. If `admin` and `helper` act together against the owner *and* the stop is hidden, that PC takes
  their phone after 24 hours, and only a visit takes it back. **Known limit, accepted by the owner on 27 December 2026** and looked at again after the first release. It cannot do it with one of the two, and it can invent nothing. The notices come from the same server.
- **One approved bad package controls a PC.** The package has no signature of its own. The phone signs its SHA-256, and nothing else says that it is ours. So one approving phone, the owner's or the administrator's, and
  a file on the update server are enough. Such a program can change anything in the client's folder, the list of phones too. What stands against it is the code, compared on GitHub's own page.
- **A thief with the owner's old phone, and a hacked server,** can keep a PC that never read the replacement with the old phone: the server hides the new list, and the thief approves updates and new lists for it there. That PC
  is the thief's until somebody visits it with a new setup file. A PC on which the change is final is safe from this.
- **Each of the three can stop every replacement.** If the administrator or the second one does it, the owner first pauses or removes that person's account as an administrator; the two are then not enough, so the way goes
  on with a new beginning and a visit. A thief with the old phone and its unlocked fingerprint can do the same.
- **The administrator's lost phone** counts until another administrator is added. When nobody is there for that, pause the updates.

**Who can stop it from which phone:** the administrator and the second one from their normal signed-in phones. The old phone is signed out by the server as soon as the owner's account has its new key phone, so it can only
where it still belongs to a working account (the ownership was passed on). No text promises that it can. Before that, getting ownership back has its own 24 hours, in which the old phone stops everything
([owner and administrators](owner-and-administrators.md)).

### All rules

| Rule | Who, when, why |
|:--|:--|
| An administrator approves each update with the fingerprint, once for all PCs; the owner's phone or the administrator's is enough | Owner, 25 and 27 December 2026 |
| Only the owner's phone changes the list; one administrator beside it, and a new one takes the place of the old in one step | Owner, 27 December 2026. *Replaced* "any phone on the list" |
| The owner's lost phone: administrator and second administrator together, after 24 hours, and each of the three phones can stop it alone | Owner, 27 December 2026. *Replaced* "another phone on the list adds it" |
| The owner is told of each phone that comes or goes | Owner, 27 December 2026 |
| A mark of the phone's own key may stand in place of the sign-in name, for the approval of updates only | Owner, 27 December 2026: the list is public |
| A test site's list holds only the owner's phone; production has two, and either one approves alone. The server enforces both | Owner, 26 and 27 December 2026. *Replaced* "two at least" everywhere |
| The page asks for an approval again 15 days before its end; the number is the administrators' (design) | Day 45, when the release procedure approves again |
| No key outside a phone. ~~An Ed25519 key and a spare, kept by the operator~~ | Owner, 25 December 2026: "i dont want any other keys apart from the one stored on the user phone". *Replaced* the key of 24 December 2026 |
| A new administrator's phone counts only after the owner's phone has approved it; the owner's counts from the start | Owner, 25 December 2026: nobody lets themselves in |
| Each PC counts the 24 hours from its own first reading; only a setup file brings other phones; no list without an administrator after one with; a test site has its own channel (design) | 27 December 2026, after a review: each was a way round the rules above |
| A pause can be asked for whenever a version is out; a false alarm can be ended on the page, on a phone | Owner, 26 December 2026. *Replaced* "only when nothing is new" |
| An ended false alarm frees only the paused version (design) | An older version with a known flaw must not come back by the way of another version's false alarm |
| A list counts for 60 days | Owner, 25 December 2026. A list held back by somebody else ends by itself |
| Staff get the Windows client only with a browser engine that has Chromium 156.0.8078.159 or later | Owner, 24 and 25 December 2026 |
| The alert after 7 days without a check; the number is the administrators' | Owner, 25 December 2026 |
| A day counts as "in use" when the Desk was open and there was no newer check; two such days are needed (design) | A PC back from a holiday raises nothing |
| The two products share nothing: builds, phones, chain and list are each their own (design) | An approval for one is never one for the other |
| The code is compared with GitHub, not with the business system (design) | A business system in wrong hands can show anything, but it cannot change the code |

**What it protects, and what not, when the business system is in wrong hands:** nobody there can sign, so no PC takes a list that no trusted phone signed. **Two
things rest on the person:** comparing the code, and approving a new phone only when they asked for it themselves. The app does not show a phone's
code anywhere else, so a foreign phone looks like the expected one. Once approved, it signs every later update. The server can also hold back updates
and pauses; the 60 days are the limit of that.

**On the Windows client the approval protects against** the download server and the network, **not against a program that runs as the same Windows user.** The client is installed in that person's own folder, without administrator
rights, so such a program can change its files, the updater and the phones it trusts.

**When the owner's phone is lost and the two cannot help,** each PC needs a new setup file. Known and accepted (owner, 25 December 2026).

## 5. In the code

| Where | What |
|:--|:--|
| [`erpnext_drive_integrations/desktop_updates/`](../../erpnext_drive_integrations/desktop_updates/README.md) | lists, texts, approvals, the PCs' last checks; the calls with who may use them |
| `www/admin-updates.html`, `www/admin_updates.py`, `public/desktop_updates/admin-updates.js` | the administrators' page, in the look of `/admin-computer`; `tests/test_desktop_updates_page.py` |
| Record types **Desktop Release**, **Desktop Update List** | the builds; the lists with their approvals |
| `custom_hr/computer_changes.py` (P364) | "started on the computer, approved on the phone": the QR code, the screen, "Not me" |
| [`integrations/desktop-client/update/`](../../integrations/desktop-client/update/README.md) | the reader on the PC, packing, the codes on the PC's side |
| `tests/desktop_update_vectors.py` | the example files both sides are tested with |

**Settings:**

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `windows_update_alert_days` (Phone App Settings) | 7 | 3 to 30 | the administrators |
| `update_approval_remind_days` (Phone App Settings) | 15 | 7 to 30 | the administrators |
| `windows_client_name` (Phone App Settings) | ERP Desktop | up to 60 characters; the same as `name` in `config.json` | the administrators |
| `desktop_updates_folder` (site config) | none: nothing is written | a whole path that exists and that only the business system can write to | the operator |
| `desktop_updates_product` (site config) | none: `windows_client_name` without spaces and signs | 2 to 40 letters, digits, `.`, `_`, `-`; the same as `product` in `config.json`. Set it before the first phone | the operator |
| `update_channel` (`config.json`) | `stable` | `stable` for a real site, `test` for a test site | the operator |
| `trusted_phones` (`config.json`) | none, needed; a real site needs owner and administrator | the owner, the administrator and the second one, each at most once, as `first_phones` gives them |
| `cloud_test_copy`, `onboarding_test_copy` (site config), `CLOUD_DEPLOYMENT_TIER` | not a test site | on or off; `test` | the operator, with a new setup file |
| the product `thinclient` (`products.py`) | off | on or off | the developer, after the owner's decision |

**The timer's command:** `bench --site <site> execute erpnext_drive_integrations.desktop_updates.service.write_published`. It writes `windows/updates.list` in one step, only when it changed, and
never takes one away. It answers `off`, or for each product `written`, `the same` or `nothing approved`. `kept, a step was signed too early`: the PCs would
refuse the new file and every later one, because a change of the phones names a time before the owner's phone counted. The file that is out stays, and the administrators get an alert. The server refuses such a
signature when it comes (`signature_expired`, "Do it again."), so this is only the second look. The same check on a file: `python tools/check_update_list.py updates.list`.

**What the public can read in the list:** what the phone signed, because the PCs check exactly that. The reason is always "Approval of updates"; what the administrator typed stays in the business
system. Also there: times, a one-time ID, the phones' public keys, and **the approving person's sign-in name**, until the phone app puts the mark of its key there (section 6).

**Refusal codes, server:** `release_invalid`, `release_trial`, `release_channel` (a build of the other site: test or real), `person_unknown` (no employee record), `person_same` (one person in two places), `release_exists`, `release_unknown`, `release_older`, `release_phones` (the build trusts phones that are not
known here), `pause_invalid`, `day_invalid`, `product_invalid`, `product_unknown`, `product_off`, `field_not_possible`, `phones_invalid`, `phones_exist`,
`phones_missing`, `phone_not_trusted`, `person_invalid`, `approval_other`, `nothing_to_change`, `owner_only`, `admin_paused`, `test_site` (a test site has the owner alone), `admin_needed`, `recovery_waiting`
(the owner's new phone is on its way), `recovery_possible` (the two can help, no new beginning), `recovery_not_possible` (no second administrator), `recovery_second` (the same person twice), `recovery_over` (nothing left to
stop), `owner_phone_counts` (the owner's phone is on the list already), `signature_expired` (also: the phone's time lies before the moment from which the owner's phone counts, or more than 24 hours before the request on the computer: the PCs would refuse that list, and a step of the phones for good), and those of a change started on a computer
(`not_allowed`, `computer_only`, `sign_in_again` among them).

**On the PC** (`update.log`): `list_missing`, `list_too_large`, `list_damaged`, `list_invalid`, `list_product`, `list_channel`, `list_serial`, `list_expired`, `list_not_yet`,
`chain_broken`, `approval_unknown`, `approval_other`, `approval_damaged`, `approval_clock`,
`package_phones` (an update with other phones); the others are in the updater's README.

## 6. Differences between what was agreed and what is built

These wait for the owner's decision (P198):

- **An owner who is not an administrator approves no updates.** "The owner's phone counts from the start" was agreed, and an owner need not be an administrator
  ([owner and administrators](owner-and-administrators.md)). Every call asks for an administrator who can act (`not_allowed`, `person_invalid`). The owner may add themselves first.
- ~~A removed or paused administrator's phone goes on counting.~~ *Closed 25 December 2026:* the person is checked too. Their phone starts and approves nothing on the server, and the daily alert asks for it to
  be taken off. **A PC looks at phones only,** so take it off all the same.
- ~~When every phone is lost, the server cannot begin a new list.~~ *Closed 25 December 2026:* `restart_phones`.
- **The approving person's sign-in name is in the public list** until the phone app is changed. The server reads both forms (27 December 2026): the name, or the SHA-256 of the phone's public key
  (DER SubjectPublicKeyInfo, 64 small hex digits), and that mark only for the approval of an update, and only the mark of the very key that signed. The page and the records go on showing who it was. Lists approved
  before keep the name.
- ~~A PC that never had a good check raises no alert.~~ *Closed 25 December 2026.* Still not told: a PC whose Desk no longer opens.
- ~~An alert before the 60 days end.~~ *Closed 26 December 2026.*
- ~~A notice to the owner when a phone is added.~~ *Closed 27 December 2026.*
- **The thin client's reader knows only the older list without roles.** That product is switched off. It must learn the roles before it is switched on.

## 7. Not tried yet

The page on a real site, in the Windows client and with a real phone; the approval's text on a real phone; the stop on a real phone; a restart of Windows within the 24 hours; the migrate; a real update server and the timer that fills its folder.

## 8. SOPs and related guides

- [Making, approving and publishing a version](../sop/windows-client-release.md), [the phones that approve](../sop/update-approval-phones.md),
  [a critical browser fix is late](../sop/windows-client-late-browser-fix.md).
- [The Windows client](desktop-client.md), [approvals on the phone](phone-approvals.md).
- Work items: P198, P364.
