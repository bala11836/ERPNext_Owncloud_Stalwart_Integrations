# Thin clients

## 1. What it is for, and who uses it

Office desks that need only the Desk get a PC **without a disk**. At every start it loads a small Debian system
from the office network into memory and shows one full-screen browser on the Desk. Nothing is kept on the PC; a
restart gives a clean machine. People sign in with their passkey (phone by QR code, or a USB security key) and
print to the office printers.

| Role | Uses it for |
|:--|:--|
| Office staff | the Desk, mail, Drive and chat in the browser; printing |
| Operator | building, trying and rolling out images; the boot server |
| Owner | the go for a new image on the office's PCs; printers, browser rules and packages |

*Status: trial (P166). Built and booted in a virtual machine on the test VM; the office's boot server and the trial
PC are not set up yet.*

## 2. Setting it up from scratch

1. **Private profile:** copy `integrations/thinclient/profile.example.json` into the operations repository's
   deployment profiles and fill in:
   - `desk_url` (the Desk's https address) and, if sign-in, mail, Drive or chat are on another domain, `allowed_hosts`;
   - `printers` (name, address, model, place for each; give each printer a DHCP reservation first) and
     `default_printer`;
   - `boot.server` (the boot server's office address), `boot.subnet` (the office network);
   - `boot.dnsmasq_tftp` `false` if the boot server already runs a TFTP server (the phones') for that folder;
   - `boot.allowed_macs` if only listed PCs may start this way.
2. **Build** on a Linux host with Docker: `sudo integrations/thinclient/build_in_container.sh --profile <profile>
   --out <folder>` (about 7 minutes, 4 GB of disk).
3. **Try** the same commit with the test profile in the virtual machine (`qemu_netboot_test.sh`, BIOS and UEFI),
   as in the SOP.
4. **Boot server** (a Linux server on the office network; the office router is not changed):
   1. `<folder>/tftp/undionly.kpxe` and `ipxe.efi` into `boot.tftp_root` (default `/srv/thinclient/tftp`);
   2. `<folder>/<version>/` into `boot.http_root/<version>/` (default `/srv/thinclient/http`), and the link
      `boot.http_root/boot.ipxe` to `<version>/boot.ipxe`;
   3. `server/nginx-thinclient.conf` included in the nginx server on port 80 of the office address;
   4. `server/dnsmasq-thinclient.conf` to `/etc/thinclient/`, `server/thinclient-dnsmasq.service` to
      `/etc/systemd/system/`, then `systemctl enable --now thinclient-dnsmasq`.
5. **The PC:** in the firmware, network boot first (legacy PXE, or UEFI with Secure Boot off); a wired cable; a USB
   Bluetooth adapter if people sign in with their phone.
6. **Check:** the PC shows the Desk full-screen, a passkey sign-in works, a test page prints on each printer, and
   after a restart the browser is empty again.

## 3. The workflow

- **Every morning:** a person switches the PC on. In under a minute (plus the download: about 4 s on a 1 Gbit/s
  network, 35 s on 100 Mbit/s) the Desk is on the screen. They sign in with their passkey.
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
- **Passkeys** by the phone's QR code (Bluetooth on the PC) or a USB security key; nothing else to build (owner,
  2 December 2026).
- **Printers by fixed address, driverless** (IPP Everywhere), not by discovery; HP's own drivers only if driverless
  provably fails, and then the owner decides (owner, 2 December 2026).
- The office's addresses, the Desk address and the printers are **private**: they are only in the private profile
  (working agreements, client identity).
- **No extra font pack** (owner, 2 December 2026): Indian, Chinese and Japanese scripts show as boxes. If they are
  needed later, `extra_packages` adds a font (for example `fonts-noto-core`, about 20 MB) without a code change.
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

Settings (all in the private profile; defaults and ranges in the module README): `desk_url`, `allowed_hosts`,
`language`, `timezone`, `keyboard_layout`, `ntp_servers`, `display_scale`, `silent_printing`, `bluetooth`,
`printers`, `default_printer`, `printer_retry_seconds` (60, 15 to 3600), `time_wait_seconds` (15, 0 to 120),
`debian.*`, `firmware_packages`, `extra_packages`, `compression`, `drop_module_dirs`, `boot.*`. The operator
changes them through the private profile and a new image; the owner decides on printers, hosts and packages.

Tests: `tests/test_thinclient.py`.

## 6. SOPs and related guides

- SOP: [thin-client image](../sop/thin-client-image.md) (build, try, roll out, roll back, a PC that will not start).
- Guides: [Sign-in](sign-in.md) (passkeys), [The Desk](desk-portal.md).
- Work items: P166 (thin clients), P167 (the phone system's server), P48 (branch routers).
