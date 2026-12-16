# Removing Windows or Linux from a thin-client PC

**Status:** draft, applies when released (P266; built and unit-tested 16 December 2026, the virtual-PC test follows
with the next thin-client update) · **Owner of this SOP:** operator · **Last reviewed:** 16 December 2026

## Purpose

A PC that has the thin client next to Windows (or Linux) can drop that other system from its own start menu: **"Remove
Windows from this PC"** (named after the system found: "Remove Linux from this PC", "Remove Windows 10 from this PC"
when there are two Windows). It erases that system and everything stored in it, for good; the thin client stays and
keeps working, with its approval and settings. Whether the other system and its files are still needed is a person's
decision that no code can make, so this SOP exists (owner, 15 December 2026: "this is such a dangerous task. pl add
multiple warnings.. atleast make the user type ERASE two times. tell him this can't be undone").

Use "Remove the thin client from this PC" instead when the PC should go back to Windows only.

## Who

- **Operator** (IT or support): checks, backs up, runs the removal, checks the restart.
- **The PC's last user or their manager:** confirms in writing that nothing more is needed from the other system.

## When

When a PC set up next to Windows is to be a thin client only, for example after its users have moved all their files
to the Drive.

## Before you start

1. Ask the PC's last user or their manager whether anything on Windows is still needed (files, a program, a licence
   key). Record their answer and the date in the PC's support ticket.
2. Copy what is still needed to the Drive (start Windows from the start menu: hold Space, choose "Windows").
3. Note the PC's name and its version (`thinclient-stick status` in the support report).

## Steps

1. Restart the PC and hold **Space** (or Shift) until the menu shows.
2. Choose **"Remove Windows from this PC"** (the line names the system to be removed; with two systems, check it is the
   right one).
3. Read the warning; type **ERASE** and press Enter. Read the last check; type **ERASE** again and press Enter. Any
   other answer, or Enter alone, stops with nothing changed.
4. Wait about a minute ("Removing Windows… Don't switch off the PC."). On **"Done. Windows is removed."** press Enter:
   the PC restarts into the thin client.
5. After the restart, check that the thin client is approved and works, and (after a minute and a half, once the start
   is marked good) that the start menu shows only **Thin Client · Make a new stick · Reset this thin client**.
6. Record in the ticket: date, PC, version, what was removed, who agreed.

## What it removes and keeps

- Removed: the system's partition; with the last Windows also the disk's recovery and reserved partitions, Windows'
  boot files and its firmware start entry. For Linux: its own partitions, its boot folder and start entry.
- Kept: the thin client's partitions, settings, approval and saved Wi-Fi. Other data partitions (a D: drive) are not
  removed. The freed space stays unused.

## When it goes wrong

- **"Windows could not be removed. The thin client still works."**: press Enter; the PC restarts into its start menu.
  Choose Thin Client. Send a support report: the reason is in it (`make-stick.log`). Partitions that changed since the
  menu was written, a mounted partition or a disk without GPT stop the removal before anything is changed; a failure
  half-way may have removed part of the system (the other system will then no longer start).
- **The menu still shows "Windows" after the removal:** the menu is rewritten at the first good start (a minute and a
  half after the kiosk is up); restart once more.
- **The wrong system was removed:** it cannot be undone. Restore from the user's backup.

Written with AI assistance (Claude Code).
