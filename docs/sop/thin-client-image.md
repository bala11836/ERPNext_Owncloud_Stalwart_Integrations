# Thin clients: build, try and roll out an image, and when a PC will not start

**Status:** in use for the trial (P166: the office boot server runs on the phone system's server since 2 December
2026; no real PC has started from it yet) · **Owner of this SOP:** operator · **Last reviewed:** 2 December 2026

## Purpose

The office's diskless PCs (thin clients) load their whole system from the boot server at every start
(`integrations/thinclient/README.md`). Nothing on a PC needs care, but three things rely on a person:

1. **A new image** is needed when Debian publishes a security fix for Chromium or the system, and when the profile
   changes (a printer's address, the Desk address). If nobody builds one, the PCs keep running an old browser.
2. **Every image is tried before the PCs get it.** A broken image breaks every PC at its next start.
3. **Switching and rolling back** is done by hand on the boot server, by changing one link.

## Who

- **Operator:** builds, tries, copies and switches; rolls back.
- **Owner:** gives the go for a switch (it is a production change for the office's PCs); decides on any change of
  printers, browser rules or packages.
- **Office staff:** report a PC that does not start or a printer that refuses jobs.

## When

- Within a week of a Debian security advisory (DSA) for `chromium` or another package in the image's
  `packages.txt`; sooner for a fix marked as exploited. The upstream-watch digest and Debian's security list say so.
- When the private thin-client profile changes.
- At least once a month otherwise, so the snapshot never falls far behind.

## Steps

### 1. Build

1. Move `debian.snapshot` in the private profile to the newest snapshot time that includes the fix
   (`YYYYMMDDTHHMMSSZ`; snapshot.debian.org shows the times). Commit the profile change in the operations
   repository.
2. On the test VM, in a new scratch folder (mode 700) under the build area, with the module from the branch or
   `main` commit being released:
   `sudo integrations/thinclient/build_in_container.sh --profile <private profile> --out <folder>/out`.
   Check `df` first; the build needs about 4 GB while it runs.
3. Note the version it prints (`<date>-<commit>`), the sizes from `build-info.json`, and compare `packages.txt` with
   the previous version's (the `chromium` line must show the fixed version).

### 2. Try it

1. Build the same commit once more with the **test profile** (reserved addresses, `boot.interface` `br0`,
   `boot.serial_log` true; see the private companion) and run
   `sudo integrations/thinclient/qemu_netboot_test.sh --out <folder>/out-test --version <version>`, once with
   `--firmware bios` and once with `--firmware uefi`.
2. Pass when `summary.txt` shows: both boot loaders over TFTP, `boot.ipxe` over HTTP, the system image fetched, the
   kiosk started, both printer queues listed, and `screen.png` shows the browser full-screen with no other window.
3. Record the boot time, the sizes and the memory line (`thinclient report`) in the release record.
4. Delete the test output and the build's large files once the version is copied (the test VM's disk cleanup
   starts at 80 percent).

### 3. Roll out (owner's go)

1. Copy `out/<version>/` to `boot.http_root/<version>/` on the boot server, and `out/tftp/*` to `boot.tftp_root`
   if they changed. Check `sha256sum -c SHA256SUMS` there.
2. Switch the link in one step (the PCs that start meanwhile get either the old or the new version, never a mix):
   `ln -s <version>/boot.ipxe boot.ipxe.new && mv -T boot.ipxe.new boot.ipxe` in `boot.http_root`.
3. Restart one PC and check: the Desk opens, sign-in with a passkey on a phone (QR code) works, a test page prints on each printer.
4. The other PCs get the new version at their next start (ask the office to restart them at the end of the day).
5. Keep the previous version's folder; delete versions older than the previous two.

### A USB stick that joins the private network (P194)

1. The profile sets `tailnet.login_server` (the private network's control server). Build as above.
2. On the control server, make **one single-use key per stick**, tagged `tag:thinclient`, valid for a short time
   (an hour is enough): `headscale preauthkeys create --user <service user> --tags tag:thinclient --expiration 1h`.
   Write it to a root-only file on the build host; never paste it into a chat, a ticket or a log.
3. Make the stick image with it: `sudo integrations/thinclient/stick_in_container.sh --out OUT --version VERSION
   --authkey-file KEYFILE`, then delete the key file. The image now holds the key until its first start: write it to
   the stick, then delete the image file too (each key works once).
4. Start the PC from the stick. Within a minute the node appears on the control server as
   `<hostname_prefix>-<6 hex digits>` with the `tag:thinclient` tag, and the key is gone from the stick.
5. Check from an administrator's device on the private network: a VNC viewer on `<node address>:5900` shows the
   kiosk. From the office network, the same port does not answer.
6. **A stick is lost or retired:** remove its node on the control server (`headscale nodes delete -i <id>`). Record
   it with the device record. A lost stick is useless elsewhere anyway: its node state is in a vault sealed to the PC
   it was first started in (step 7), and its node expires after 30 days (step 9).
7. **What the stick keeps:** at its first start the PC makes the stick's vault (partition `TC_VAULT`, LUKS2) and seals
   it to its own TPM 2.0 (PCR 7, the Secure Boot state); the node's state is kept only there. Another PC, a copy of the
   stick, or the same PC after its Secure Boot state changed cannot open it.
8. **A stick moved to another PC** (owner, 7 December 2026): the new PC cannot open the vault, so the stick makes a new
   vault sealed to that PC (the old state is lost) and waits. The kiosk shows "This stick needs an administrator's
   approval" and a code. The administrator checks that the move is expected, then on the control server's host runs
   `integrations/headscale/approve-thinclient.sh 'CODE'` (copied to the host; spaces in the code do not matter). It
   registers the request and tags it `tag:thinclient`; the stick joins within a few seconds and opens the Desk. Then
   delete the stick's old node (`headscale nodes list`, the same name with the older "last seen";
   `headscale nodes delete -i <old id>`) and record the move with the device record. No new key is written to the
   stick. A code nobody expected (a stick nobody moved) is not approved: treat it as a lost stick.
9. **Once the 30 days pass** (owner, 7 December 2026): the stick goes to the administrator's approval: the code on
   screen, one command, **no new key on the stick**. It is the same path as a moved stick (step 8). The days are
   `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (default 30, 1 to 365), set by the hourly job `expire_thinclients.py` (see the
   Headscale README). The node keeps its name; there is no old node to delete.
10. **A PC without a TPM 2.0** (owner, 7 December 2026): the vault is bound to the PC's hardware fingerprint instead:
    its DMI product UUID, board serial, CPU identifier, the serial of its first internal disk and the permanent address
    of its first wired card (never its memory, so adding RAM changes nothing). Placeholder values a maker left
    ("To be filled by O.E.M.", "Default string", all zeros) are left out. It joins and restarts like a PC with a TPM.
11. **A weak PC:** when fewer than two of those IDs are real, the PC still binds but its node name ends in `-weak`
    (`headscale nodes list`). Check at set-up whether the maker left the IDs empty; record it with the device record.
    Such a PC is easier to imitate: give it the same care as a lost stick when anything about it looks wrong.
12. **A repair that changes the board, the disk or the wired card** (or a firmware update that changes the Secure Boot
    state on a PC with a TPM): the vault no longer opens, so the PC shows the approval page and code as in step 8.
    Approve it once the repair is confirmed; the stick binds to the repaired PC. The vault is tried three times, five
    seconds apart, before it is given up, so a busy TPM does not cause this on its own.
13. **A Secure Boot database update** changes PCR 7 too. Microsoft is replacing its 2011 Secure Boot certificates in
    2026, and Windows Update installs the new ones into the firmware: after that, every stick and desktop sealed to that
    PC's TPM shows the approval code once. Expect a wave of codes on the desktops in the weeks Windows rolls the update
    out; check that the PC really had that update (Windows Update history), approve, and record it with the device
    record. PCs bound by fingerprint (no TPM) are not affected.
14. **A network-booted PC** has no node and no support screen: it has nowhere to keep the node's state. It opens the
    Desk without joining the private network. Give a PC that needs support a stick, or set it up as an office desktop.

### Office desktop without a stick (P195)

The owner, 7 December 2026: set the thin client up on the office's Windows desktops themselves, so no stick is
needed. The desktop keeps Windows; a menu at start offers "Thin client" (starts after a few seconds) and "Windows".

**Why this way:** the system file (about 470 MB) does not fit the EFI partition (100 to 260 MB). A folder on C: was
the other choice, but C: is usually BitLocker-encrypted and nothing outside Windows can read it. So the installer
takes 2 GB from the end of C: for **one FAT32 partition, label `TC_DATA`**. It holds the kernel, start-up image,
system image and the node's vault file, and has no drive letter. Only the small signed boot files go on the EFI
partition. One partition is also the simplest to remove.

**Build the bundle** (operator, on the build host): build the image as in step 1 with the office profile, then
`sudo integrations/thinclient/desktop_in_container.sh --out OUT --version VERSION` (optional `--menu-seconds N`,
default 5, 1 to 30). The folder `OUT/VERSION/desktop/` is the bundle: copy it to a USB stick or a share. It holds
**no key**: each desktop's first join is approved by an administrator.

**On each desktop** (owner or IT, signed in to Windows as an administrator):
1. Back up anything important. Have the PC's **BitLocker recovery key** at hand (the Microsoft account, or IT's
   record). Note whether **Secure Boot** is on.
2. Copy the bundle folder to the PC (or open it from the USB stick).
3. Start **PowerShell as administrator**, go to the folder, and run
   `Set-ExecutionPolicy -Scope Process Bypass`, then `.\install-thinclient.ps1`. It checks first (UEFI, the bundle's
   checksums, room on C:, no other Linux on the PC) and changes nothing if a check fails.
   **The checksum list:** `SHA256SUMS` sits beside the files it checks, so on its own it catches a damaged copy, not a
   changed one. The release record gives the SHA-256 of `SHA256SUMS` itself; read it there (not from the bundle's
   folder) and run `.\install-thinclient.ps1 -SumsSha256 <that value>`: a bundle whose list differs is refused.
   Without the parameter the script shows the value for you to compare. Then it:
   - suspends BitLocker for the next restart only;
   - shrinks C: and makes `TC_DATA`;
   - copies the boot files;
   - adds the "Thin client" boot entry first;
   - registers a task that puts the entry first again after a Windows update.
   It writes its record (`C:\ProgramData\ThinClient\install.json`) before C: changes and updates it at every step.
   **If a step fails**, it undoes what it made at once (it runs `uninstall-thinclient.ps1`) and stops with the error:
   the PC is as before. If the undo itself fails, or the PC lost power during the setup, run
   `.\uninstall-thinclient.ps1` once Windows starts: it reads the record and undoes only what the setup reached.
   `TC_DATA` is hidden from Windows (a GPT attribute) and has no drive letter.
4. Restart. The menu shows; the thin client starts after a few seconds. The first time, the screen shows **"This stick
   needs an administrator's approval" and a code**.
5. The administrator approves it on the private network's server: `approve-thinclient.sh 'CODE'`, with
   `HEADSCALE_CONTAINER` set to the server's Headscale container. The Desk opens. Later restarts need nothing.
6. Record the PC, its node name and the date with the device record.

**Risks, and what to do:**
- **BitLocker** may ask for the recovery key after the boot change. The script suspends it for one restart
  (the same as `manage-bde -protectors -disable C: -RebootCount 1`), but some PCs still ask: type the key.
  Starting Windows from the menu's "Windows" entry can also ask on PCs whose BitLocker is not bound to Secure Boot
  (PCR 7). If it asks every time, start Windows from the PC's own boot menu (F12, F11 or Esc at power-on) instead.
- **Secure Boot:** the boot files are Debian's shim, signed by Microsoft's third-party UEFI CA. Some PCs ship with
  that CA turned off, and the PC then goes straight to Windows. In the firmware setup, allow "Microsoft 3rd-party UEFI
  CA" (or "Allow Microsoft UEFI CA"). Never turn Secure Boot off for this.
- **A Windows update can rewrite the boot order** so the PC starts Windows. The task `ThinClientBootOrder` puts the
  thin client first again at the next Windows start; the restart after that is the thin client.
- **No room to shrink C:** the script stops before any change. Free space or run Disk Cleanup, then try again.

**Undo:** start Windows (the menu's "Windows" entry), then as administrator `.\uninstall-thinclient.ps1`. It removes
the entry, the task, the boot files and `TC_DATA`, and gives the space back to C:. Then delete the PC's node on the
private network's server.

### The signed settings file (P194)

The image carries only the settings file's address (`settings.url`) and the public key that signs it. Everything else
the thin clients use (the Desk, hosts, printers, control server, consent rules, update address) is in the file.

1. **Who:** the administrator who holds the signing key (on their own computer or the build host, never on a thin
   client or in a repository).
2. **Once:** make a signing key (`gpg --quick-gen-key "thin client settings" ed25519 sign never`), export its public
   key (`gpg --export "thin client settings" | base64 -w0`) into the private profile's `settings.keyring_b64`, and set
   `settings.url` (for the office: the boot server's HTTP folder, for example `http://<boot server>:<port>/thinclient/settings/settings.json`).
   Build the image (step 1).
3. **Every change** (a new Desk address, a printer, the consent timeout): edit the private profile, then
   `python3 integrations/thinclient/sign_settings.py --profile PROFILE.json --key "thin client settings" --out OUT`.
   It checks every value against its range and writes `settings.json` and `settings.json.sig` with a new serial.
4. Copy both files to the address (on the boot server: `boot.http_root/settings/`). Running thin clients take it within
   `settings_interval_minutes` (5); only the parts that changed restart (a new Desk address restarts the browser).
5. **Check:** the journal line `thinclient-settings: applied serial N` on a thin client, or the new Desk on screen.
**Production** (owner, 7 December 2026):
- **The key** lives on the production host, in `/root/thinclient-settings-gnupg` (root-only, ed25519, uid "Thin client
  settings (production)", **no passphrase**, so it can sign without a person typing one). It never leaves the host
  except as the owner's copy.
- **The owner's copy:** the owner runs, themselves, over their own ssh session,
  `sudo GNUPGHOME=/root/thinclient-settings-gnupg gpg --export-secret-keys --armor "Thin client settings (production)"`
  and pastes the output straight into their password manager. An agent never runs this command or sees its output.
- **Signing:** on the production host, as root,
  `GNUPGHOME=/root/thinclient-settings-gnupg python3 integrations/thinclient/sign_settings.py --profile <private
  profile> --key "Thin client settings (production)" --out <Headscale folder>/thinclient-settings`.
  Running thin clients take the new file within `settings_interval_minutes`.
- **Where it is served:** `https://<vpn host>/thinclient/settings/settings.json` (guide `private-network.md`, step 8):
  the image's `settings.url`. Only that file and its signature are served there.
- **A lost or exposed key:** make a new key, put its public part in the profile, build and hand out a new image
  (old images keep refusing files signed by the new key, and keep their last good copy), then sign with the new key.
6. **When it goes wrong:** a file with a bad signature, a value out of range or an older serial is refused and the
   thin client keeps its last good copy (journal: "the last good copy stays"). A thin client with no copy and no file
   shows "This computer is waiting for its settings". Never put a network key, a password or a token in the profile.

### Support with the person's consent (P194)

1. The administrator connects with a VNC viewer to the thin client's private-network address (from a `tag:admin`
   device only).
2. The person at the thin client sees "Support wants to see your screen: Accept / Decline" with the administrator's
   device and name. Nothing is shown unless they accept; no answer within `support.consent_timeout_seconds` (30) is a
   refusal.
3. While it runs, a red banner shows with **End now**; the session also ends when the administrator disconnects or
   after `support.max_session_minutes` (60).
4. **Record:** every request and answer is logged on the thin client (journal, and `support-log.jsonl` on a stick's or
   desktop's `TC_DATA` partition; in memory on a network-booted PC). The log is not sent anywhere yet: when a support
   session matters (a complaint, an incident), the administrator copies the PC's log line into the incident record.
5. **Nobody at the screen** (overnight, a stuck screen): support cannot look. Restart the PC (it reloads the image).

### Roll back

Switch the link back to the previous version (step 3.2 with the old version) and restart the PCs. Record it.

### The office boot server

The office's boot server is the phone system's server (P167; set up from 2 December 2026): it answers **every office PC**
that starts from the network (owner: "dont limit to 1 trial pc"), and the PCs open the **test** Desk for now. Its
name, address and port are in the private companion. On that server:

- Debian's `dnsmasq-base` (the program only) runs as `thinclient-dnsmasq` (proxy-DHCP and TFTP; it never hands out
  addresses), and an nginx instance of its own runs as `thinclient-http` on its own port; the phone system's web
  server and configuration are not touched.
- Each of the two services opens its own ports in the firewall (a chain of its own) while it runs, and removes it
  when it stops (`boot.firewall` `iptables`).
- Files: `/etc/thinclient/`, `/srv/thinclient/`, `/var/log/thinclient/`, the two units in `/etc/systemd/system/`.

**Stop it, in one command** (every office PC then starts from its disk, or shows the firmware's "no boot" message if
it has none): `systemctl disable --now thinclient-dnsmasq thinclient-http`. Start it again with `enable --now`.

**Install or update it:** copy the build's `tftp/`, `server/` and `<version>/` folders to the server and run
`integrations/thinclient/install_boot_server.sh <folder> <version>` as root (it checks the checksums, installs only
`dnsmasq-base`, switches the `boot.ipxe` link and restarts the two services).

**Remove it completely:** `integrations/thinclient/remove_boot_server.sh` as root: it stops both services (their
firewall chains go with them), deletes the files listed above and purges only the packages the install added. The private companion records exactly what
was installed on the server and when.

**A PC that should not become a thin client:** in its firmware's boot order, put its disk before the network. A PC
whose disk starts first never asks for the network boot. (`boot.allowed_macs` can limit the boot answer to listed
PCs instead; the office does not use it.)

## Checks

- Only the boot loaders are in the TFTP folder; the image folders are reachable from the office network only.
- The dnsmasq instance is the proxy-only one rendered from the profile (`thinclient-dnsmasq.service`); the office
  router still hands out the addresses. A network-boot request from another machine on the office network gets two
  answers: the router's, with an address, and the boot server's, with no address (0.0.0.0) and the "Thin client"
  boot menu; asking the boot server on port 4011 then names `undionly.kpxe` (BIOS) or `ipxe.efi` (UEFI), and for
  iPXE the `boot.ipxe` address.
- The previous version is still on the boot server.

## Record

The release record in the operations repository: version, commit, Debian snapshot, `chromium` version, sizes, boot
time, memory, the test results, who gave the go, and the previous version (the way back).

## When it goes wrong: a PC will not start

Look at the PC's screen, then at the boot server's logs (`journalctl -u thinclient-dnsmasq`, nginx's access log).
If the screen stops after the system image is "saved", restart the PC and, in the boot menu (a few seconds after the
network boot starts), choose **"Thin client (show messages)"** with the arrow keys and Enter: the start-up then shows
every message, including the kiosk's own errors. Photograph the screen where it stops. The lines about
`resolvconf` and `network/interfaces` that older images (before the first office PC) printed are harmless.

| What the screen shows | Likely cause | What to do |
|---|---|---|
| The PC's own "no boot device" or "PXE-E..." message | Network boot is off in the firmware, the cable or switch port is down, or the boot server does not answer (dnsmasq stopped, PC not in `boot.allowed_macs`) | Check the firmware's boot order (network first), the link light, `systemctl status thinclient-dnsmasq`, and the dnsmasq log for the PC's MAC address. |
| "PXE-T01" / TFTP error | `undionly.kpxe` or `ipxe.efi` missing or unreadable in the TFTP folder, or another TFTP server is in charge (`boot.dnsmasq_tftp`) | Copy them again from `out/tftp/`; make them world-readable. |
| iPXE text, then "Connection timed out" or "No such file" for `boot.ipxe` | nginx stopped, the `boot.ipxe` link points to a missing version, or the PC is outside `boot.subnet` | Check nginx and the link; iPXE retries every `boot.retry_seconds`. |
| Kernel messages, then "Unable to find a live file system" or a busybox prompt `(initramfs)` | The start-up image could not fetch `filesystem.squashfs` (no address in the initramfs, the network driver or its firmware missing, file missing) | Check the nginx log for the squashfs request; if there is none, the network card needs a driver or firmware (`firmware_packages`); try another PC model. The prompt has no access to anything on the network or the server. |
| A black screen with a mouse pointer, or the browser restarting | The browser cannot start (graphics) | Try `display_scale` or another PC; a test boot with `boot.serial_log` true shows the reason on a serial cable. |
| The browser's "This site can't be reached" | Network, DNS or time | Check the office network; wait a minute (the clock); the address is in the private profile. |
| The browser's "blocked by administrator" page | The page is not in `allowed_hosts` | Add the host to the private profile and build a new image. |
| A printer "has not answered yet" | The printer was asleep or off at start-up | Switch it on; the PC tries again every `printer_retry_seconds`. If it never works, check the printer's address (DHCP reservation) and that IPP is on in its settings. |

If several PCs fail after a switch, **roll back first**, then look for the cause.

## Private companion

The thin-client profile (the Desk address, the boot server's address, the printers' addresses and models), the boot
server's host name and folders, the test profile, and the release records are in the operations repository.
