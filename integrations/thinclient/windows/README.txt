THIN CLIENT ON AN OFFICE DESKTOP, WITHOUT A STICK (P195)

Written with AI assistance (Claude). Full steps: docs/sop/thin-client-image.md, "Office desktop without a stick".

What it does
- Takes 2 GB from the end of C: for one partition (TC_DATA). Nothing on C: is changed.
- Puts the signed boot files on the EFI partition and a boot entry first, named in the bundle's boot-name file
  (the deployment's own name). A menu offers that name (starts after a few seconds) and "Windows".
- At the first start the screen shows a code: the administrator approves the PC on the private network's server.

Before you start
1. Back up anything important on the PC. Have the BitLocker recovery key at hand (Microsoft account or IT record).
2. Sign in to Windows as an administrator. Close other programs.

Set up
1. Copy this whole folder to the PC (or run it from the USB stick).
2. Right-click install.cmd and choose "Run as administrator". It runs install-thinclient.ps1 with this build's
   fingerprint (the SHA-256 of SHA256SUMS, written into install.cmd when the bundle was built). Compare the
   fingerprint it prints with the one in the release record or the administrator's message: install.cmd sits in
   the same folder, so on its own it catches a damaged copy, not a changed one.
   (By hand: PowerShell as administrator, Set-ExecutionPolicy -Scope Process Bypass, then
   .\install-thinclient.ps1 -SumsSha256 <fingerprint>.)
   The setup also turns off Windows' Fast startup, so the Wi-Fi card works in the thin client; the uninstall puts
   it back. If a step fails, the script undoes what it made and stops: the PC is as before.
3. Restart. The thin client starts. Give the code on the screen to the administrator.

Upgrade a PC that already has the thin client
- Run the new bundle's install.cmd as administrator, as above. It does not refuse: it copies the new version next to
  the one in use, replaces the boot files and the menu, and the next start tries the new version. If it does not
  start twice, the PC goes back to the version before by itself. No new approval: the PC keeps its vault.
- PCs set up with this bundle or later also take new versions over the network by themselves, like the sticks.

Undo
- Start Windows (choose "Windows" in the menu), then as administrator: .\uninstall-thinclient.ps1

If something goes wrong
- BitLocker asks for the recovery key: type it in. The script suspends BitLocker for one restart, but some PCs still ask.
- The PC goes straight to Windows: Secure Boot may refuse the boot files. In the PC's firmware setup allow
  "Microsoft 3rd-party UEFI CA" (sometimes "Allow Microsoft UEFI CA"), or use a stick.
- The setup stopped part-way (power cut, crash): start Windows and run .\uninstall-thinclient.ps1; it undoes only
  what was made.
- After a Windows update the PC starts Windows again: start Windows once; a task puts the thin client first again.
