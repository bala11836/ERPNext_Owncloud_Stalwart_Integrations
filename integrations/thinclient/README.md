# Diskless thin clients (P166)

## Purpose

A PC with no disk starts from the office network and shows one full-screen browser on the Desk. The whole system
runs in memory, so every start is a clean machine and nothing is kept when it is switched off.

*Status: first trial (owner's go, 2 December 2026). Built and booted (legacy BIOS and UEFI) in a virtual machine on
the test VM; not yet on the office's boot server or the trial PC. See "What is not done yet".*

Development of this module is assisted by AI agents (see the repository README).

## How it works

```
PC network boot ──DHCP──> office router (addresses only, untouched)
        │      ──PXE───> boot server, dnsmasq proxy-DHCP: "load undionly.kpxe (BIOS) / ipxe.efi (UEFI) over TFTP"
        ▼
iPXE ──PXE again (user class iPXE)──> dnsmasq: "http://<boot server>/thinclient/boot.ipxe"
        │
        ▼  HTTP: boot.ipxe -> <version>/vmlinuz + initrd.img
Linux + live-boot ──HTTP fetch=──> <version>/filesystem.squashfs (kept compressed in memory, changes in memory)
        │
        ▼
systemd -> thinclient-kiosk.service: user "kiosk" -> cage -> Chromium --kiosk on the Desk address
           thinclient-printers: CUPS queues by fixed address (driverless IPP Everywhere)
```

- **System:** Debian 13 (trixie), built by `build.sh` with `mmdebstrap` from a pinned snapshot of the Debian
  archive (`snapshot.debian.org`), so one profile and one commit give the same package versions. Packages are
  installed without "recommends"; manuals, documentation (except the copyright files) and translations are left out.
- **In-memory boot: Debian's `live-boot`** with `fetch=`. Chosen over mkosi: live-boot's initramfs downloads the
  squashfs over plain HTTP and keeps it **compressed** in memory, with a memory overlay for changes. mkosi's simplest
  in-memory form is one large initrd that the kernel unpacks **uncompressed** into memory (about three times the
  size), which matters on a 4 GB machine; its other forms need a disk or a second boot stage of our own.
  live-boot is part of Debian, maintained with it and covered by the same snapshot.
- **Kiosk:** `cage` (a Wayland compositor that shows exactly one program full-screen) runs Chromium for the
  unprivileged user `kiosk` (no password, no shell). cage is started without `-s`, so there is no switching to a
  text console; logind has no consoles (`NAutoVTs=0`), every getty, the debug shell and Ctrl+Alt+Del are masked,
  root is locked, magic SysRq is off. When the browser is closed, cage ends and systemd starts a fresh one.
- **Browser:** started with `--kiosk`, its profile in `~/.browser` (memory) and **wiped at every start**.
  Managed policy (`/etc/chromium/policies/managed/thinclient.json`): only the allowed hosts open
  (`URLBlocklist *`, `URLAllowlist`), no developer tools, extensions, password manager, sign-in to Chromium, guest
  or extra profiles. Print preview and the PDF viewer stay allowed (printing needs them).
- **Sign-in: by the person's phone only** (owner, 2 December 2026: a USB security key "is not an option. it can
  be exchanged more easily than a personal phone"). The passkey stays on the phone; Chromium's own "use a phone"
  sign-in shows a QR code and checks that the phone is near over Bluetooth: `bluez` is installed and the
  `bluetooth` service enabled (setting `bluetooth`), and the kiosk user is in the `bluetooth` group. USB Bluetooth
  adapters need firmware: by default the image carries Debian's Bluetooth firmware for Realtek, Intel, MediaTek,
  Qualcomm/Atheros and the Broadcom chips Debian ships (`firmware_packages`, below). Allowing only phones is a rule
  of the sign-in service, not of the thin client (see the guide).
- **Printing:** CUPS, no discovery (no Avahi, no cups-browsed). `thinclient-printers` creates each queue from the
  profile with `lpadmin -m everywhere` (driverless IPP Everywhere at `ipp://<address>/ipp/print`). A printer that
  does not answer yet (asleep, off) gets a placeholder queue that is listed but **refuses jobs with a clear reason**;
  a timer retries until it answers. No HP drivers: if driverless printing fails on a printer, that is a question for
  the owner, not something to add here.
- **Network and time:** systemd-networkd (DHCP on every wired port), systemd-resolved, systemd-timesyncd. The kiosk
  waits up to `time_wait_seconds` (15) for the clock and up to 30 seconds for the network, never longer.
- **Downloads (P190):** the browser downloads into `~/Downloads` in memory (`DownloadDirectory`, no prompt). The helper
  `thinclient-downloads` (service `thinclient-downloads`, user `kiosk`, `127.0.0.1:8765` only) lists finished files and
  serves or removes them for the Desk page, and only for the Desk's own address (`/etc/thinclient/desk-origin`,
  rendered from `desk_url`) with the header `X-Thinclient: 1`. The Desk hands each file to Drive (see the Desk guide).
  Files over 512 MB and partial files are never listed. `AuthSchemes` is `negotiate`, so the browser never shows its own
  username and password box (our sign-in uses tokens).
- **Logs:** the journal is in memory (32 MB at most). `thinclient-report` writes one line about memory and the
  browser two minutes after start and every ten minutes (for the trial's memory measurements).

## Contents

| File | What it is |
|---|---|
| `thinclient.py` | Checks a profile (defaults and ranges below) and renders the image's and boot server's files. `check` / `render` / `settings` (the operational part, for signing). Never prints the profile's values. |
| `sign_settings.py` | Makes the signed settings file from a profile (P194): `settings.json` and `settings.json.sig`, with a serial. |
| `build.sh` | The build (root, Debian or Ubuntu host with `mmdebstrap`, `squashfs-tools`, `python3`, `debian-archive-keyring`). |
| `customize.sh` | Called by `build.sh` inside the new system: kiosk user, services, masks, boot loaders, kernel-module trim, initramfs, package list. |
| `build_in_container.sh` | Runs `build.sh` in a pinned `debian:trixie-slim` container; the host needs only Docker. |
| `install_boot_server.sh`, `remove_boot_server.sh` | Install or update the boot service on a boot server from a copied build folder (only `dnsmasq-base`, the two units and their files; records what it did), and the way back. |
| `qemu_netboot_test.sh` | Tries a built image in a virtual machine that boots from a virtual office network (router, proxy-DHCP, TFTP, nginx, QEMU 4 GB). |
| `profile.example.json` | Example profile, reserved names and addresses only. |
| `templates/` | iPXE script, dnsmasq configuration and unit, nginx snippet, browser launcher. |
| `rootfs/` | Fixed files copied into the system (kiosk, printer and status services, PAM, logind, journald, sysctl, network, initramfs). |

Build output (`--out DIR`, mode 700, because the image holds the profile's private values):

```
DIR/<version>/vmlinuz, initrd.img, filesystem.squashfs, boot.ipxe, packages.txt, build-info.json, SHA256SUMS
DIR/tftp/undionly.kpxe, ipxe.efi           (Debian's ipxe package, same snapshot)
DIR/server/dnsmasq-thinclient.conf, thinclient-dnsmasq.service, nginx-thinclient.conf
```

The version is `<UTC date>-<commit>` unless `--version` is given.

## Requirements

- **Build host:** Linux with Docker (`build_in_container.sh`), or a Debian or Ubuntu host with `mmdebstrap`,
  `squashfs-tools`, `python3` and `debian-archive-keyring` (`build.sh` as root); about 4 GB of free disk while
  building; internet access to the Debian snapshot.
- **Boot server:** a Linux server on the same network as the PCs with dnsmasq and nginx (or another TFTP server
  for the two boot loaders); the office router is not changed.
- **Thin client:** x86-64, 4 GB memory (8 GB recommended), network boot in the firmware (legacy PXE or UEFI with
  Secure Boot off), a wired network card; a Bluetooth adapter (built in or USB) for phone sign-in.
- **Virtual-machine test:** Docker and `/dev/kvm` on the build host.

## Reuse

The module stands alone: it needs nothing else from this repository. Copy `integrations/thinclient/`, write a
profile from `profile.example.json` (any https address as `desk_url`, your own printers and boot server), build,
and set up the boot server as below. The browser policy, the package list and the kiosk are generic; nothing in the
module is specific to our Desk except the address in the profile.

## Configuration

The profile is a JSON file. The real one, with the Desk address, the boot server and the printers' addresses, is
**private** (the operations repository's deployment profiles) and never enters this repository. Every setting has a
default (in `thinclient.py`, `DEFAULTS`) and a range checked before anything is built; an unknown setting is an error.

| Setting | Default | Range and meaning |
|---|---|---|
| `desk_url` | `https://desk.example.com/` | The page the browser opens. `https://` only, no user name or password. |
| `allowed_hosts` | `[]` = the Desk's domain and its subdomains | 0 to 50 host names (`*.` allowed) the browser may open; everything else is blocked. Add the sign-in, mail, Drive and chat hosts if they are on another domain. |
| `language` | `en-US` | Browser language, such as `en-US`. |
| `timezone` | `UTC` | `UTC` or `Area/City`. |
| `keyboard_layout` | `us` | XKB layout, optionally with a variant: `de(nodeadkeys)`. |
| `ntp_servers` | `[]` = Debian's pool | 0 to 4 host names or IPv4 addresses. |
| `display_scale` | `1.0` | 0.5 to 3.0, for small or very large screens. |
| `silent_printing` | `false` | `true` prints straight to the default printer without the print dialog (`--kiosk-printing`). |
| `bluetooth` | `true` | Installs and enables BlueZ for phone sign-in (QR code). |
| `stick` | `false` | `true` when the image is made into a USB stick (`build_stick.sh`): the start-up image then also holds the drivers for USB disks, SATA, NVMe and the stick's file systems. Without it the start-up image has network drivers only and a stick is seen as a USB device but never as a disk. |
| `wifi` | `false` | `true` (the USB stick, see below) keeps the Wi-Fi drivers and firmware, installs `iwd` and `wireless-regdb`, and starts the local page `thinclient-wifi` (127.0.0.1:8766) when a PC has no network after 20 seconds: the Wi-Fi password is typed there, kept in memory only and never written to the stick. A PC with a cable never sees it. |
| `update_url` | `""` = no updates | The stick's update address: a plain `https://` folder holding `latest.json`, `latest.json.sig` and one folder per version (`stick_manifest.py` writes the list). Needs `update_keyring_b64`. A stick looks every six hours, fetches into the idle slot and starts the new system as a trial at the next restart. |
| `update_max_kbps` | `512` | 0 to 1000000: how fast a stick fetches an update, in kilobytes a second (`0`: no limit), so a branch's internet line is not taken. |
| `update_keyring_b64` | `""` | Base64 of the public gpg keyring that signs `latest.json` (a public key, not a secret). A stick installs an update only when the list of files carries a signature this keyring accepts and every file matches its listed SHA-256. |
| `printers` | `[]` | 0 to 8 printers: `name` (letter, then letters, digits, `-`, `_`; up to 32), `address` (host name or IPv4), `path` (default `/ipp/print`), `description` and `location` (up to 80 characters). |
| `default_printer` | `""` = the first printer | The name of one of the printers. |
| `printer_retry_seconds` | `60` | 15 to 3600: how often a printer that has not answered yet is tried again. |
| `time_wait_seconds` | `15` | 0 to 120: how long the kiosk waits for the network clock before it starts (sign-in and HTTPS need a right clock; an old PC's own clock may be wrong). `0` does not wait. |
| `debian.suite` | `trixie` | Only `trixie` for now. |
| `debian.snapshot` | `20261201T000000Z` | The snapshot.debian.org time the packages are taken from (`YYYYMMDDTHHMMSSZ`); `""` uses the live mirror (not reproducible). Move it forward for security updates. |
| `debian.mirror_base` | `https://snapshot.debian.org/archive` | Where the snapshot is read from (for our own copy later). |
| `firmware_packages` | `["firmware-realtek", "firmware-iwlwifi", "firmware-mediatek", "firmware-atheros", "firmware-misc-nonfree", "bluez-firmware", "firmware-intel-graphics", "firmware-amd-graphics"]` | 0 to 16 of Debian's firmware packages: those eight, `firmware-intel-misc`, `firmware-brcm80211`, `firmware-bnx2`, `firmware-netxen`, and the processor microcode updates `intel-microcode` and `amd64-microcode` (not in the default: they are loaded early from the start-up image and fix processor flaws; the owner decides). The default covers the screen (Intel `i915`/`xe` display and power firmware; AMD `amdgpu` and `radeon`, which show nothing without it) and Bluetooth for Realtek (`rtl_bt`), Intel (`ibt-*`), MediaTek (`BT_RAM_CODE_*`), Qualcomm/Atheros (`qca/`, `ar3k/`) and the Broadcom chips Debian ships (old BCM203x, BCM43430/4345 and one USB chip, 0a5c:6410). Debian has no firmware for most USB Broadcom dongles (BCM20702, BCM20703): they work on their built-in firmware or not at all. When `kernel/drivers/net/wireless` is dropped (default), the Wi-Fi firmware in these packages is removed again. |
| `extra_packages` | `[]` | 0 to 20 more Debian packages (for example `fonts-noto-core` for more scripts). Remote-access tools and terminals are refused. |
| `compression` | `xz` | `xz` (smallest), `zstd` (faster to unpack) or `gzip`. |
| `drop_module_dirs` | sound; TV, radio and camera drivers (`media/usb`, `media/pci`, `media/dvb-frontends`, `media/tuners`, `media/radio`, `media/test-drivers`); InfiniBand, wireless, ISDN, staging | 0 to 20 kernel-module folders left out of the image. Network, graphics, input, USB, Bluetooth, ACPI, platform, I2C and video drivers cannot be dropped, nor `media/cec`, `media/rc` and `media/mc` (every real graphics driver needs `cec`). Before dropping, the build reads Debian's module dependency list and stops when a needed driver depends on a dropped module. |
| `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (on the control server, `/etc/headscale-thinclient.env`) | `30` | 1 to 365: a thin-client node must be approved again after this many days; the hourly job `integrations/headscale/expire_thinclients.py` sets it (owner, 7 December 2026). |
| `tailnet.login_server` | `""` = the node never joins | The private network's control server (Headscale), a plain `https://` address. The node joins only when this is set **and** it has saved state or a single-use key (see "The private network and the support screen"). |
| `tailnet.hostname_prefix` | `thinclient` | A lower-case letter, then letters, digits or `-` (up to 31): the node's name is this plus the last six hex digits of the wired card's address, so each PC keeps its own name. |
| `tailnet.vnc_port` | `5900` | 1024 to 65535, not 41641 (the node's own port): the support screen's port, on the private-network address only. |
| `settings.url` | `""` | **The image's only operational address** (P194, owner, 7 December 2026): where the thin client fetches its signed settings file (`http://` or `https://`; the signature is the check, so the boot server's plain HTTP is fine). With it, the Desk address, hosts, printers, control server, consent rules and update address are **not** in the image but in the file (see "The signed settings file"). `""` (development only) writes the profile's values into the image. |
| `settings.keyring_b64` | `""` | Base64 of the public gpg keyring that signs the settings file (a public key, not a secret). Required with `settings.url`. |
| `settings_interval_minutes` | `5` | 1 to 60: how often a running thin client fetches the settings file again (in the file). |
| `support.consent_timeout_seconds` | `30` | 10 to 120: a support request the person has not answered by then is refused (in the file). |
| `support.max_session_minutes` | `60` | 5 to 480: a support session ends by itself after this (in the file). |
| `boot.server` | `192.0.2.10` | The boot server's address on the office network (IPv4 recommended: iPXE asks DNS otherwise). |
| `boot.subnet` | `192.0.2.0/24` | The office network, /8 to /30: dnsmasq's proxy range and nginx's allow list. |
| `boot.http_path` | `/thinclient` | Where nginx serves the images. |
| `boot.http_root` | `/srv/thinclient/http` | The folder behind it. |
| `boot.tftp_root` | `/srv/thinclient/tftp` | The TFTP folder with `undionly.kpxe` and `ipxe.efi`. |
| `boot.dnsmasq_tftp` | `true` | `false` when another TFTP server on the boot server (for example the phones') already serves that folder. |
| `boot.interface` | `""` = every interface | The boot server's office interface, such as `eth0`. |
| `boot.allowed_macs` | `[]` = any PC that asks for a network boot | 0 to 500 MAC addresses: only these machines get the boot answer. |
| `boot.retry_seconds` | `30` | 5 to 600: iPXE's wait before trying again when the image cannot be loaded. |
| `boot.menu_seconds` | `3` | 0 to 30: how long the boot menu waits before it starts the normal entry. The second entry, "Thin client (show messages)", starts without the quiet screen: systemd's status lines and every log line, the kiosk's own errors too, on the screen (still no login). `0`: no menu, always the normal entry. |
| `boot.http_port` | `80` | 1 to 65535, not 22, 53, 67, 68, 69, 443 or 4011: the port of the images' own nginx (`thinclient-http`). Pick one no other service on the boot server uses. |
| `boot.firewall` | `none` | `none`, or `iptables`: each boot service opens its own ports (DHCP 67, PXE 4011, TFTP 69 and `boot.tftp_ports`, the HTTP port) for the office network in a chain of its own while it runs, and removes it when it stops. For a host whose firewall drops by default. |
| `boot.tftp_ports` | `[50000, 50049]` | First and last port, 1024 to 65535, at most 1000: the ports TFTP transfers answer from after the request on port 69 (what a firewall opens). |
| `boot.serial_log` | `false` | `true` sends the kernel and journal messages to the serial port (for the virtual-machine test). It never opens a login. |

## The USB stick (P166, decided 6 December 2026)

The same system can also start from a USB stick that stays in the PC, so a branch needs no boot server, no router
setting and no cable. `build_stick.sh` (in a container: `stick_in_container.sh`) turns a built version into
`stick.img`: a GPT disk with a boot partition (Debian's Microsoft-signed shim and signed grub, so Secure Boot stays
on), slot A (the system), slot B (empty until the first update) and a small data partition (the Wi-Fi name, which is
not a secret). The PC loads the whole system into memory (`toram`), so a stick that fails later does not stop the
screen. grub's state file says which slot is good; an update writes the idle slot, sets a trial with two tries, and
grub falls back to the good slot when the trial slot did not report success. `qemu_stick_test.sh` starts the stick
in a virtual PC with Secure Boot on. Build the image with `wifi: true` for PCs without a cable.

Limits: Secure Boot checks Debian's loader and kernel, not our system image or the start-up image, so someone with
the stick in hand can change it; the protection is the passkey on the person's phone and the stick's custody.
Nothing secret is on the stick: the Wi-Fi password is typed at each start (owner, 6 December 2026).

## The private network and the support screen (P194, owner, 7 December 2026)

Every image carries the private-network client (Tailscale's static build, pinned by version and SHA-256 in
`thinclient.py`, `TAILSCALE`) and a VNC server (`wayvnc`, Debian's package), **built in for every route, with no
switch** (owner: "i decided against switchable"). They are off until the profile sets `tailnet.login_server`.

- **Joining:** `thinclient-tailscaled` runs the node; `thinclient-tailnet up` joins it to the control server. A
  stick joins **once** with a single-use key tagged `tag:thinclient` that `build_stick.sh --authkey-file` puts on
  the stick's data partition (root-only); the key is removed as soon as it has been used, and the node's state is kept
  in the stick's **vault** (partition `TC_VAULT`), so later starts re-join without a key.
- **The vault** (owner, 7 December 2026): at its first start the PC makes the vault, a LUKS2 volume whose key is
  sealed to that PC's TPM 2.0 (PCR 7, the Secure Boot state; `systemd-cryptenroll`), and drops the random key it
  made it with. Only that PC opens it: a stolen stick, or a copy of it, gives no node. In another PC the stick makes a
  new vault for that PC and asks to join without a key: the kiosk shows "This stick needs an administrator's
  approval" and a code (a local page, `127.0.0.1:8767`), and an administrator approves it with
  `integrations/headscale/approve-thinclient.sh CODE`. Once the 30 days pass (set on the control server), the stick goes to the
  same approval: the code on screen, one command, no new key on the stick. **A PC without a TPM 2.0** binds the vault to
  its hardware fingerprint instead: SHA-256 over its labelled, stable IDs in a fixed order (DMI product UUID, board
  serial, CPU identifier, the first internal disk's serial, the first wired card's permanent address; never RAM),
  placeholder values left out, and a key derived with HKDF-SHA256 from it and a random salt kept on the data partition
  (`vault-salt`, not secret). A PC with fewer than two strong IDs still binds and is flagged `-weak` in its node name.
  The fingerprint vault uses LUKS2's default key stretching (argon2id), so each guess at the IDs is slow. It **binds the
  stick to a PC; it is not a secret**: anyone holding the PC can read its IDs, so a stick stolen together with its PC
  opens. A vault that does not open is tried three times, five seconds apart, before it is wiped, so a busy TPM or a
  passing error does not cost an approval.
- **An office desktop without a stick** (P195): `desktop_in_container.sh` makes a bundle (signed shim and grub, the
  system, `windows/install-thinclient.ps1` and `uninstall-thinclient.ps1`); the installer takes 2 GB of C: for one
  FAT32 partition `TC_DATA`, where the vault is a file (`vault.img`) rather than a partition. Setting:
  `--menu-seconds` (default 5, 1 to 30), how long the menu waits before the thin client starts. A stick made before the vault keeps its state on the data partition, as before. So a stick's node is **not ephemeral**: it keeps its
  name and address across restarts, and the administrator removes it from the control server when the stick is
  retired or lost (the admin desk, P196, or by hand).
- **Network boot has no node and no support screen** (acts-76's review, 7 December 2026). A network-booted PC has no
  `TC_VAULT`, no vault file and no `TC_DATA`, so the node's state could not survive a restart and the PC would ask for
  an approval at every start. `thinclient-tailnet enabled` (the condition of the node, join and support services) is
  false there even with a login server set: the PC opens the Desk as before, without joining the private network, and
  support cannot see its screen. This stays so until key delivery for network boot is designed.
- **The tag comes from the key**, never from the PC: the control server's policy decides what a `tag:thinclient`
  node may reach (only the servers' web ports) and who may reach it (only `tag:admin`).
- **The support screen needs the person's consent** (owner, 7 December 2026, replacing "the tag as the only gate").
  `thinclient-vnc-gate` holds the support port on the node's private-network address only (a firewall rule, `nft`,
  table `thinclient_vnc`, also drops it on every interface but `tailscale0`). For each connection it names who asks
  (the connecting node and user, from the private network) and shows the person a prompt over the page: "Support
  wants to see your screen: Accept / Decline". Declined, unanswered within `support.consent_timeout_seconds`, nobody
  at the screen, or a session already running: refused and closed. Accepted: wayvnc starts as the kiosk user on a
  private socket, the connection is joined to it, and a red banner with **End now** shows until the person ends it,
  the administrator disconnects or `support.max_session_minutes` pass. **No VNC password:** the person is the lock;
  the tag and the private network stay the outer gates. Every request and answer is logged (who, device, time,
  answer): the journal and `support-log.jsonl` on the stick's or desktop's `TC_DATA` partition (in memory on a
  network-booted PC). The prompt is our own browser extension (`/usr/share/thinclient/consent-extension`, a fixed
  identity, allowed by policy as the only extension); it reaches the gate only through Chromium's native messaging
  (`thinclient-consent-host`, allowed for that extension only) and a socket only the kiosk user's group opens, and its
  buttons count only for a real click (`isTrusted`), so a web page can neither see nor press them.
- **The signed settings file** (owner, 7 December 2026): the image holds only `settings.url` and the key that signs
  it. `thinclient-settings once` (before the kiosk and the private network) applies the last good copy and fetches;
  `thinclient-settings-watch` fetches again every `settings_interval_minutes`. A file is applied only when gpgv accepts
  its signature, every setting passes the same checks as here (`rootfs/usr/local/lib/thinclient/tcsettings.py`), and
  its `serial` is not lower than the one in force; only the services whose files changed are restarted (a new Desk
  address restarts the kiosk). The last good copy (file and signature, checked again when read) is kept on `TC_DATA`,
  so a missing or bad file never locks a branch out. Made and signed from the profile by `sign_settings.py`. The
  per-device network key is never in the file or the image.
- The DNS of the private network is not taken (`--accept-dns=false`), nor its routes: the browser keeps using the
  office network for the Desk.

## Build, try and roll out

The steps, roles and what to do when a PC does not start are in the SOP,
[`docs/sop/thin-client-image.md`](../../docs/sop/thin-client-image.md). In short:

```
sudo integrations/thinclient/build_in_container.sh --profile PROFILE.json --out OUT
sudo integrations/thinclient/qemu_netboot_test.sh --out OUT --version VERSION     # test profile, see the script
```

On the boot server (Debian packages `dnsmasq-base` and `nginx`; neither one's own service is used): `OUT/tftp/*`
into `boot.tftp_root`; `OUT/VERSION/` into `boot.http_root/VERSION/`; the link `boot.http_root/boot.ipxe ->
VERSION/boot.ipxe` picks the version every PC gets at its next start (switching the link back is the rollback);
`OUT/server/dnsmasq-thinclient.conf`, `thinclient-http.conf` and (with `boot.firewall` `iptables`)
`thinclient-firewall` to `/etc/thinclient/`; `thinclient-dnsmasq.service` and `thinclient-http.service` to
`/etc/systemd/system/`. The images get an nginx instance of their own on `boot.server:boot.http_port`, so a web
server already on the host (for example a phone system's) is not touched. `nginx-thinclient.conf` is the same
location block, for including in an existing nginx instead.

The dnsmasq configuration is **proxy-DHCP only**: it never hands out addresses (the router does) and the renderer
never writes a normal DHCP range, `dhcp-authoritative` or DHCP options (tested). Run it as its own instance
(`thinclient-dnsmasq.service`), not inside another dnsmasq's configuration, because it switches DNS off (`port=0`).

## Tests

- `tests/test_thinclient.py` (offline, in `python tools/run_unit_tests.py`): the profile's defaults and ranges, the
  rendered kiosk, browser policy, printers, iPXE script and build settings, the dnsmasq configuration staying
  proxy-DHCP only, and that no address or host other than reserved ones appears in the module or in what the
  defaults and the example render.
- `qemu_netboot_test.sh`: the built image booted from a virtual office network in QEMU (see the SOP).

## Measurements

First tried build, 2 December 2026 (QEMU with KVM on the test VM, 4 GB, 2 processors; details in
`docs/decisions.md`, "Thin clients: the first image"):

| | Value |
|---|---|
| System image (`filesystem.squashfs`, xz) | 332 MB (1.07 GB unpacked) |
| Start-up image / kernel | 32 MB / 12 MB |
| Power-on to kiosk, legacy BIOS / UEFI | 38 s / 47 s (each with a 15 s clock wait that ran out in the test network) |
| Memory available two minutes after start | 2.9 to 3.0 GB of 3.9 GB (the image takes 317 MB) |
| With Bluetooth firmware for every common chip (`a7ac083`) | 355 MB system image (1.13 GB unpacked), 34 MB start-up image; kiosk 49 s (BIOS) / 46 s (UEFI) after power-on, 2.9 GB available |
| With graphics firmware and the media modules kept (`4dd57c2`) | 390 MB system image (1.26 GB unpacked), 38 MB start-up image; kiosk 46 s (BIOS) / 47 s (UEFI, virtio) after power-on |
| No graphics driver (firmware frame buffer only) | no kiosk: Debian's kernel has no `simpledrm`; the "show messages" entry shows "Found 0 GPUs" |
| Build time | about 7 to 11 minutes |

Later builds record theirs in the release record.

## Limits and risks

- **Plain HTTP and TFTP on the office network.** The image is not signed yet: someone on the office network could
  answer in place of the boot server. TFTP and HTTP are reachable from the office network only (nginx allow list);
  signing (iPXE `imgverify`) is a later step.
- **Someone at the keyboard during start-up** can interrupt iPXE (Ctrl+B) and change the start command, as they
  could boot their own USB stick on any PC. The thin client holds no data and no saved sign-in; the protection is
  the passkey, which stays on the person's phone.
- **Debian's `ipxe.efi` is not signed for Secure Boot:** switch Secure Boot off on UEFI PCs (old PCs usually boot
  in legacy mode anyway).
- **Fonts:** DejaVu and Liberation cover Latin, Greek, Cyrillic, Arabic and Hebrew; Chinese, Japanese, Korean and
  Indian scripts show as boxes unless a font is added through `extra_packages` (for example `fonts-noto-core`).
- **Bluetooth phone sign-in on Linux** works in Chromium with BlueZ but has mixed reports; to be measured on the
  trial PC with a USB Bluetooth adapter.

## What is not done yet

- Setting up the boot server on the phone system's server (P167) and the office's first PC (P166 trial).
- Bluetooth phone sign-in on real hardware and real adapters; the two real printers (driverless printing is
  expected to work but not checked against these models).
- Image signing; our own copy of the Debian snapshot and the ipxe package (rule "Our own copy of every upstream").
- Branch routers as boot servers (P48).

## Licenses

Debian (live-boot, mmdebstrap, CUPS, BlueZ, systemd, ipxe), Chromium, cage, dnsmasq, nginx, squashfs-tools and
QEMU (testing only). Licences and tracking: `docs/open-source.json`. The image contains Debian packages under their
own licences; their copyright files are kept in the image (`/usr/share/doc/*/copyright`) and `packages.txt` lists
the exact versions. This module's own files are under the repository's licence (AGPL-3.0-or-later).
