# Identical files in Drive: how much space they take (P397)

**State:** built and tested on generated files, and run once on the test server (read only, 1.2 seconds); not installed
anywhere, nothing released.

## 1. What it is for, and who uses it

People keep copies of the same file in Drive, and each copy takes its space again. Once a month the server counts how
much that is. The **administrators** hear of it only when it is worth acting. The **operator** installs the count.

It is only a count. **Nothing is linked, moved, changed or deleted, and everybody keeps their own file.**

*Why only a count (27 December 2026):* on the test server 1,280 files took 589 MB, and all identical copies together less
than 1 MB. Building something against that would cost more than it brings. Production has not been measured; its first
count comes with the release.

## 2. Setting it up from scratch

On the server that holds Drive's store, as root, from a checkout of `main`; the alert sender comes first
(`erpnext_drive_integrations/admin_alerts/README.md`, "Installing the sender"):

1. Copy `integrations/monitoring/drive_duplicates.py` and `job_probe.py` to `/opt/cloud-monitoring/`.
2. Write `/etc/cloud-monitoring/drive-duplicates.json`: `{"store": "<folder>"}`, the folder on the server that Drive's
   container has as `/var/lib/ocis`. It must hold `storage/users/spaces`, and not lie under `/home`.
3. Copy the four `cloud-drive-duplicates*` unit files to `/etc/systemd/system/`, then `systemctl daemon-reload`.
4. Run the first count by hand: `systemctl start cloud-drive-duplicates.service`. `journalctl -u cloud-drive-duplicates` shows one
   line with the totals. Without this step the daily report says that no count was made.
5. `systemctl enable --now cloud-drive-duplicates.timer cloud-drive-duplicates-monitor.timer`.

**Check at the end:** `systemctl start cloud-drive-duplicates-monitor.service` ends well, and neither alert is open.

## 3. The workflow

1. **On the first of the month at 04:00** the count reads Drive's store, behind everything else the server has to do.
2. **Every day at 08:00** the last finished count is compared with the limit. At 10 GB or more one alert opens in the
   administrators' inbox; it closes by itself when a later count is below.
3. **The count failed, was cut off or is overdue** (no finished count for 35 days): a second alert. It closes when a
   count finishes.

**When the alert opens:** look at the four totals in it. One large file that was shared as copies can be put right by
asking people to share a link instead. If the space keeps growing, take the next step below to the owner.

**The next step after the alert (not built, the owner decides):** storage that keeps identical content once while
everybody still has their own file. A person who deletes their file then takes nothing from the others, and a person who
changes theirs changes only their own. Links between files inside Drive's store are not a way: Drive does not know of
them, and what happens to one file could then happen to another.

## 4. The rules (logic)

- **Count, tell at 10 GB, and build nothing before that** (owner's "build", 27 December 2026).
- **Identical means the same bytes:** the same size and the same SHA-256. Names, dates and owners do not matter.
- **What counts:** the bytes of every file, its earlier versions and what lies in the trash, because all of them take
  space. Of several identical files one is the original and the others are extra copies. Empty files take no space and are
  no copies.
- **Never a wrong total:** a count that reaches its time limit, is cut off or cannot read something gives no total. The
  last finished one stays. A file that goes away or changes during the count is left out.
- **Nothing private leaves the job:** no names, paths, persons or fingerprints; only the totals and a code.
- **A wrong setting** is told by the second alert, and the default limit holds until it is right.

## 5. In the code

| Part | Where |
|:--|:--|
| The count and both checks | `integrations/monitoring/drive_duplicates.py` (`count`, `fresh`, `check`) |
| Units | `integrations/monitoring/cloud-drive-duplicates.*` (monthly), `cloud-drive-duplicates-monitor.*` (daily) |
| Reports | `/var/lib/cloud-drive-duplicates/last-run.json`, `last-success.json` (root only) |
| Tests | `tests/test_drive_duplicates.py` |

**Settings** (`/etc/cloud-monitoring/drive-duplicates.json`, operator):

| Setting | Default | Range |
|:--|:--|:--|
| `limit_gb` | 10 | 1 to 1000 |
| `hours` | 4 | 1 to 12 |
| `store` | none | the store's folder on the server |

**Alerts** (both warnings, in the inbox and the daily summary):

| Key | Opens when |
|:--|:--|
| `drive-duplicates` | identical extra copies take `limit_gb` or more |
| `drive-duplicates-run` | the last count did not finish, there is none, it is older than 35 days, or a setting is wrong |

**Why there is no total:** `store_missing` (the folder does not hold Drive's store), `time_limit` (stopped after `hours`),
`cut_off` (the server or the job was stopped), `config_missing`, `setting_…` (that setting is wrong), `failed_…` (anything else,
with the kind of error).

## 6. Does the mail server keep the same attachment once?

**The same mail: yes. The same attachment in different mails: no.** Read in the source of the version we run (Stalwart
1.3.2); not tried on a running mail server, and not measured.

- **A mail is kept whole,** under a fingerprint (BLAKE3) of all its bytes (`crates/types/src/blob_hash.rs`). Before storing, the
  server asks whether that fingerprint is there already, and then stores nothing again
  (`crates/common/src/storage/blob.rs`, `hold_blob`).
- **One mail to ten colleagues** is therefore kept once: all ten mailboxes point to the bytes that lay in the queue
  (`crates/email/src/message/delivery.rs`). A mailbox with encryption at rest switched on gets its own copy.
- **The same attachment in another mail** (forwarded, or sent again) is kept again, because the whole mail differs. The
  sender's own copy under "Sent" is kept again too when its header lines differ from the delivered mail's.
- **What helps:** sending a link to the file in Drive instead of the file.

## 7. SOPs and related guides

- SOP: [alerts and daily checks](../sop/admin-alerts-and-daily-checks.md).
- Guides: [monitoring and alerts](operations-monitoring-and-alerts.md), [the archive for old files](file-archive.md).

AI-assisted by Claude Code.
