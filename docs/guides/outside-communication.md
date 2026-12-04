# Outside communication (Telegram bot)

**Planned, not built** (P178; owner, 3 December 2026). This guide records the agreed workflow and rules so they can
be built and set up. Nothing here works yet.

## 1. What it is for, and who uses it

Short communication with everyone outside the company, through one company Telegram bot, built into the ERP.

| Role | Does |
|:--|:--|
| Outsider (Telegram user) | opens the bot, shares their number, writes, answers alerts and consents |
| Outside-room member (selected head-office staff) | answers in the outsider's thread |
| Front desk (two or three head-office people) | assigns a department to unknown or doubtful contacts |
| Admin | rooms and members, routing, settings, the monthly review |
| Project staff | no outside communication |

## 2. Setting it up from scratch

1. Create a bot for production and a separate one for testing; keep the tokens in the secret store.
2. Have chat running ([Chat](chat.md)).
3. Name the departments that get an outside room, their members and the front desk.
4. Set which contact types may reach which departments.
5. Put the bot's link and QR code on the website.
6. Agree the wording of alerts and consents.
7. Check on the test site with enrolled test recipients only: first contact, routing, replies, consent, mail fallback.

## 3. The workflow

| Step | What happens |
|:--|:--|
| First contact | The outsider presses Start, shares their own number |
| Routing | A reply about an ERP alert goes to the record's department; a known contact with one relationship goes to it; with several, a menu of the allowed ones; unknown, duplicate or doubtful goes to the front desk |
| Conversation | One permanent thread per outsider in a department's outside room; members are alerted; any member replies |
| ERP alert or notice | Sent through the bot and copied into the thread |
| Consent or approval | The outsider presses a button; the ERP keeps answer, time, wording and account |
| Wrong department | A member moves it; the outsider is told; only selected messages go along |
| Not started the bot | The ERP mails the bot link and shows the message as not delivered on Telegram |
| Telegram or the bot unavailable | The ERP sends mail |

## 4. The rules (logic)

| Rule | Who decided, when |
|:--|:--|
| Only the bot; no employee or shared Telegram accounts, no web chat | owner, 3 December 2026 |
| Default channel for short communication with all outsiders | owner, 3 December 2026 |
| No personal numbers; project staff do not engage outsiders | owner, 3 December 2026 |
| Departments have separate internal and outside rooms; selected members only | owner, 3 December 2026 |
| The number is accepted only when Telegram shows it is the sender's own | owner, 3 December 2026 |
| One permanent thread; never archived | owner, 3 December 2026 |
| The outsider sees only the department's name; inside, the sender is shown | owner, 3 December 2026 |
| Routing and front desk as in part 3 | agent proposal, owner "go", 3 December 2026 |
| The ERP holds the one member list; members cannot invite; additions by another route are removed and reported; project staff refused; leavers and department changes removed; changes logged | agent proposal, owner "go" |
| Top management and department heads are not added automatically | agent proposal, owner "go" |
| Everything typed in an outside thread goes to the outsider; internal talk stays in the internal room | agent proposal, owner "go" |
| Employees may edit or delete for 15 minutes; our log keeps both, with who did it | agent proposal, owner "go" |
| Everything is saved on arrival in an ERP log nobody can edit | agent proposal, owner "go" |
| Salary, bank and identity details are not put in a message; a link to a secure page is | agent proposal, owner "go" |
| A consent button is a record of consent, not a signature | agent proposal, owner "go" |

**What we cannot control:** outsiders can edit their messages (we are told and keep both) and delete them on both
sides (as far as known the bot is not told; to be proven on the test site). Important documents therefore also go by
mail or stay behind a secure link.

## 5. In the code

Not built. Planned settings (admin panel):

| Setting | Default |
|:--|:--|
| Departments with an outside room, and their members | none |
| Front desk members | none |
| Alert the admin when the front desk has not acted | 30 working minutes |
| Which contact type may reach which department | none |
| Employee edit or delete window | 15 minutes |
| Membership review | monthly |

Ranges are set when built. Bot tokens are secrets, not settings.

## 6. SOPs and related guides

[Outside communication SOP](../sop/outside-communication.md); [Chat](chat.md); [Sign-in](sign-in.md);
[Inviting and onboarding](invite-and-onboard.md); work items P178, P73, P146, P144.
