#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Set up the thin client on a Windows office desktop, without a stick (P195, owner 7 December 2026).

.DESCRIPTION
  Run from the bundle folder, in PowerShell as administrator:  .\install-thinclient.ps1
  1. Checks: UEFI, the bundle's checksums, room to shrink C:, no other Linux boot files on the EFI partition.
  2. Suspends BitLocker for the next restart only (a changed boot order may otherwise ask for the recovery key).
  3. Shrinks C: by -PartitionMB (default 2048) and makes one FAT32 partition, label TC_DATA, without a drive letter.
     It holds the system files and the node's vault file. Nothing on C: is touched.
  4. Copies Debian's Microsoft-signed shim and signed grub to the EFI partition (\EFI\thinclient, the menu in
     \EFI\debian\grub.cfg), so Secure Boot stays on.
  5. Adds a firmware boot entry "Thin client" and puts it first. The menu shows "Thin client" and "Windows"; the thin
     client starts after a few seconds. A scheduled task puts the entry first again if a Windows update moves it.
  The first start shows "This stick needs an administrator's approval" and a code: the administrator approves it on the
  private network's server (approve-thinclient.sh CODE). Undo everything with .\uninstall-thinclient.ps1.

.PARAMETER PartitionMB
  Size of the thin client's partition, taken from the end of C: (default 2048, 1024 to 8192).
.PARAMETER WhatIf
  Show what would be done; change nothing.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param([ValidateRange(1024, 8192)][int]$PartitionMB = 2048)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$espType = '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}'
$taskName = 'ThinClientBootOrder'
$marker = '# thinclient-desktop'
function Say($text) { Write-Host "[thin client] $text" }

# ---- 1. checks (nothing changes yet) ----
if (Test-Path $state) { throw "The thin client is already set up on this PC ($state). Run uninstall-thinclient.ps1 first." }
$uefi = $true
try { $secureBoot = Confirm-SecureBootUEFI } catch [System.PlatformNotSupportedException] { $uefi = $false } catch { $secureBoot = $false }
if (-not $uefi) { throw 'This PC starts in legacy BIOS mode: the thin client needs UEFI. Use a stick, or switch the PC to UEFI first.' }
Say ("Secure Boot is " + $(if ($secureBoot) { 'on (the signed shim is used)' } else { 'off' }))

Say 'Checking the bundle against SHA256SUMS'
foreach ($line in Get-Content (Join-Path $here 'SHA256SUMS')) {
  if (-not $line.Trim()) { continue }
  $hash, $rel = $line -split '\s+', 2
  $file = Join-Path $here ($rel.Trim() -replace '/', '\')
  if (-not (Test-Path $file)) { throw "Missing from the bundle: $rel" }
  if ((Get-FileHash -Algorithm SHA256 $file).Hash.ToLower() -ne $hash.ToLower()) { throw "Damaged file in the bundle: $rel" }
}
$need = (Get-ChildItem (Join-Path $here 'live') | Measure-Object -Sum Length).Sum + 160MB
if ($need -gt ($PartitionMB * 1MB)) { throw "The partition is too small for this system: use -PartitionMB $([math]::Ceiling($need / 1MB) + 64)" }

$c = Get-Partition -DriveLetter C
$disk = Get-Disk -Number $c.DiskNumber
if ($disk.PartitionStyle -ne 'GPT') { throw 'The system disk is not GPT: not supported.' }
$supported = Get-PartitionSupportedSize -DriveLetter C
$newSize = $c.Size - [int64]$PartitionMB * 1MB
if ($newSize -lt $supported.SizeMin) {
  throw "C: cannot give up $PartitionMB MB (Windows can shrink it to $([math]::Round($supported.SizeMin / 1GB, 1)) GB at most). Free some space, or run Disk Cleanup, then try again."
}
$esp = Get-Partition -DiskNumber $c.DiskNumber | Where-Object { $_.GptType -eq $espType } | Select-Object -First 1
if (-not $esp) { throw 'No EFI system partition on the system disk.' }

$letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
& mountvol "$($letter):" /S
try {
  $cfg = "$($letter):\EFI\debian\grub.cfg"
  if ((Test-Path $cfg) -and -not ((Get-Content $cfg -TotalCount 1) -like "$marker*")) {
    throw 'The EFI partition already has a Debian boot menu (another Linux on this PC): not touched. Use a stick instead.'
  }
  $free = (Get-CimInstance Win32_Volume -Filter "DriveLetter='$($letter):'" -ErrorAction SilentlyContinue).FreeSpace
  if ($free -and $free -lt 20MB) { throw 'The EFI partition has less than 20 MB free.' }
} finally {
  & mountvol "$($letter):" /D
}

if (-not $PSCmdlet.ShouldProcess('this PC', 'set up the thin client')) { return }

# ---- 2. BitLocker: suspended for the next restart only ----
$bl = Get-BitLockerVolume -MountPoint 'C:' -ErrorAction SilentlyContinue
if ($bl -and $bl.ProtectionStatus -eq 'On') {
  Say 'BitLocker is on: suspending it for the next restart only (it resumes by itself)'
  Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null
}

# ---- 3. the thin client's partition ----
Say "Shrinking C: by $PartitionMB MB"
Resize-Partition -DriveLetter C -Size $newSize
$c = Get-Partition -DriveLetter C
$offset = [int64][math]::Ceiling(($c.Offset + $c.Size) / 1MB) * 1MB
$part = New-Partition -DiskNumber $c.DiskNumber -Offset $offset -Size ([int64]($PartitionMB - 1) * 1MB) -AssignDriveLetter
$vol = Format-Volume -Partition $part -FileSystem FAT32 -NewFileSystemLabel 'TC_DATA' -Confirm:$false
$part = Get-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber
$d = "$($part.DriveLetter):"
Say "Copying the system files to the TC_DATA partition ($d)"
New-Item -ItemType Directory -Force "$d\live" | Out-Null
Copy-Item (Join-Path $here 'live\*') "$d\live\"
Copy-Item (Join-Path $here 'version') "$d\version"
# The vault file: zeros here; the thin client makes it an encrypted vault at its first start, bound to this PC.
& fsutil file createnew "$d\vault.img" 67108864 | Out-Null
Set-Content -Path "$d\wifi-name" -Value '' -NoNewline
Remove-PartitionAccessPath -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -AccessPath "$d\"
Set-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -NoDefaultDriveLetter $true

# ---- 4. boot files on the EFI partition ----
$letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
& mountvol "$($letter):" /S
try {
  $e = "$($letter):"
  if ((Test-Path "$e\EFI\debian\grub.cfg") -and -not ((Get-Content "$e\EFI\debian\grub.cfg" -TotalCount 1) -like "$marker*")) {
    throw 'The EFI partition already has a Debian boot menu (another Linux on this PC): not touched. Use a stick instead.'
  }
  New-Item -ItemType Directory -Force "$e\EFI\thinclient", "$e\EFI\debian" | Out-Null
  Copy-Item (Join-Path $here 'efi\shimx64.efi'), (Join-Path $here 'efi\mmx64.efi'), (Join-Path $here 'efi\grubx64.efi') "$e\EFI\thinclient\"
  Copy-Item (Join-Path $here 'efi\grub.cfg') "$e\EFI\debian\grub.cfg"
} finally {
  & mountvol "$($letter):" /D
}

# ---- 5. the firmware boot entry, first in the order ----
$copy = & bcdedit /copy '{bootmgr}' /d 'Thin client'
$guid = [regex]::Match(($copy -join ' '), '\{[0-9a-fA-F-]{36}\}').Value
if (-not $guid) { throw "bcdedit did not return a new entry: $copy" }
& bcdedit /set $guid path '\EFI\thinclient\shimx64.efi' | Out-Null
& bcdedit /set '{fwbootmgr}' displayorder $guid /addfirst | Out-Null
$action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\bcdedit.exe" -Argument "/set {fwbootmgr} displayorder $guid /addfirst"
$trigger = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -User 'SYSTEM' -RunLevel Highest -Force | Out-Null

New-Item -ItemType Directory -Force $stateDir | Out-Null
@{ entry = $guid; disk = $part.DiskNumber; partition_offset = $part.Offset; partition_size = $part.Size
   partition_mb = $PartitionMB; installed = (Get-Date).ToString('s'); version = (Get-Content (Join-Path $here 'version')) } |
  ConvertTo-Json | Set-Content $state
Say "Done. Restart the PC: it starts the thin client after a few seconds (choose Windows in the menu to start Windows)."
Say 'At the first start the screen shows a code: give it to the administrator, who approves the PC.'
