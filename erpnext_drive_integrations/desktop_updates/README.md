# Updates of the Windows client and the thin client, approved on a phone (P198)

## Purpose

An administrator approves each update on their phone, once for all computers of that product. No signing key of ours lies on a
server, on GitHub or on a computer. This module keeps the finished builds and the lists, asks for the approval in P364's way
and offers the approved list to the PCs. The PCs check everything again by themselves
([`integrations/desktop-client/update`](../../integrations/desktop-client/update/README.md)). Written with AI assistance (Claude).

## Two products, nothing shared

`products.py` is the one table of what differs. Every call names its `product`: `windows` or `thinclient`. Each has its own builds, its own list of
phones that count, its own chain and its own published list. The owner's phone is added to each separately, and an approval for one is never one
for the other: the product's name is in the first line on the phone and in the signed hash.

| | `windows` | `thinclient` |
|:--|:--|:--|
| Switched on | yes | **no**, until the owner decides that its image checks the approval; every call answers `product_off` |
| Name in the lists | the deployment's, from `config.json`; never `thinclient` | always `thinclient` |
| Package | `*.zip`, at most 1 GiB | exactly `latest.json`, at most 65,536 bytes; versions like `1.15` |
| Last day, pause, lowest good version | all | none: its reader refuses such a list, so asking for one is refused here (`field_not_possible`) |
| Published list | `updates.list` in the folder of `update_url` | `latest.list` in the folder of its update address, beside `latest.json` and `latest.json.sig` |

## The administrators' page

`/admin-updates`, for `windows` only: the first phone, the file for the setup file, a build's release file, approve, approve again, pause and its end, the three phones, the owner's lost phone, a new beginning. It calls
`overview`, `first_phones`, `add_release`, `start_release`, `start_phones`, `start_owner_phone`, `stop_owner_phone` and `restart_phones` here, and P364's status and cancel. Its texts, and what it leaves out, are in the [guide](../../docs/guides/updates-approved-on-a-phone.md), section 3.

## The way of an update

1. A build on GitHub makes the package, the setup file and `release-<version>.json`, and prints a **code**.
2. An administrator, on their own signed-in computer: `add_release`, then `start_release` with a reason. They get P364's QR code.
3. On the key phone, today's app shows the text below, asks "Change this setting?" and takes the fingerprint. **Before that the
   person compares the version and the code with the build's page on GitHub, opened there and not through the ERP.**
4. The server checks the approval as a PC does, and the list is out. The server's timer puts it where the update server
   finds it (`write_published`, below).

| The phone shows | |
|:--|:--|
| `WindowsClient 1.2.3` | product and version |
| `Code 7F3K-92QM-4T6P-XW2H` | the package's; the same on GitHub, and the same when it is approved again |
| `Channel stable` | `test` on a test site |
| `Pause: none` | or `every version`, `every version older than 1.2.0`, or both |
| `Older versions stop after 2027-01-31` | only when a last day is given |
| `List ...` | the SHA-256 of the whole list, 64 digits; it binds the rest and need not be compared |

An approval counts for 60 days. Approve the same version again before; the code stays.

## Which phones count

- **The owner's phone counts from the start:** the owner chooses "Use my phone" on the page (`first_phones`). The answer goes into
  `config.json` as `trusted_phones`, so it reaches the PCs with the setup file. It can be made again until an update is approved.
- **Three roles** (owner, 27 December 2026): `owner` signs updates and alone changes the list; `admin`, one, signs updates; `helper`, the second administrator, signs no update. Every PC checks that itself.
- **The administrator** counts after the owner approved `start_phones(add=...)`, and takes the place of the one before in the same step; `helper=...` puts in the second one. A new key phone of the same person is a new
  phone too. A test site has the owner alone (`test_site`); a real one gets no update approved without `admin` (`admin_needed`), only a pause.
- **The administrator's place is never empty again** (`admin_needed`; every PC refuses such a list): a lost phone goes when another administrator is added. The second one's goes with `start_phones(remove=<its code>)`. The PCs read that with their next check. If the update that is out was approved on that phone, `overview` says `phone_removed`: approve it
  again on another.
- **The owner's phone** is never removed, only replaced: by the owner while it works (`start_phones(owner=1)`, when the ownership is passed on), else by `admin` and `helper` together (below).
- **The person counts too, not only the phone.** Someone who is no longer an administrator, is disabled or is paused can neither start nor approve,
  also while their phone is still in the list. `overview` says for each phone whose it is and whether that person can act now (`administrator`:
  true, false, or null while the sign-in service does not answer). The daily job tells the administrators of each phone with false
  (texts in the guide), so that the owner changes the list.
- **Different people:** when somebody is put on the list, everybody on it needs an active employee record, the owner too (`person_unknown`), and nobody may share one (`person_same`). Checked again when the two help.
- **A test site has its own channel, `test`.** Every record carries its channel, and a site reads, signs and publishes only its own. So a copy of the real database shows none of the real lists there, and no real PC takes
  a list signed there.
- An owner who is not an administrator approves no updates; they may make themselves one first.
- **The owner is told** by mail and by `news` of each phone that can or can no longer approve updates. The Desk shows `news` and calls `seen` when it was read.

### When the owner's phone is lost

`start_owner_phone` by `admin` and by `helper`, each on their own computer and phone, in any order, within 3 days. The list with the owner's present key phone counts 24 hours after the later signature. Until then the old list holds
and nobody changes it (`recovery_waiting`). `stop_owner_phone` by any one of the three phones on the old list stops it within that time. Each PC counts 24 hours from its own first reading as well; after those, the first file without a stop makes the change final there. The published chain carries both signatures, and the stop, so every PC decides by itself.

### When the two cannot help either

1. The owner, an administrator too, has a new key phone, and calls `restart_phones` on their own computer. It is refused with `phones_exist` while the owner's phone on the list works, and with `recovery_possible` while
   `admin` and `helper` can act. A paused one cannot act; if the pause is to end anyway, lift it first and spare the visits.
2. The owner approves it on the new phone. The list begins again with that phone only; its serial is higher than any before. The old lists stay in the
   records. From then on `published` and `overview` have no update that is out; the file on the update server stays as it is until the next approval.
3. On a real site the owner adds an administrator now: no update is approved without one. The new `trusted_phones` (the answer of step 1, later `config` of `overview`) goes into `config.json`. Build a **higher version** and approve it. A build
   made for the old phones is refused (`release_phones`). A pause and the lowest good version live on.
4. **The visit:** start the new setup file on each PC, as its own Windows user. It installs over the old version, and what the app has kept stays. From
   then on that PC trusts the new list and gets its updates by itself again.

**No PC takes the new list by itself**, and none can be made to: it refuses with `approval_unknown` or `chain_broken` and goes on with the version it has. It never
stops because of that, except for a last day it had read already. If the new version does not come up on a PC, the old one comes back, and the new phones stay.

## Calls (`api.py`)

| Call | Who | What |
|:--|:--|:--|
| `overview(product)` | an administrator's computer | builds, what is out, the phones' codes, the PCs' last checks |
| `first_phones(product, name)` | the owner's computer | the first list. `name` is `product` in `config.json`; without it `desktop_updates_product`, or the shown name without spaces |
| `restart_phones(product, reason)` | the owner's computer | a new beginning, only when the owner's phone is lost and the two cannot help |
| `add_release(product, release)` | an administrator's computer | the text of a release file |
| `start_release(product, version, reason, paused, false_alarm, too_old_after, paused_below)` | the same, whose phone counts | asks for an approval |
| `start_phones(product, reason, add, remove, helper, owner)` | the owner's phone on the list | asks for another list of phones; one change in one call |
| `start_owner_phone(product, reason)` | `admin` and `helper`, each once | the owner's new phone |
| `stop_owner_phone(product, reason)` | any one phone on the list | stops that within 24 hours |
| `news()`, `seen(id)` | the owner; of a stop also `admin` and `helper` | the notices not read yet: `{ok, news: [{id, event, text}]}`; ends one |
| `published(product)` | an administrator's computer | the list, exactly as the PCs read it; 404 while there is none. No guest call: it names the approver |
| `pc_told(machine_key, version, last_good, reason)` | the Desk on a Windows PC | how its updater is doing |

Status and "Cancel" on the computer, the screen and "Not me" on the phone are P364's own calls.

**Refusal codes:** `release_invalid`, `release_trial`, `release_channel`, `person_unknown`, `person_same`, `release_exists`, `release_unknown`, `release_older`, `release_phones` (the
build trusts phones that are not known here), `pause_invalid`, `day_invalid`, `product_invalid`, `product_unknown`,
`product_off`, `field_not_possible`, `phones_invalid`, `phones_exist`,
`phones_missing`, `phone_not_trusted`, `person_invalid`, `approval_other`, `nothing_to_change`, `owner_only`, `admin_paused`,
`test_site`, `admin_needed`, `recovery_waiting`, `recovery_possible`, `recovery_not_possible`, `recovery_second`, `recovery_over`, `owner_phone_counts`, and those of P364.

**The end of a pause without a newer version** (`false_alarm`) frees the paused version only: `paused_below` stays as it was, and asking for another one in the same call is refused.

## From the ERP to the update server

No call gives the list to a guest. The server writes it itself, by a timer (every 5 minutes is enough):

    bench --site <site> execute erpnext_drive_integrations.desktop_updates.service.write_published

It puts `windows/updates.list` (and `thinclient/latest.list`, once that product is on) into the folder that `desktop_updates_folder` in the site config
names: a whole path, already there, and writable for the ERP only. The update server serves that folder, or a copy of it. Each file is written beside the
old one, flushed and exchanged in one step, and only when it changed; nothing is ever taken away. **Off while the setting is missing.** It answers `off`, or for each product
`written`, `the same` or `nothing approved`. Put the package there before the approval: this step does not carry packages.

## What the public can read in a list

The PCs check what the phone signed, so exactly that lies on the update server, for every update and every change of phones:

- **The reason is always "Approval of updates".** What the administrator typed stays in `Desktop Update List` and the Activity Log.
- **The approver's sign-in name, until the phone app is changed.** Today's app puts it into the signed document (`user`). The server also reads the SHA-256 of the phone's public key there (DER SubjectPublicKeyInfo, 64 small
  hex digits): only for `admin_setting_set` with the page `desktop_updates`, and only the mark of the very key that verified the signature (`presence.require_signed_decision`). Every other call needs the name. The page and the
  records show the person either way. The PCs ask only that `user` is not empty. Lists approved before keep the name for good.
- Also there: times, the computer change's one-time ID, and the phones' public keys. None gives a right.

## When the ERP is in wrong hands

Whoever has taken over this server can show the administrator anything on the computer, and choose what the phone is given.

**Still protected:** they cannot sign, so no PC takes a list that no trusted phone signed. The text on the phone is what is signed, and
the PC takes nothing but the list with exactly this text: a foreign package has another code. Old approvals do not work for another list, an older
version is refused, and an approval ends after 60 days.

**Protected only by the person:** the label, the reason and "now" on the phone come from the server and may lie. The version line is
what a foreign list calls itself. Only the **code** cannot lie, and only when it is compared with GitHub's own page.

**Not protected:**
- **A new phone, when the owner approves it.** The app does not show a phone's code anywhere else, so the person has nothing to compare it with. A server in wrong hands can
  put its own key into a change that looks as expected; once approved, that key signs every later update. Approve a phone only when you asked for
  it yourself; ask the other person in person. The notice to the owner comes from the same server, so it can be left out.
- **An approval given without comparing the code.**
- The server can hold back updates, pauses and removals, and say that all PCs are well. An approval's 60 days are the limit of that for updates;
  a PC keeps running the version it has.
- What the Desk itself shows in the window is the ERP's anyway.
- **A stop that this server holds back:** no PC can know of it.
- A build that is already bad on GitHub: the code matches it.

## Which PCs get no updates

The Desk on a PC tells once an hour when its updater last looked (`Windows Client`, fields `update_...`). The daily job alerts the administrators
of a PC in use without a good check for `windows_update_alert_days` (Phone App Settings, 7; 3 to 30; the administrators'). A day counts
as "in use" when the Desk was open and there was no newer check, and there must be two, so a PC back from a holiday raises nothing.
A PC that never had a good check counts from its approval. Not told: a PC whose Desk no longer opens, and one that lies.

## Contents

`products.py` (what differs between the two), `rules.py` (lists, texts, the check; no Frappe), `service.py` (builds, approvals), `pcs.py` (the PCs), `api.py`;
the DocTypes `Desktop Release` and `Desktop Update List` lie in `cloud_integrations`.

## Requirements

The ERP add-on with `custom_hr`: key phones, P364's changes started on a computer, the settings and the alerts. No other package.

## Reuse

For another product add one line to `products.py`, the same word to the `product` field of both DocTypes, and a reader that passes every case of
`integrations/desktop-client/update/internal/wcu/testdata/list-roles.json`. **The thin client's reader does not yet:** it knows the older list without roles (`list-v2.json`), so it must learn them before
that product is switched on.

## Configuration

`windows_update_alert_days` (7; 3 to 30), `update_approval_remind_days` (15; 7 to 30) and `windows_client_name` (ERP Desktop; up to 60 characters), all the administrators'. `desktop_updates_folder` (none: off) and `desktop_updates_product` (none: made of `windows_client_name`) in the site config, the operator's. `cloud_test_copy` or `onboarding_test_copy` there, or `CLOUD_DEPLOYMENT_TIER=test` on the server, makes it a test site. `trusted_phones`, made by `first_phones`, goes into each product's own settings.

## Tests

`tests/test_desktop_updates.py`, `tests/test_desktop_updates_service.py`, `tests/test_desktop_updates_page.py` (needs Node), and Go's `approval_test.go` and `vectors_test.go`, which read the same example files.
`tests/desktop_update_vectors.py` writes the examples for every reader.

## Licenses

AGPL-3.0-or-later, as the repository. Nothing was copied from another project.
