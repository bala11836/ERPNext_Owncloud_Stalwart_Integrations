# Personal on thin clients: turning it on, blocking a person, hours, and a misuse report

**Status:** applies once P236 is on production · **Owner of this SOP:** admin · **Last reviewed:** 13 December 2026

## Purpose

A thin client may offer a **Personal** profile next to Work (guide `docs/guides/thin-client-personal.md`): a full,
sealed Chromium kept in memory and wiped at the end. It is off until an admin turns it on. Nothing in code decides
where it is offered, for whom or when, so these steps rely on a person. A misuse report needs care: the log says who
used Personal and when, never what they did there, and this SOP must not be used to look for more.

## Who

- **Owner:** decides whether a site offers Personal, and what happens after a misuse report.
- **Admin (System Manager):** turns it on or off, blocks people or roles, sets hours and extension lists, names the
  log readers.
- **Log readers** (roles the admin names): read who used Personal and for how long.

## When

- A site's manager asks for Personal and the owner agrees.
- The owner decides a person or a role may not use it, or only at certain hours.
- Someone reports misuse of Personal (a complaint, a warning from the internet provider, a person seen using it
  wrongly).

## Steps

### 1. Turning Personal on for a site

1. **Thin Client Profile Settings**, table **Devices**: every thin client of the site has its site (and company if
   there are several). A thin client not listed has no site and follows only the company switch.
2. Table **Personal rules**: add a rule, Applies to **Site**, value the site's name, Personal **Allowed**; and a
   window (days, from, to) if the owner gave hours. Leave the company switch (`personal_enabled`) off unless every
   site should offer it.
3. Save. A refusal names what to correct (`tc_bad_time`, `tc_bad_days`, `tc_duplicate_rule`, ...).
4. Within a minute the site's thin clients show **Work** and **Personal** on their start screen. Check one: open
   Personal with your own account; the bar says "Personal"; the Desk's address does not open; **End Personal** returns
   to the start screen; the session appears on `/thin-client-sessions`.
5. **Turning it off:** set the rule's Personal to **Not allowed** (or remove the rule). Open personal sessions end at
   their next beat (five minutes at most) and are wiped.

### 2. Blocking a person or a role, or limiting their hours

1. Table **Personal rules**: Applies to **Person** (their user) or **Role**, Personal **Not allowed**; or Allowed
   with a window.
2. The person's own rule wins over their roles'. To let one member of a blocked role use it, give that person a rule
   with **Allowed**.
3. A person already on Personal is ended at the next beat when blocked, or warned and ended at the end of the new
   window.

### 3. A misuse report

1. **Write down the report** (who reported, what, which thin client, when) in the private records' incident list,
   not in a chat.
2. **Find the session:** `/thin-client-sessions`, latest sessions (filter by person if known), or by the thin client
   and the time. It shows the person, the thin client, the site, the start, the end and how it ended. **There is
   nothing more to find:** no sites, no pages, no downloads. Do not ask the operator to look at the thin client: its
   personal session is already wiped.
3. **If the report is urgent** (ongoing, or a legal risk): block the person (step 2) at once; their open session ends
   within five minutes. Tell the owner.
4. **Bring the facts to the owner:** the report and the session rows. The owner decides what follows (a talk, a
   block for a time, Personal off for the site, a complaint to the provider's abuse desk). Record the decision with the
   report.
5. **Tell the person** what was decided, by the owner's chosen channel.
6. **A pattern** (the same kind of report from several people): the owner may turn Personal off for the site, or ask
   the operator to add a category or a list to the block list (a pull request moving `blocklist-lock.json`, with an
   image update).

## Checks

- Once a month: the Devices table matches the thin clients on the Devices page; the log readers are still the right
  roles; `retention_days` still matches the owner's choice.
- After each change: one thin client of the site shows (or hides) Personal as expected.

## Record

- Each change is in Frappe's version history of Thin Client Profile Settings (who, what, when).
- Turning Personal on or off for a site, and every misuse report with its decision: the private records (owner's
  decisions, incidents), with no more detail about the person than the report needs.

## When it goes wrong

- **Personal not shown though on:** the thin client is not in Devices with that site; the window is closed (the
  thin client's own time zone); the thin client cannot reach the ERP (it shows Work only until it can). Check the
  thin client's name on the Devices page.
- **The person sees "not for you" or "outside hours":** a Person or Role rule says so; the person's rule wins.
- **A session stays "open" on the admin page:** the thin client lost power or its network; the hourly job closes it
  as `unknown` 30 minutes after its last beat, and the thin client sends its own end when it comes back.
- **A site that should be blocked opens in Personal:** the block list is public and never complete. Note the address
  in the private records; the operator decides with the owner whether to add a list at the next image.
