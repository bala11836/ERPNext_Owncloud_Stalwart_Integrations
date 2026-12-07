THIN CLIENT ON AN OFFICE DESKTOP, WITHOUT A STICK (P195)

Written with AI assistance (Claude). Full steps: docs/sop/thin-client-image.md, "Office desktop without a stick".

What it does
- Takes 2 GB from the end of C: for one partition (TC_DATA). Nothing on C: is changed.
- Puts the signed boot files on the EFI partition and a "Thin client" boot entry first. A menu offers
  "Thin client" (starts after a few seconds) and "Windows".
- At the first start the screen shows a code: the administrator approves the PC on the private network's server.

Before you start
1. Back up anything important on the PC. Have the BitLocker recovery key at hand (Microsoft account or IT record).
2. Sign in to Windows as an administrator. Close other programs.

Set up
1. Copy this whole folder to the PC (or run it from the USB stick).
2. Start PowerShell as administrator, go to the folder, and run:
     Set-ExecutionPolicy -Scope Process Bypass
     .\install-thinclient.ps1 -SumsSha256 <the value from the release record>
   (the SHA-256 of SHA256SUMS; read it from the release record, not from this folder).
   If a step fails, the script undoes what it made and stops: the PC is as before.
3. Restart. The thin client starts. Give the code on the screen to the administrator.

Undo
- Start Windows (choose "Windows" in the menu), then as administrator: .\uninstall-thinclient.ps1

If something goes wrong
- BitLocker asks for the recovery key: type it in. The script suspends BitLocker for one restart, but some PCs still ask.
- The PC goes straight to Windows: Secure Boot may refuse the boot files. In the PC's firmware setup allow
  "Microsoft 3rd-party UEFI CA" (sometimes "Allow Microsoft UEFI CA"), or use a stick.
- The setup stopped part-way (power cut, crash): start Windows and run .\uninstall-thinclient.ps1; it undoes only
  what was made.
- After a Windows update the PC starts Windows again: start Windows once; a task puts the thin client first again.
