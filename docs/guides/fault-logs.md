# Fault reports from thin clients and Windows clients

When something goes wrong on one of our PCs, the PC tells the ERP by itself. The ERP groups the same fault, and the administrators find one
entry for each in their alerts (P198). The person at the PC sees nothing new. No outside service and no AI service has a part in it.
Written with AI assistance (Claude).

**State:** built on 28 December 2026, not on any site. The words on the administrators' screens are not agreed with the owner yet.

## 1. Workflow

1. **A fault.** The screen, the Desk or a program hangs or ends by itself, a PC or a sign-in does not start, an update does not work, or the network drops
   again and again (5 times in 30 minutes).
2. **The PC reports it at once**, from its own program and not through the page, so a page that hangs changes nothing. Without a network the report stays on
   the PC and goes later.
3. **The ERP groups it** by kind, part and version, for thin clients and Windows clients apart.
4. **The administrators** see one numbered problem in the Inbox and on `/admin-alerts`: "Problem THIN-5: Screen froze on 3 thin clients", with the first and
   the last time, the version, and what happened just before when it is the same each time. **Take it** and **Solved** work as for
   [every numbered problem](admin-alerts.md#4-numbered-problems). **Show log** opens the reports.
5. **A mail at once** goes out only for a serious one. All others are in the daily summary.
6. **The logs are deleted** after 30 days (setting). The problem stays.

## 2. Logic

| Rule | Who and when |
|:--|:--|
| Logs go by themselves when something unusual happens, are analysed, and go to the administrators for review | owner, 28 December 2026: "build a feature for tc and wc to send logs automatically when something unusual happens. also build a mechanism they're analyzed and sent for admin review" |
| A PC sends **codes**, never a line of its own log: "a second document was opened", with the seconds before the fault. A code the ERP does not know is kept as "something else" | design, 28 December 2026: what is not in the form cannot leak |
| The only text is up to 40 **technical lines** from the kernel's drivers, the window system and the browser engine's own process and graphics files. A line that could hold anything else is dropped whole, on the PC and again in the ERP | design, 28 December 2026 |
| Never sent: passwords, passkeys, tokens, keys, what was typed, names of files, titles, websites, addresses, page contents, faces, places, or who was signed in | the same, and the standing list of what a phone never sends |
| Left out as sources, because they can hold titles or addresses: a page's console, the engine's network and history files, the kernel's audit and firewall lines, product and serial lines of USB things, the network manager, sound and print services, Windows' application log | design, 28 December 2026 |
| From Personal on a thin client: only that it hung | the brief for this work, 28 December 2026 |
| Only a PC we know may send: with the key of its approval, or a thin client with its session's ticket. It works before anybody signs in. A PC that was never approved sends nothing | design, 28 December 2026 |
| Every refused sender gets the same answer, and no answer holds anything of a report | design, 28 December 2026 |
| Serious: a frozen screen, a program that ended, no start or no sign-in on 3 PCs within an hour; a failed update on 3 PCs within a day; or one PC whose screen freezes 3 times in a day | design, 28 December 2026; both numbers are settings |
| After "Solved" the same fault gets a new number that names the earlier one | as for every numbered problem |

## 3. What a report holds

`POST /api/method/erpnext_drive_integrations.fault_logs.api.report`, JSON, at most 80 KB, without a sign-in:

| Field | What |
|:--|:--|
| `report` | the report as one JSON text, at most 32 KB, see below |
| `signature` | 128 hex digits: the approval's key over three lines joined by a line feed: `pc-fault-v1`, the ERP's origin (`https://...`), the SHA-256 of `report` in hex |
| `key` | thin client only: its public key, 64 hex digits |
| `ticket` | thin client only, instead of `key` and `signature`: its session's ticket |

Inside `report`; a field that is not listed refuses it:

| Field | Form |
|:--|:--|
| `v` | 1 |
| `id` | 32 hex digits, new for each report; the same one again is answered `ok` and kept once |
| `client` | `thin` or `windows` |
| `name` | thin: its name. Windows: any word; the ERP takes the name it knows |
| `machine_key` | Windows only: 32 hex digits |
| `version` | up to 40 of `A-Z a-z 0-9 . _ -` |
| `at`, `now` | when it happened and when it is sent, `2026-12-28T15:07:00Z`, by the PC's clock. Only the difference counts, so a wrong clock does no harm |
| `kind` | `screen_frozen`, `page_hung`, `page_crashed`, `program_crashed`, `graphics_crashed`, `helper_crashed`, `out_of_memory`, `start_failed`, `sign_in_failed`, `update_failed`, `network_drops` |
| `part` | `screen`, `desk`, `editor`, `drive`, `mail`, `chat`, `documents`, `browser`, `rights`, `sign_in`, `start`, `update`, `network`, `node`, `graphics`, `program`, `unknown` |
| `mode` | `work`, `personal`, `none` |
| `again` | how often the same came once more without a report of its own, 0 to 9999 |
| `up_s` | seconds since the program started |
| `mem` | optional: `total_mb`, `free_mb`, `app_mb` |
| `log` | optional, up to 200 of `{s, e, n}`: seconds before the fault (0 to 600), the code (`fault_logs/events.json`), and a number where one belongs to it |
| `tech` | optional, up to 40 of `{s, f, t}`: seconds before, the source (`kernel`, `window`, `graphics`, `browser`), the line, up to 200 characters |

| Answer | What the PC does |
|:--|:--|
| 200 `{ok: true}` | deletes its copy |
| 400 `bad_request`, `too_big`, `too_old` (more than 7 days) | deletes it |
| 403 `not_known` | keeps it; tries again after an hour and when it is approved or signed in |
| 404 `off` | deletes it |
| 429 `too_many` | keeps it for an hour |
| 503 `not_available`, any other answer, no network | keeps it; tries after 1, 5 and 15 minutes, then each hour |

**Limits.** On the PC: the same kind and part once in 10 minutes, 6 reports an hour, 20 kept, 7 days. A fault of the reporting itself is never reported. In the ERP: 6 an hour and
30 a day for each PC, 120 calls a minute for each address. New problems: 5 a day from one PC, 20 a day from all thin clients and 20 from all Windows clients; what comes on top
waits on the PC (`too_many`), while an open problem goes on counting. A mail goes out once for each problem.

## 4. Code

- `erpnext_drive_integrations/fault_logs/`: `rules.py` (the form, what happened before), `tech.py` (technical lines; the thin client carries the same file),
  `events.json` (the codes and their words), `service.py` (who sent it, the store, the problem's text, the deletion), `api.py` (the one call), **`words.py` (every
  word an administrator reads)**, the record **PC Fault Report** (System Manager reads and deletes).
- `admin_alerts/problems.py`, `raise_fault`: the number, the count and the one mail.
- `www/pc_faults.*`: the page behind "Show log", `/pc-faults?problem=THIN-5`, for administrators.
- Windows client: `integrations/desktop-client/app/src/faults.js`; its node signs (`renewal.go`, `fault`): only the text of section 3, only for its own site, only
  when its own app asks. A new line in the client's log needs a row in `CODES` to be told apart; until then it is "something else".

| Setting (Phone App Settings) | Default | Range |
|:--|:--|:--|
| `fault_keep_days` | 30 | 7 to 90 days |
| `fault_serious_pcs` | 3 | 2 to 50 PCs |
| `fault_serious_times` | 3 | 2 to 50 times on one PC in a day |

The switch is `cloud_features.fault_logs` in the site configuration (on unless it is `false`). The deletion runs also while it is off.

## 5. Setup

1. **Migrate** the ERP: the record PC Fault Report exists, and Phone App Settings shows the three values.
2. **The site configuration** has `host_name` with `https`: the signature names it.
3. **The public proxy** passes the one call without a sign-in (`cloud-native-pc-fault` in `deployment/config/proxy/cloud-native-clients.yaml`). Without it
   everything else works, and the PCs keep their reports.
4. **Try it** on the test site with one PC of each kind: end the Desk's page process in the task manager; "Problem WINDOWS-1" stands in the alerts within a minute, and "Show log" shows
   codes only. Pull the network cable, do it again, plug it in: the second report comes. Send the call without a signature: `not_known`.

## 6. Ways around it, and what is not covered

- **A stolen PC or a program on a PC** with that PC's key can send made-up reports: codes and numbers only, 30 a day and 5 new problems, under that PC's own name.
- **A technical line** is judged by where it comes from and by its marks. A driver's line that held a plain word of a person, without any mark, would pass. None is known.
- **A PC that was never approved** cannot tell that it does not start. It asks for its approval, and that is seen.
- **A Windows client whose own program hangs for good** tells it at its next start, as "closed by itself". One that a person ends in the task manager looks the same.
- **A Windows client that never starts** cannot send: its key is in the node, which the program starts.
- **What a page did inside itself** (a second document opened) is known only where the client sees it. The Windows client does not see it yet.
