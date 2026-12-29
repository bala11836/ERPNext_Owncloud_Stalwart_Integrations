# The admin's alert inbox

## 1. What it is for, and who uses it

Every check on every server (sites reachable, backups, restore drills, drift, editor saves, upstream advisories,
reboots, the network) reports to **one inbox in the ERP**: one record per problem, critical ones mailed at once,
and a daily summary. The admin (by default the System Manager role) reads it and acts.

## 2. Setting it up from scratch

1. **On every server that runs a check, before installing the check units** (the units name the sender and its
   group), as root from a checkout of `main`:
   - make the `cloud-alerts` group;
   - install `tools/send_alert.py` and `tools/host_check.py` in `/opt/cloud-alerts/`.
2. **To make a server report:**
   1. write a token straight to `/etc/cloud-alerts/token` (0640 root:cloud-alerts) and never show it;
   2. put its SHA-256 into the ERP site config `cloud_alerts.sources` under the server's source name;
   3. copy `deployment/cloud-alerts.example.json` to `/etc/cloud-alerts/config.json` and set source, host, the
      private address and the ERP address.
3. **ERP site config** (private), `cloud_alerts`: `sources`, `role` (default System Manager), `links` (the admin
   tools panel) and `mail` (default true).
4. **Route:** servers reach the report method over the private network only
   (`deployment/config/proxy/cloud-alert-report.yaml`).
5. **Check at the end:** `send_alert.py send --key test --severity info --title "Sender test"` answers 0 and shows
   on `/admin-alerts`; the same with `--resolved` resolves it.

## 3. The workflow

1. A check runs in its systemd unit through the sender (`send_alert.py run --if-configured --key KEY ... --
   <the check>`). The check's own output and exit code are unchanged.
2. **A failure opens or updates one record** (`source:key`). A repeat counts on the same record; a pass resolves
   it; a new failure reopens it as unread.
3. **Mail:**
   - at once for a critical alert when it opens, reopens or turns critical, and when it resolves;
   - at most once an hour per alert for a check that keeps flapping;
   - a "resolved" mail only if the opening was mailed;
   - one summary a day while anything is open.
4. The admin sees open alerts in the Desk's Inbox ("needs my decision") and on `/admin-alerts`, with the links to
   the admin tools.
5. **The ERP itself is down:** the sender mails a critical alert directly through the host-check mail sender.

**Exceptions:**
- **A server without `/etc/cloud-alerts/config.json`:** the sender steps aside and the check runs as before.
- **Units that run as a dynamic user** (HTTPS probe, upstream watch) can't read the root-only mail password, so
  when the inbox is down they write one journal line. Giving them the fallback is the owner's choice per server.

**Daily checks the admin walks through:** the SOP
[admin-alerts-and-daily-checks.md](../sop/admin-alerts-and-daily-checks.md).

## 4. Numbered problems

A fault that should never happen gets a number of its own application: HELP-4, DRIVE-12 (owner, 27 December 2026: "a prefix
indicating glitches to a function or app or a program are numbered in a unique series").

**Workflow**

1. **A fault happens.** The person reads: "Something went wrong. We reported it as problem HELP-4. You do not need to do anything."
2. **Every administrator** sees it in the Desk's Inbox and on `/admin-alerts`: "Problem HELP-4: Meena could not help Ravi." with
   **Take it**. The first has it; the others read "MD is working on problem HELP-4."
3. **Nobody took it within an hour** (setting): it comes first and unread again, once: "Nobody has taken problem HELP-4 yet."
4. **Solved:** who has it writes one line on the cause. The person who got the number is told: "Problem HELP-4 is solved."

**Logic**

| Rule | Who and when |
|:--|:--|
| One series for each application: DRIVE, MAIL, CHAT, HELP, DESK, ERP, WINDOWS, THIN, SIGNIN, PHONE. Never P or PP, our work lists | owner, 27 December 2026 |
| A number is never used twice, also with two reports at the same moment or after the alert is deleted | owner, 27 December 2026 |
| The same fault (application, what failed, error code) counts on its open number; a file not saved also whoever meets it, and the line names the first person. A fault between two persons, a helper and who asked, has a number for each pair, so "solved" goes only to the helper it concerned. After "Solved" it gets a new number that names the earlier one | owner, 27 December 2026; the pair: review of the same day |
| Kept: application, what failed, error code, persons, times. Never a file name, a mail text, a reason or screen content | owner, 27 December 2026 |
| The first to press Take it has it, and may give it back; the time until the reminder then starts anew | owner; the new start is the agent's design, 27 December 2026 |
| Who is no administrator any more does not keep a problem: it goes back to all | agent design, 27 December 2026 |
| Two sources so far: a helper refused although the request was open and shown to them and they may help ([support help](support-help.md)), and a file not saved to Drive after three tries. Every other check keeps its alert without a number | owner, 27 December 2026 |
| A third source: the faults that thin clients and Windows clients report by themselves, as THIN and WINDOWS. No person belongs to them, the text follows the reports, and only a serious one is mailed at once ([fault reports](fault-logs.md)) | owner, 28 December 2026 |
| A report that fails gives no number: the person reads the text of before | owner, 27 December 2026 |
| A problem is a warning: it is in the daily summary mail, no mail at once. The phone app leaves administrators' alerts out | as for every other warning |

**Code:** `admin_alerts/problems.py`. `raise_problem` (our own modules), `raise_fault` (PCs' faults), `report` (the Desk), `take`, `give_back`, `solve` (administrators), all POST;
`remind` runs every 5 minutes.

| Call | Refusal codes |
|:--|:--|
| `report(kind, code)`: `kind` is `drive_not_saved`; an unknown `code` is kept as `other`; answers `problem`, the number | `not_signed_in`, `bad_request`, `too_many` (5 an hour for each person, fixed in code), `not_available` |
| `take(problem)` | `not_allowed`, `not_known`, `solved`, `taken_by_other` (with `text`) |
| `give_back(problem)` | the same without `taken_by_other`, and `not_yours` |
| `solve(problem, cause)`: one line, up to 140 characters | the same as `give_back`, and `cause_missing`, `cause_too_long` |

**Setting:** `problem_remind_minutes` (Phone App Settings), default 60, 10 to 1440 minutes, the administrators'.

**Ways around it, and what closes them:** somebody floods the inbox (fixed kinds, a limit for each person, one open number for each fault, one report of a helper for each request);
somebody asks about a request they were never shown (they get no number and learn nothing); a false number (it is in the answer only when it was written).

## 5. The rules

- **The admin receives the alerts and sees them on the Desk** (owner, 26 November 2026: alerts nobody watches are
  no alerts; decision "The admin receives the alerts", P72, P53).
- **One alert inbox for the admin, one record per problem, one sender with a token per server** (decision "One
  alert inbox for the admin", P72). Who is admin comes from site config, because ERP roles are not mapped from
  sign-in groups.
- **Every check reports to the inbox** (decision "Every check reports to the alert inbox", P72 stage 2). Drift
  (exit 2) is a warning; an upstream "upgrade now" (exit 2) is critical.
- **Alerts move into the Inbox, the Desk's home;** there is no Alerts entry in the top bar (owner, 29 November
  2026; decision "One Inbox is the home"). ~~An Alerts entry on the Desk with the unread count~~ (P72, 26 November
  2026).
- **After a reboot every container that ran before must run again; the admin is mailed** (owner, 26 November 2026;
  P57).
- **Every server checks that it still reaches the internet**, and mails once on loss and once on return; it repairs
  nothing (owner, 30 November 2026: "yes, go"; P128).
- **The token travels in `X-Alert-Token`,** because Frappe refuses an unknown two-part `Authorization` header before
  a guest method runs.

## 6. In the code

| Part | Where |
|:--|:--|
| Inbox, report method, mail, daily summary | `erpnext_drive_integrations/admin_alerts/` (`api.report`, daily `api.daily_digest`), doctype **System Alert** |
| Page | `erpnext_drive_integrations/www/admin_alerts.py`, `.html` |
| Sender | `tools/send_alert.py` (`send`, `run`) |
| Wired checks | `tools/render_host_checks.py`, `integrations/monitoring/*.service`, `deployment/drift-check.service.example`, `deployment/upstream-watch.service.example`, `integrations/onlyoffice/editor-safety.service.example`, `integrations/headscale/systemd/headscale-duplicate-nodes.service` (P227) |
| Tests | `tests/admin_alerts/`, `tests/test_send_alert.py` |
| Upstream register | PROXY-7 |

**Report method** (POST, guest, 240 a minute, token in `X-Alert-Token`):

| Field | Rule |
|:--|:--|
| `source` | one entry of `cloud_alerts.sources` |
| `key` | `a-z 0-9 . _ : -`, up to 80 |
| `severity` | `critical`, `warning` or `info` |
| `title` | up to 140 |
| `detail` | optional, up to 2000 |
| `host` | optional, up to 64 |
| `link` | optional https or http address, or a path from `/`, up to 300 |
| `state` | `open` (default) or `resolved` |

Anything else is refused, and control characters are removed.

**Check keys:** `boot-check`, `restart-watch`, `https-probe`, `backup` (critical), `restore-drill` (warning),
`drift`, `editor-safety`, `upstream-watch`; also the office editor check (P80), the upstream copies job (P124)
and identical files in Drive (P397: `drive-duplicates`, `drive-duplicates-run`).

**Settings** (`cloud_alerts`, private):

| Setting | Default |
|:--|:--|
| `role` | System Manager |
| `mail` | true |
| `links` | none |
| `cloud_features.admin_alerts` | on |
| Repeat mail per alert | at most once an hour (fixed in code) |

## 7. SOPs and related guides

- SOPs: [admin-alerts-and-daily-checks.md](../sop/admin-alerts-and-daily-checks.md) (with "Network lost on a
  server"; a certificate is renewed at 21 days, owner, 1 December 2026),
  [host-checks-install.md](../sop/host-checks-install.md) (installing the sender on a server),
  [planned-reboot.md](../sop/planned-reboot.md).
- Guides: [team-tasks-and-inbox.md](team-tasks-and-inbox.md), [office-editor.md](office-editor.md).
- Work items: P53, P57, P72, P128.
