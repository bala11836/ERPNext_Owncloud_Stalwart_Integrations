# Looking inside a thin client

**Status:** draft, applies when built (P287): built and tried on the test site's virtual PCs; on production once the
update carrying it is released and the admin keys are in the signed thin-client settings · **Owner of this SOP:** admin ·
**Last reviewed:** 17 December 2026

## Purpose

When a thin client misbehaves (it will not install from Windows, it does not start from its own disk, it sends no
report), the admin needs to see what the PC is and what happened on it without asking the person at the PC for model
numbers, screenshots or logs. The look inside gives that over the private network, read-only, on request: the PC's
make, model, board and firmware, a fresh support report, the disk controllers and their mode (AHCI, Intel RST, Intel
VMD), the disks and partitions, the firmware's boot entries, the last lines of the thin client's services, and the
Windows installer's own notes from the PC's Windows partition.

Owner, 17 December 2026: "you should be able to probe and see inside without waiting forever"; "you should be able to
pull whatever you need on the private network. the best i can do is boot off usb.key and give you the code".

## Who

- **The person at the PC:** starts the PC from a thin-client stick and reads out the approval code, as for any new PC.
  Nothing else.
- **The admin** (System Manager, on an admin machine on the private network): approves the PC, runs the look inside,
  reads the answer, decides the next step.
- **The operator:** keeps the admins' public keys in the deployment profile (`diagnostics.admin_keys`) and the P287
  rule in the private network's policy.

## When

- A PC fails to install, fails to start the thin client, or behaves differently from the others.
- A PC sends no support report, or its report leaves a question open.
- Before telling anyone to change a PC's firmware settings (for example Intel RST to AHCI): look first.

## Steps

1. **Once, per admin:** make a key on the admin machine (`ssh-keygen -t ed25519`), give the operator the `.pub` line
   (one line: `ssh-ed25519 AAAA... name`). Never give the private key file. The operator adds it to
   `diagnostics.admin_keys` and signs and publishes the thin-client settings.
2. **The PC joins:** the person starts it from the stick; the admin approves the code (SOP
   [Approving a thin client](thin-client-approval.md)). The look inside answers once the PC has its settings (a minute
   or two after the approval).
3. **Find its private-network address** on the control server's node list (`headscale nodes list`, the `100.x.y.z`
   address of the node just approved).
4. **Look inside**, from the admin machine:
   `python3 integrations/thinclient/admin/thinclient-diagnose.py 100.x.y.z --key ~/.ssh/id_ed25519 --out pc.txt`.
   Only some parts: `--sections hardware,storage,disks,boot,windows`; more log lines: `--lines 2000`.
5. **Read it.** First `the PC` (make, model, firmware), then `disk controllers and storage mode`: a controller marked
   `WITHOUT A DRIVER`, or "NVMe disks remapped behind it are hidden", means this system cannot see that PC's disk, so
   an install on it cannot start. Then `Windows installer files`: `install-checks.txt` (what the installer found) and
   `install.json` (the stage it reached), and `firmware boot entries`.
6. **Keep the answer** with the work item in the private records (it holds no secrets, but it names the PC's
   hardware: private records only, never a public pull request).

## What is checked and recorded

- The answer names the node; check it is the PC meant.
- The thin client logs every request with the source and the key's comment; its next support report carries the
  lines. A request the admin did not make is an incident.

## When it goes wrong

| What the script says | What it means | Next step |
|:--|:--|:--|
| `could not connect` / time-out | The admin machine is not on the private network, the PC has not joined, or the PC has no admin key in its settings yet | Check the admin machine's private-network connection; check the node is online; wait a minute after the approval |
| `refused (403): not signed by an admin key` | The key used is not in `diagnostics.admin_keys` | Use the right key, or have the operator add it |
| `refused (403): signed for another thin client` | The address is another PC's | Check the node list |
| `refused (403): the challenge is unknown, used or too old` | More than two minutes passed between the two steps, or a request was replayed | Run the script again |
| `busy (429)` | Another request is being answered | Try again in a minute |
| `windows`: `encrypted with BitLocker: not readable here` | The Windows partition is encrypted | The installer's notes cannot be read from the thin client; read them in Windows (`C:\ProgramData\ThinClient`) |

## Related

- Guide: [Thin clients](../guides/thin-clients.md), section 13.
- Module: `integrations/thinclient/README.md`, "The admin's look inside".
- Work item: P287.

Written with AI assistance (Claude Code).
