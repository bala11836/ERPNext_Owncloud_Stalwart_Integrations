# The office phone system: install, sign-in and the backup door (P167)

**Status:** partly (trial on its own VM; landline, backups and monitoring not built) · **Owner of this SOP:**
operator · **Last reviewed:** 7 December 2026

The design and every command are in [`integrations/pbx/README.md`](../../integrations/pbx/README.md); the decision is
in the decision log ("Office phone system: FusionPBX on FreeSWITCH"). Host names, addresses and the sign-in client are
in the private companion. Written with AI assistance (Claude).

## Purpose

The phone system is installed by a person, not by a deploy tool, and a person decides who may use its admin screen.
This SOP keeps those steps the same every time, and keeps the administrator's password off every screen.

## Who

- **Operator:** builds the VM, runs the install, sets up sign-in, copies the backup-door password to the owner.
- **Owner:** keeps the backup-door password in the password manager; decides who gets an admin account.
- **Admin:** adds the people who may use the admin screen.

## When

- A fresh install, or a new install after `pbx-lock.json` or `install.sh` changes (the script refuses an installed VM).
- `harden.sh` or `pbx-firewall.sh` changes: applied on the running VM.
- A person joins or leaves the group that runs the phones.

## Steps

1. **VM** (operator): on the TrueNAS host, a Debian 13 VM as the README's "Install" says: the image from
   `pbx-lock.json`, its SHA-512 checked; 2 vCPU, 2 GiB, 20 GiB; the network card on the office network; the seed
   from `tools/pbx_seed.py` with the operator's SSH key.
2. **Install** (operator), on the VM, from a checkout of main at the commit being installed:
   `sudo sh integrations/pbx/install.sh`. **Check:** it ends with every source tree at its pin and FreeSWITCH running
   both SIP profiles. Then `/etc/pbx/site.json` with the office network and the tailnet (private companion).
3. **The backup door** (operator, then owner): the local administrator's password is made on the VM in
   `/root/pbx-secrets/admin-password` (root only). The **owner** copies it into the password manager over their own
   session; nobody prints it, pastes it into a chat or a record. **Check:** the owner signs in as `admin` over the
   office network or the tailnet.
4. **Sign-in** (operator): make the client in the sign-in service (private companion), put it in
   `/root/pbx-secrets/oidc-client.json`, then `sudo sh integrations/pbx/enable_sso.sh`. **Check:** the login page shows
   the single sign-on button only; a made-up account with a FusionPBX user of the same e-mail address gets in; one
   without is refused.
5. **Adding a person** (admin): make a FusionPBX user with the person's sign-in e-mail address and put them in the
   right FusionPBX group. Groups are **not** taken from the sign-in service: what a person may do is their FusionPBX
   group. **Leaving:** remove the FusionPBX user the same day (removing them from the sign-in service alone does not
   end an open FusionPBX session).
6. **Exposure check** (operator), after every install: from the office network only ports 22, 80, 443 and the SIP
   ports answer; from outside the allowed networks, none.

## What is recorded, and where

The commit installed, the date, the checks above and any deviation: in the private release log (one record per
install). People added or removed: in the joiner and leaver records.

## When it goes wrong

- **No SIP profile after the install:** the trial's first failure was a root-only `/etc/fusionpbx`; check its
  permissions and FreeSWITCH's log before anything else.
- **Single sign-on is down:** sign in as `admin` with the password from the password manager, over the office network
  or the tailnet.
- **A person signs in again right after signing out:** known limit of the app (the sign-in service's session stays);
  close the browser, or end the session in the sign-in service.
- **The backup-door password is lost:** an operator makes a new one on the VM (FusionPBX's password reset as root)
  and the owner stores it again; record the change.
