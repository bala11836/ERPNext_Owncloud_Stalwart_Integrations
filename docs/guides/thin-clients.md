# Thin clients

## 1. What it is for, and who uses it

Office desks that need only the Desk get a PC **without a disk**. At every start it loads a small Debian system
from the office network into memory and shows one full-screen browser on the Desk. Nothing is kept on the PC; a
restart gives a clean machine. People sign in with the passkey on their own phone (QR code, Bluetooth nearness) and
print to the office printers.

| Role | Uses it for |
|:--|:--|
| Office staff | the Desk, mail, Drive and chat in the browser; printing |
| Operator | building, trying and rolling out images; the boot server |
| Owner | the go for a new image on the office's PCs; printers, browser rules and packages |

*Status: trial (P166). The office's boot server runs on the phone system's server since 2 December 2026 and answers
every office PC that starts from the network; the PCs open the **test** Desk for now. Checked with network-boot
probes from the office network; no real PC has started from it yet.*

## 2. Setting it up from scratch

1. **Private profile:** copy `integrations/thinclient/profile.example.json` into the operations repository's
   deployment profiles and fill in:
   - `desk_url` (the Desk's https address) and, if sign-in, mail, Drive or chat are on another domain, `allowed_hosts`;
   - `printers` (name, address, model, place for each; give each printer a DHCP reservation first) and
     `default_printer`;
   - `boot.server` (the boot server's office address), `boot.subnet` (the office network);
   - `boot.dnsmasq_tftp` `false` if the boot server already runs a TFTP server (the phones') for that folder;
   - `boot.allowed_macs` if only listed PCs may start this way (the office leaves it empty: every office PC);
   - on a server that already runs other services: `boot.interface`, `boot.http_port` (a free port) and
     `boot.firewall` `iptables` if its firewall drops by default.
2. **Build** on a Linux host with Docker: `sudo integrations/thinclient/build_in_container.sh --profile <profile>
   --out <folder>` (about 7 minutes, 4 GB of disk).
3. **Try** the same commit with the test profile in the virtual machine (`qemu_netboot_test.sh`, BIOS and UEFI),
   as in the SOP.
4. **Boot server** (a Linux server on the office network; the office router is not changed): install Debian's
   `dnsmasq-base` (the program only; never the `dnsmasq` package, whose own service would answer DNS) and `nginx`,
   then:
   1. `<folder>/tftp/undionly.kpxe` and `ipxe.efi` into `boot.tftp_root` (default `/srv/thinclient/tftp`);
   2. `<folder>/<version>/` into `boot.http_root/<version>/` (default `/srv/thinclient/http`), and the link
      `boot.http_root/boot.ipxe` to `<version>/boot.ipxe`;
   3. `server/dnsmasq-thinclient.conf`, `thinclient-http.conf` and (with `boot.firewall`) `thinclient-firewall` into
      `/etc/thinclient/`; `server/thinclient-dnsmasq.service` and `thinclient-http.service` into
      `/etc/systemd/system/`;
   4. `systemctl daemon-reload && systemctl enable --now thinclient-dnsmasq thinclient-http`.
   The images get an nginx of their own on their own port; a web server already on the host is not touched.
5. **The PC:** in the firmware, network boot first (legacy PXE, or UEFI with Secure Boot off); a wired cable; a
   Bluetooth adapter (built in or USB) for the phone sign-in. A PC that should keep starting its own system puts its
   disk before the network in the firmware's boot order.
6. **Check:** the PC shows the Desk full-screen, a passkey sign-in from a phone works, a test page prints on each printer, and
   after a restart the browser is empty again.

## 3. The workflow

- **Every morning:** a person switches the PC on. In under a minute (plus the download: about 4 s on a 1 Gbit/s
  network, 35 s on 100 Mbit/s) the Desk is on the screen. They sign in with the passkey on their phone: the PC shows a QR code, the phone scans it and must be near
  (Bluetooth).
- **During the day:** only the browser exists. Closing it (Alt+F4) opens a fresh, empty one. Pages outside the
  allowed hosts show "blocked by administrator".
- **Printing:** the browser's print dialog lists the office printers. A printer that was asleep when the PC
  started is listed but refuses jobs with "The printer has not answered yet"; the PC tries again every
  `printer_retry_seconds` (60) and the printer works as soon as it answers.
- **Leaving:** switching off or restarting the PC ends every session on it and forgets everything.
- **A new image** (security fix, changed printer): the operator builds, tries, and with the owner's go switches the
  link; every PC gets it at its next start. Rolling back is switching the link back.
- **A PC that does not start:** the table in the SOP, by what the screen shows.

## 4. The rules (logic)

- Thin clients run **Debian 13**, cut down and built by us (owner, 2 December 2026, "debian as recommended";
  decision log). Alpine is the alternative on record.
- **Kiosk only**, "browser in kiosk mode, nothing else" (owner, 2 December 2026): no shell, no console, no login
  prompt, an unprivileged user without a password, the browser's profile wiped at every start.
- At the office the PCs start from the **phone system's server**; a **proxy-DHCP** answers only the boot request and
  the **ISP's router stays untouched** (owner, 2 December 2026). Branches use their router's boot server (P48).
- ~~Passkeys by the phone's QR code or a USB security key~~ (2 December 2026), replaced the same day:
- **Sign-in by the person's phone only** (owner, 2 December 2026): a USB security key "is not an option. it can be
  exchanged more easily than a personal phone". Chromium's phone sign-in (QR code, then Bluetooth nearness).
  Enforcing "phone only" belongs to the **sign-in service**, not the thin client: the thin client cannot tell a key
  from a phone. A separate item for the owner: restrict the passkeys the sign-in service accepts (for example
  authentik's WebAuthn settings for allowed authenticator types). Not changed here.
- **Bluetooth firmware for all common chips** (owner, 2 December 2026: "add firmware for all common chips, intel
  mediatek broadcom"): Realtek, Intel, MediaTek, Qualcomm/Atheros and the Broadcom chips Debian ships; nothing from
  outside Debian.
- **Every office PC** that starts from the network gets the thin client, not only one trial PC (owner, 2 December
  2026: "dont limit to 1 trial pc"). A PC opts out by starting from its disk first.
- **The test site for now** (owner, 2 December 2026): the thin clients open the test Desk; production follows when
  the owner says so.
- **Printers by fixed address, driverless** (IPP Everywhere), not by discovery; HP's own drivers only if driverless
  provably fails, and then the owner decides (owner, 2 December 2026).
- The office's addresses, the Desk address and the printers are **private**: they are only in the private profile
  (working agreements, client identity).
- **No extra font pack** (owner, 2 December 2026): Indian, Chinese and Japanese scripts show as boxes. If they are
  needed later, `extra_packages` adds a font (for example `fonts-noto-core`, about 20 MB) without a code change.
- **The private network and a support screen in every image** (owner, 6 and 7 December 2026, P194; "i decided
  against switchable"): the image joins the private network as `tag:thinclient` with a single-use key, and an
  administrator's device reaches its screen over VNC. ~~No VNC password; the tag is the only gate~~ (6 December 2026),
  replaced on 7 December 2026 (owner: "go for both"):
- **A support session needs the person's consent** (owner, 7 December 2026). No VNC password: a connection starts only
  after the person at the thin client accepts "Support wants to see your screen: Accept / Decline"; a banner with **End
  now** shows while it runs; declined or unanswered is refused; every request and answer is logged (who, device, when,
  the answer). The tag (`tag:admin` only) and the private network stay the outer gates. Why: the person is the lock and
  it protects their privacy; a password in a disk image would be copied everywhere. Accepted trade-off: nobody can look
  at a thin client nobody is sitting at; for those the answer is a reload of the image.
- **The image holds no operational values; they come from a signed settings file** (owner, 7 December 2026): the image
  carries only the file's address and the public key that signs it. The Desk, hosts, printers, control server, consent
  rules and update address are in the file, fetched at every start and every few minutes, applied only with a good
  signature, the last good copy kept; a rebuild is needed only for software, the settings address or the signing key.
  The per-device network key is never in the file or the image. A stick keeps its node's state, so the key is used once and removed; a lost or retired
  stick's node is removed by an administrator.
- **In-memory boot with Debian's live-boot**, not mkosi: the system stays compressed in memory (decision log,
  "Thin clients: the first image").

## 5. In the code

`integrations/thinclient/` (README: every setting with its default and range):

| File | What it does |
|:--|:--|
| `thinclient.py` | Checks the profile (defaults in `DEFAULTS`, ranges in `check_profile`) and renders the files below |
| `build.sh`, `customize.sh`, `build_in_container.sh` | The build: mmdebstrap from a pinned Debian snapshot, our files, kiosk user, masks, initramfs, squashfs |
| `rootfs/etc/systemd/system/thinclient-kiosk.service` | cage and the browser for the user `kiosk`, restarted when it ends |
| `templates/thinclient-browser.template` | The browser's flags; the profile wiped at every start |
| `rootfs/usr/local/sbin/thinclient-printers` (+ timer) | The printer queues from the profile; placeholders that refuse jobs until a printer answers |
| `templates/dnsmasq-thinclient.conf.template` | Proxy-DHCP and TFTP; never hands out addresses (tested) |
| `templates/nginx-thinclient.conf.template` | The images over HTTP, for the office network only |
| `templates/boot.ipxe.template` | iPXE: kernel, start-up image, `fetch=` of the system image; retries |
| `qemu_netboot_test.sh` | The virtual office network and QEMU boot test |
| `rootfs/usr/local/sbin/thinclient-tailnet` (+ `thinclient-tailscaled`, `thinclient-tailnet` services) | The private-network node: state in the stick's vault sealed to the PC's TPM 2.0, join with the single-use key once, the approval page for a moved or expired stick, the VNC firewall rule (P194) |
| `build_desktop.sh`, `desktop_in_container.sh`, `templates/desktop-grub.cfg`, `windows/` | An office desktop without a stick: the bundle and the Windows install and uninstall scripts (P195; SOP "Office desktop without a stick") |
| `integrations/headscale/approve-thinclient.sh`, `expire_thinclients.py` | On the control server: approve a waiting stick by its code; thin-client nodes expire after `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (30, 1 to 365) (P194) |
| `rootfs/usr/local/sbin/thinclient-vnc-gate` (+ `thinclient-vnc.service`) | The consent gate on the private-network address only: asks the person, logs, then joins the connection to wayvnc (P194) |
| `rootfs/usr/local/sbin/thinclient-vnc` | wayvnc as the kiosk user on a private socket, started by the gate only after consent |
| `rootfs/usr/share/thinclient/consent-extension/`, `thinclient-consent-host` | The prompt and banner over the page (our extension, the only one allowed), and its native-messaging link to the gate |
| `rootfs/usr/local/lib/thinclient/tcsettings.py`, `rootfs/usr/local/sbin/thinclient-settings` (+ two services) | The signed settings file: checks, signature (gpgv), last good copy, serial, what each setting becomes on the PC |
| `sign_settings.py` | Makes and signs the settings file from the profile |

Settings (all in the private profile; defaults and ranges in the module README): `desk_url`, `allowed_hosts`,
`language`, `timezone`, `keyboard_layout`, `ntp_servers`, `display_scale`, `silent_printing`, `bluetooth`,
`printers`, `default_printer`, `printer_retry_seconds` (60, 15 to 3600), `time_wait_seconds` (15, 0 to 120),
`debian.*`, `firmware_packages`, `extra_packages`, `compression`, `drop_module_dirs`, `boot.*`, `tailnet.login_server`
("" = never joins), `tailnet.hostname_prefix` (`thinclient`), `tailnet.vnc_port` (5900, 1024 to 65535). The operator
changes them through the private profile and a new image; the owner decides on printers, hosts and packages.
**With `settings.url` (P194)** the operational ones (`desk_url`, `allowed_hosts`, `language`, `keyboard_layout`,
`display_scale`, `silent_printing`, `printers`, `default_printer`, `printer_retry_seconds`, `update_url`,
`update_max_kbps`, `tailnet.*`, and the new `support.consent_timeout_seconds` (30, 10 to 120),
`support.max_session_minutes` (60, 5 to 480) and `settings_interval_minutes` (5, 1 to 60)) go into the signed file
instead (`sign_settings.py`); a change needs a new signed file, not a new image (SOP, "The signed settings file").
Refusals logged by the thin client: a bad signature, a value out of range, an older serial; the last good copy stays.

A stick moved to another PC, or whose node expired, shows "This stick needs an administrator's approval" and a code;
the administrator approves it with one command (SOP `thin-client-image.md`, steps 8 and 9; owner, 7 December 2026;
an admin screen for it comes with P196).

Tests: `tests/test_thinclient.py`, `tests/test_thinclient_tailnet.py`, `tests/test_headscale_expiry.py`,
`tests/test_thinclient_consent.py`, `tests/test_thinclient_settings.py` (P194).

**Downloads and the way home (P190, 5 December 2026):** a person's downloads are saved into their Drive folder
`Downloads` (see the Desk guide); the browser shows no login box; **Alt+Home** returns to the Desk from any page (the
browser's home page is the Desk). If a page ever fills the screen with no way back, tell the person to press Alt+Home.

## 6. SOPs and related guides

- SOP: [thin-client image](../sop/thin-client-image.md) (build, try, roll out, roll back, a PC that will not start).
- Guides: [Sign-in](sign-in.md) (passkeys), [The Desk](desk-portal.md).
- Work items: P166 (thin clients), P167 (the phone system's server), P48 (branch routers).
