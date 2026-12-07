# SOP: The private network's control server lost or damaged (P201)

Written with AI assistance (Claude). Owner, 7 December 2026: the control server (Headscale) is backed up, probed and
in the drift check before anything that depends on it goes out.

**Purpose:** bring the private network's control server back after its data is lost, damaged or wrongly changed,
or after its host is rebuilt. Its data volume holds every enrolled device, its address and key, the one-time keys, the
users, and the server's own private key. Without it, every device must join again.

**Who:** the operator (an administrator with access to the production host). The owner decides between a restore and
enrolling every device again when no usable backup exists.

**When:** the outside probe reports the server down for more than a few minutes and a restart does not bring it back;
the restore drill reports its database damaged or missing; the host or its disk is lost; the database was changed by
mistake.

## What is kept where

- **The data volume** (`headscale-prod_headscale-data`): the database `db.sqlite`, the server's private key
  `noise_private.key`, and the sign-in client's key file `oidc-client-secret`. Backed up every night by the backup
  job's stop-and-copy step: the container is stopped for a few seconds, the volume copied, the container started
  again. Devices keep their existing connections while it is stopped; only new joins and changes wait.
- **The host folder** (`/opt/headscale`): `config.yaml`, `policy.hujson`, `compose.yml`, the profile and
  `rendered-from.json` (the commit it was rendered from). Backed up with the host paths. It can also be rendered again
  from the repository and the private profile (`integrations/headscale/render.py`).
- **Made by hand, not in any backup:** the DNS record of the server's name, and the sign-in provider, application and
  group in the sign-in service (register AUTHENTIK-17). The sign-in service has its own backup.

## Restore from the backup (the normal case)

1. Stop the stack: `docker compose -p headscale-prod down` (the volume stays).
2. Restore the latest backup's copy of the volume and the host folder from the backup store to a scratch folder
   (see [full restore](full-restore.md) for the restore command and the keys it needs). The volume is under
   `staging/stopped/headscale/var/lib/docker/volumes/headscale-prod_headscale-data/_data/`.
3. Check the database before using it: `sqlite3 db.sqlite 'PRAGMA integrity_check'` answers `ok` (the restore drill
   runs the same check every week).
4. Copy the three files into the volume (owner root, mode 600) and the host folder back to `/opt/headscale`.
5. Start the stack with its bind address (`HEADSCALE_BIND=<address> docker compose -p headscale-prod up -d`). Check
   the health address answers, then the probe's next run is green.
6. Check from an administrator's device that devices are listed and online. Devices that joined after the backup's
   night are missing: they show the approval code on their next start, and an administrator approves them
   (the admin page for devices, or `approve-thinclient.sh CODE` on the host).

Record the restore (time, backup date used, devices re-approved) in the private records.

## No usable backup: enrol every device again

Only on the owner's decision. Everything a device had is gone: its address, its key and its approval.
1. Render and start a fresh server from the repository and the private profile (the guide's production steps).
   The server gets a new private key, so every device must log in again.
2. Thin clients: each shows the approval code at its next start; an administrator approves each one.
3. Phones: the app's node joins again with a new one-time key from the business system.
4. Administrators' own devices: sign in again through the sign-in service.

## What goes wrong

- **The restored database fails its integrity check:** take the previous night's backup and check again.
- **The probe still fails after a restore:** check the proxy route (`cloud-headscale.yaml`) and its certificate (see
  [certificate expiry](certificate-expiry.md)); the server itself answers on its bind address.
- **The sign-in no longer works:** the key file in the volume does not match the sign-in client; copy it again from
  the sign-in service (or make a new key there and put it in the volume), then restart the container.

## Related

- Guide: [The private network](../guides/private-network.md).
- Restore drill and backup job: `integrations/backup/README.md`.
