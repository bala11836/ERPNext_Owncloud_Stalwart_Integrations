# Work and Personal on thin clients, and the session log (P236)

**State:** built on its branch (13 December 2026) for the single update; tried in the virtual PC (see section 7), not
yet on a real office PC or the test site's ERP. Development is assisted by AI agents (Claude Code).

## 1. What it is for, and who uses it

The owner decided (13 December 2026) that a thin client may offer, next to the usual **Work** kiosk, a **Personal**
profile: a full Chromium for the person's own use, with tabs, the address bar, windows, Chrome Web Store extensions and
their own Google sign-in. It is sealed from the company (the internet only) and kept in memory only. Later the same day
the owner added: "admin should be able to know whos on private profile. a log should be kept how lona a user spent on
private and work profiles", and "admin will have a setting to allow personal profiles for certain users (default to
allow) and in certain time only (default - not restricted)".

| Role | Uses it for |
|:--|:--|
| Office staff | Work, as always; Personal when the company offers it, after signing in with their company account |
| Admin (System Manager) | turns Personal on per company or site; blocks people or roles; sets the hours, idle time, extension lists, retention; names who may read the log |
| Log readers (roles the admin names) | who is on Personal now; time per person per day and week; the latest sessions |
| Operator | the machine settings of Personal (memory, ports, extension sources) in the thin clients' signed settings; builds the image with the block list |
| Owner | whether Personal is offered at all; how a misuse report is handled |

**What is recorded, for both profiles:** who, which thin client, which site, which profile, the start, the end, the
duration and how it ended. **Never** the sites visited, page titles, searches, downloads or anything typed. The
thin client has no record of them to send: the DNS filter counts refusals but keeps no names, and the profile is
wiped. Both start screens say: "Your time here is recorded under your name."; Personal adds "Nothing is saved".

## 2. Setting it up from scratch

1. **The ERP side** comes with this application: `bench migrate` creates **Thin Client Profile Settings** (single),
   its tables and **Thin Client Session**. Personal is **off**; Work sessions are logged from the first thin client
   with the P236 image.
2. **The thin clients** run an image with P236 (`thinclient-profile-ctl`). Nothing to set: the machine settings
   (section 5) have defaults that suit most PCs.
3. **Name the thin clients' sites** (needed only for per-site rules or the site column): **Thin Client Profile
   Settings**, table **Devices**: each thin client's name as the Devices page shows it (`thinclient-xxxxxx`), its site,
   and its company if there are several.
4. **Who may read the log:** **Log reader roles** (System Manager always may).
5. **Turn Personal on** for a site or the company (SOP [Personal on thin clients](../sop/thin-client-personal.md)), with
   the hours if any.
6. Check on a thin client of that site: the start screen shows **Work** and **Personal** within a minute.

## 3. The workflow

### Starting

1. The thin client starts on its start screen. Every minute it asks the ERP whether Personal is offered here and now
   (the company switch, the site, the hours). If not, the start screen goes straight to the Desk's sign-in, as before.
2. If it is, the start screen shows **Work** and **Personal**, each with its notice.
3. Either way the person signs in to the Desk with their company account. The Desk asks the ERP for a **ticket** for
   this session and hands it to the thin client; the thin client logs the start.
4. **Work:** the Desk, as always.
5. **Personal:** the ERP checks the person (blocked? outside their hours?). If they may, the Desk signs itself out at
   once (the personal browser gets nothing from that sign-in: no cookies, no tokens; it is another Linux user with its
   own empty profile) and the personal browser opens on its own screen with the **Personal** bar: "Personal", the
   notice, the time left near the end of the hours, and **End Personal**. If they may not, the Desk says why and stays
   on Work.

### During

- Every five minutes the thin client tells the ERP the session is still open (a "beat"). The answer can move the end
  of the hours, or end Personal at once when the admin has turned it off or blocked the person.
- Five minutes before the end of the hours the bar shows "Personal ends in N min".
- Downloads go to the session's own Downloads folder, in memory, and go with it.

### Ending

| How it ends | Reason in the log | What happens |
|:--|:--|:--|
| Work: Sign out on the Desk | `sign-out` | the start screen again when Personal is offered here; else the sign-in page, as before |
| Personal: **End Personal**, or its last window closed | `sign-out` | wiped; the start screen |
| Personal: no key or mouse for the idle time | `idle` | wiped; the start screen |
| Personal: the end of its hours | `time-window` | warning five minutes before; then wiped |
| Personal: the admin turns it off or blocks the person | `sign-out` | at the next beat (five minutes at most); wiped |
| The kiosk restarts, the PC shuts down or restarts | `restart` | wiped (a restart wipes everything anyway: it lives in memory) |
| Power lost, network gone, a crash | `unknown` | the thin client closes it at its next start at the last beat; the ERP closes a session it has not heard from for 30 minutes |

**The wipe:** the personal browser and its DNS filter are stopped, every process of the personal user is killed, its
memory folder (profile, extensions, cache, downloads) is unmounted and removed, its firewall rule is dropped.

## 4. The rules (logic)

| Rule | Decided | Why |
|:--|:--|:--|
| Personal is off until the admin turns it on, per company or site | owner, 13 December 2026 | a company chooses to lend its PCs |
| Allowed per person and per role, default **allowed**; the person's setting wins over the role's; any role "Not allowed" blocks unless the person's own rule allows | owner, 13 December 2026 | "default to allow" |
| Hours: default no restriction; per company, site, role or person, the most specific wins; the thin client's local time; overnight windows allowed | owner, 13 December 2026 | "in certain time only (default - not restricted)" |
| A company sign-in before Personal, only to record who and when; nothing of it carried into Personal | owner, 13 December 2026 | the company knows who used its connection |
| Sealed: the internet only (no office network, no private network, no company hosts) | owner, 13 December 2026 | a personal browser must never reach the company's systems |
| Nothing saved: memory only, wiped at sign-out, idle (default 10 minutes, 2 to 60), the end of the hours, every restart | owner, 13 December 2026 | the next person finds nothing |
| A public block list (adult, gambling, malware) in a DNS filter | owner, 13 December 2026; DNS filter and list chosen in the decision log | the company's connection and name |
| Extensions: every Web Store extension by default; the admin may allow only some or block some | owner, 13 December 2026 | "a full Chromium" |
| One log for both profiles; never what the person does | owner, 13 December 2026 | time spent, not surveillance |
| Log kept 90 days by default (30 to 365) | owner, 13 December 2026 (setting); default chosen to cover a quarter | |
| The ERP decides; the thin client only carries out | design, 13 December 2026 | per person, role and hours can only be decided where the people and roles are |

## 5. In the code

### The ERP (module `thinclient_sessions`, `erpnext_drive_integrations/thinclient_sessions/README.md`)

**Thin Client Profile Settings** (System Manager; Frappe's version history records who changed what and when):

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `personal_enabled` | off | on or off | admin |
| `personal_days`, `personal_from`, `personal_to` | no restriction | days Mon..Sun; both times or none; not equal; to before from is overnight | admin |
| `idle_minutes` | 10 | 2 to 60 | admin |
| `personal_rules` | none | Company, Site, Role or Person; Allowed or Not allowed or empty; a window; one rule per level and value | admin |
| `devices` | none | thin client name, site (1 to 80 characters), company | admin |
| `extensions_allowed`, `extensions_blocked` | empty | at most 200 IDs each; none in both | admin |
| `retention_days` | 90 | 30 to 365 | admin |
| `log_reader_roles` | empty | existing roles | admin |

Refusal codes when saving: `tc_setting_out_of_range`, `tc_setting_not_a_number`, `tc_bad_time`, `tc_bad_days`,
`tc_bad_extension_id`, `tc_bad_role`, `tc_bad_user`, `tc_bad_device`, `tc_duplicate_rule`.

Calls (`erpnext_drive_integrations.thinclient_sessions.api`): `offer` (anyone, the thin client before sign-in: only
offered or not, and until when), `ticket` (the person signed in), `event` (the thin client, with the ticket: start,
beat, end), `live`, `totals`, `sessions` (log readers). Refusal codes: `tc_not_signed_in`, `tc_bad_request`,
`tc_session_taken`, `tc_personal_off`, `tc_personal_not_for_you`, `tc_personal_outside_hours`, `tc_bad_ticket`,
`tc_not_allowed`. Jobs: hourly `close_stale` (30 minutes unheard: `unknown`), daily `purge` (retention).

The admin page `/thin-client-sessions` (log readers): who is on Personal now (person, thin client, site, since when);
time per person for Work and Personal, today and this week; the latest sessions.

The Desk page on a thin client (`www/place_holder.html`, block "P236"): asks the helper for the session's id, gets the
ticket, hands it over; for Personal signs itself out; shows `tc_personal_*` refusals in words.

### The thin client (`integrations/thinclient/README.md`, "Work and Personal")

Machine settings in the signed thin-client settings (operator):

| Setting | Default | Range |
|:--|:--|:--|
| `personal.memory_max_mb` | 1500 | 400 to 4000 |
| `personal.session_mb` | 1024 | 256 to 4096 |
| `personal.ports` | `[80, 443]` | 1 to 10 different ports |
| `personal.extension_sources` | `[]` | at most 10 `https://` patterns |

- `thinclient-profile-ctl` (root): the offer, the choice, the session log, the personal session and its wipe.
- `tcsession.py`: the queue. Events wait on TC_DATA (memory when there is none) until the ERP answers; a session id
  makes a resend harmless; sessions left open are ended as `unknown` at the next start.
- `tcpersonal.py`, `thinclient-personal-dns`, `thinclient-personal.service`: the firewall rule (lookups to the DNS
  filter; only `personal.ports` to the internet; never this machine, RFC 1918, link-local, CGNAT and the tailnet range,
  the company's own addresses), the DNS filter (the block list and the company's names, by suffix), the Chromium
  policy (the company's names blocked, `DnsOverHttpsMode` off so the filter is not bypassed, extensions, no printing),
  the sandbox (user `tcpersonal`, no kiosk, Web, settings, vault or printer files).
- Helper refusals of `/session/begin` (Personal): `not-offered`, `busy`, `not-available`, `no-answer` (the ERP did not
  take the start; Personal never opens without it), `not-allowed`, `failed`, `bad-request`.

**The block list:** StevenBlack/hosts at a pinned release (`integrations/thinclient/blocklist-lock.json`), only its
sources whose licence allows commercial use (MIT, CC BY 4.0, CC BY-SA 4.0), each file checked by SHA-256 at the build.
About 77,000 adult, 7,000 gambling and 65,000 malware names. Refreshed by moving the lock (`blocklist.py pin --tag`) in
a pull request with an image update.

## 6. Setup checklist

- [ ] The ERP migrated (Thin Client Profile Settings exists).
- [ ] The thin clients run the P236 image.
- [ ] Devices table: each thin client's site.
- [ ] Log reader roles named.
- [ ] Personal turned on where wanted, with hours if any (SOP).
- [ ] People or roles blocked where the owner decided.
- [ ] Checked on one thin client: Work and Personal shown; Personal opens with its bar and notice; the office
      network and the Desk do not open in Personal; End Personal returns to the start screen; the session shows on the
      admin page.

## 7. Tests

- `tests/test_thinclient_sessions.py` (ERP): the settings and refusals, who, where and when, the ticket, the log, the
  jobs, the live view, totals, readers only.
- `tests/test_thinclient_personal.py` (thin client): the machine settings, the start page's choice shown only when
  offered, the session log (resend without duplicates, every end reason, sessions left open), the personal session's
  start, idle, hours (warning then wipe), turned off while open, restart, the firewall rule, the policy, the block list,
  the DNS filter, the helper's routes, the bar.
- The virtual PC (on the test VM, with a stand-in "internet" site): results in the pull request.

## 8. SOPs and related guides

- SOP [Personal on thin clients](../sop/thin-client-personal.md): turning Personal on for a site; blocking a person;
  hours; a misuse report.
- [Thin clients](thin-clients.md), [The Web app on thin clients](thin-client-web.md).
