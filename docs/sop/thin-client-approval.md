# Approving a thin client

**Status:** draft, applies when built (P234): the ERP's call and the approval service are built and tried on the test
site; the phone app's "Approve this thin client" screen waits for the app (see the guide) · **Owner of this SOP:**
admin · **Last reviewed:** 13 December 2026

## Purpose

A thin client that is not on the private network yet (a new PC, a stick moved to another PC, or one whose 30 days
ran out) shows "This stick needs an administrator's approval", a code, and a QR code. Until someone approves it, it
cannot reach the Desk. Approving lets that one device into the private network as a thin client, so a person must
check that the device is expected before approving. An approval nobody checked lets an unknown PC in.

There are two ways to approve, and both end the same way (the device gets the tag `tag:thinclient`):

- **From the phone app** (P234): a person with the role "Approves Thin Clients" scans the QR code on the thin
  client's screen in the app, checks the name the app shows, and approves with the phone key (the fingerprint, as
  for every signed decision). Nobody needs the control server.
- **With the typed code** (P194, as before): the administrator runs one command on the control server's host.

## Who

- **The admin** gives and takes away the role "Approves Thin Clients" (Desk, the person's User record, Roles), and
  sets the two limits (Phone App Settings, "Thin clients approved from the phone").
- **A person with the role** approves from the phone. The role is given only to people who set up or move office PCs
  (for example the IT person at a branch); it gives nothing else.
- **The operator** installs the approval service, rotates its token and key, and keeps the typed-code command.
- **The administrator** (the control server's admin) uses the typed code when the phone path is not available.

## When

- A thin client shows the approval screen: a new PC set up from a stick, a stick moved to another PC, a thin client
  whose time on the private network ran out.
- The role: when a person starts or stops setting up thin clients.
- The service's token and key: at set-up, when someone who held them leaves, after any suspected exposure, and every
  year.

## Steps

### A. From the phone app

1. At the thin client, read the name on its screen (`thinclient-` and six letters and digits, `-weak` at the end on a
   PC without enough hardware IDs). Make sure it is the PC you are setting up or moving.
2. In the app, open **Approve this thin client** and scan the QR code on the screen. The QR code changes every
   minute; scan the one on the screen now, not a photo.
3. The app shows the thin client's name. **Check it is the same name as on the screen.** If it is not, stop: do not
   approve (see "When it goes wrong").
4. Approve, and confirm with the fingerprint. The app shows "Approved" with the date the approval runs out (30 days
   by default). The thin client joins within a few seconds and opens the Desk.
5. If the stick was moved from another PC: tell the administrator, who deletes the stick's old node (the same name,
   the older "last seen") on the Desk's Devices page or on the control server.

### B. With the typed code (the administrator)

1. Check the move or the new PC is expected, as in A1.
2. On the control server's host, run `integrations/headscale/approve-thinclient.sh 'CODE'` (copied to the host;
   spaces in the code do not matter). It registers the request and tags it `tag:thinclient`.
3. Delete a moved stick's old node, as in A5 (SOP [thin-client image](thin-client-image.md), steps 8 and 9).

### C. Setting up the phone path (operator, once per site)

1. **The service's Headscale user:** `docker exec <headscale container> headscale users create thinclient-approvals`.
   It owns no device and the access policy gives it no rights; an approved device is owned by `tagged-devices` once
   tagged.
2. **The service's files:** copy `integrations/headscale/thinclient_approval.py` to `/opt/headscale/`, and
   `integrations/headscale/systemd/headscale-thinclient-approval.service` to `/etc/systemd/system/`.
3. **The Headscale key, written straight into a root-only file, never shown:**
   `install -d -m 700 /etc/headscale-thinclient-approval`, then
   `umask 077; docker exec <container> headscale apikeys create --expiration 365d | tail -n 1 | tr -d '\r\n' >
   /etc/headscale-thinclient-approval/headscale-api-key`. Record the key's prefix (`headscale apikeys list`) and its
   expiry in the private companion; never the key.
4. **The ERP's token:** make one on the host (`python3 -c 'import secrets; print(secrets.token_urlsafe(32))'` into a
   root-only file), write its SHA-256 (hex) into `/etc/headscale-thinclient-approval/erp-token-sha256`, put the token
   in the ERP's site config through the deployment profile (`cloud_thinclient_approval`: `url`, `token`; see the
   private-network README), then delete the host's copy. The service keeps only the SHA-256.
5. **The settings** (no secret): `/etc/headscale-thinclient-approval.env` with `APPROVAL_BIND` (the host's
   private-network address), `APPROVAL_ALLOW_FROM` (the ERP's addresses as the host sees them: the ERP container's
   network addresses on the same host, or its private-network address), `HEADSCALE_URL`, and the others in the
   Headscale README if they differ from their defaults.
6. **The firewall drop-in:** `/etc/systemd/system/headscale-thinclient-approval.service.d/allow.conf` with
   `[Service]` and `IPAddressAllow=` the ERP's addresses, the host's address that Headscale listens on, and, when
   Headscale runs in Docker with a published port, the Headscale container's own addresses (`docker inspect`): Docker
   forwards the host address to the container's address, and without it the service answers
   `headscale_unreachable`.
7. `systemctl daemon-reload; systemctl enable --now headscale-thinclient-approval.service`; check
   `journalctl -u headscale-thinclient-approval` says "listening on ... for N address(es)".
8. **Try it** with a thin client waiting (or a stand-in, as in the pull request's live test): approve from the
   phone, and once with the typed code.

### D. Rotating the token or the key (operator)

1. Token: make a new one (C4), write its SHA-256, change the ERP's site config through the profile, restart the
   service. The old token stops working at once.
2. Key: make a new one (C3), restart the service, then `headscale apikeys expire --prefix <old prefix>`.

## Checks

- The name in the app is the name on the thin client's screen, and the device is expected.
- After an approval: the thin client shows the Desk; on the Devices page (or `headscale nodes list`) the device is
  tagged `tag:thinclient`, owned by `tagged-devices`, with an expiry.
- After the set-up: `/healthz` answers from the ERP's container and nothing answers from elsewhere; the service's
  files under `/etc/headscale-thinclient-approval/` are root-only.

## Record

- Every approval from the phone, and every refused attempt, is in the ERP's **Activity Log** (subject "Thin client
  approval: approved: <name>" or "Thin client approval: <refusal code>: <name>", the person and the time); approvals
  also reach the admin inbox. Kept as the Activity Log is kept.
- The service logs each approval and refusal to the host's journal (device number and name, never the code, the key
  or the token).
- A moved stick: record the move with the device record (SOP [thin-client image](thin-client-image.md)).
- The role holders: the admin records who holds "Approves Thin Clients" in the private companion when it changes.

## When it goes wrong

- **A code nobody expected** (a thin client nobody set up or moved, a QR code sent by message or mail, someone asking
  you to "just approve" over the phone): do not approve it. Tell the admin. Treat it as a lost or stolen stick: the
  admin checks the Devices page for the name, removes its node if it was already approved, and records it as an
  incident.
- **The name in the app differs from the name on the screen:** do not approve. Tell the admin; the QR code may have
  been swapped.
- **The app says**:
  - `not_allowed`: you do not hold the role; ask the admin.
  - `code_expired` ("This code was shown more than N minutes ago"): scan the QR code on the screen again (it changes every
    minute). `code_time_wrong`: the thin client's or the phone's clock is wrong; tell the admin.
  - `not_a_thin_client`: the QR code is not a thin client's, or the control server found another kind of device
    behind the code; nothing was approved.
  - `unknown_code`: the thin client is no longer waiting with that code (it restarted, or it was approved already);
    look at its screen again.
  - `key_mismatch`: another device answered to the code; the service removed it and approved nothing. Tell the admin
    at once (incident).
  - `daily_limit`: the site's approvals for today are used up (`thinclient_approvals_per_day`); use the typed code,
    or ask the admin to raise the limit if the day really needs more.
  - `busy`: someone else's approval is being carried out at this moment; try again.
  - `not_available` or `approval_service_error`: the phone path is not set up or the service is down; use the typed
    code and tell the operator.
  - a signature refusal (`signature_needed`, `signature_mismatch`, `decision_too_old`, ...): open the screen again and
    scan again; see the sign-in guide.
- **The token or key may have been exposed:** rotate both (D) and check the journal and the Activity Log for
  approvals nobody made.

## Private companion

The host and its addresses, the ERP's addresses in the allowlist, the key's prefix and expiry, and who holds the role
are in the private operations repository.
