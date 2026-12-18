#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Remove the thin client from a Windows office desktop (P195): the boot entry, the scheduled task, the boot files on
  the EFI partition, the TC_DATA partition (wiped first, P218), and C: grows back to its old size. Run in PowerShell
  as administrator:
  .\uninstall-thinclient.ps1   (Windows must be started; start it from the menu's "Windows" entry).
  Afterwards delete the PC's node on the private network's server (headscale nodes delete -i <id>).
  A setup already removed from the stick (P218, 11 December 2026: the stick renamed the record
  install.json.removed-from-stick): only what Windows has to do itself is left, and done here: the boot entry's copy
  in Windows' store and the scheduled task removed, C: grown back, Fast startup as it was.
  A record that is empty or damaged (P271, 15 December 2026: an earlier try stopped and left install.json empty, and
  ConvertFrom-Json stopped the installer): what the earlier setup left is found on the disk instead (Find-Leftovers:
  a TC_DATA partition after C:, room taken from C:, our boot files on the EFI partition, our firmware entry), written
  as a new record (the damaged one is kept as install.json.damaged), and undone as usual. Fast startup stays as it is
  then: the record of how it was is lost.
.PARAMETER Survey
  Change nothing: return what an earlier setup left on this PC (used by install-thinclient.ps1 to show it).
.PARAMETER FromInstaller
  Run by install-thinclient.ps1: a failure is logged and handed back to it, and it shows the text.
.NOTES
  P296 (owner, 18 December 2026): a failure shows "The removal did not finish. Run it again to complete it." once
  something was changed (also when it finishes a removal started from the stick), and "It did not work. Nothing was
  changed." with "Run install.cmd again, or tell IT." when it stopped before any change. Never PowerShell's error: the
  details go to C:\ProgramData\ThinClient\install-errors.log. Progress lines say "the thin client's data", not TC_DATA.
  A PC whose Windows started its device encryption (BitLocker) on TC_DATA is removed too (see Wipe-TcData).
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param([switch]$Survey, [switch]$FromInstaller)
$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$taskName = 'ThinClientBootOrder'
$marker = '# thinclient-desktop'
function Say($text) { Write-Host "[thin client] $text" }
# P296 (18 December 2026): details that do not belong on the screen (what the wipe skipped, BitLocker on TC_DATA) go
# to the installer's log in the same folder.
$errorsLog = Join-Path $stateDir 'install-errors.log'
function Log($text) {
  try {
    New-Item -ItemType Directory -Force $stateDir | Out-Null
    Add-Content -Path $errorsLog -Value "$((Get-Date).ToString('s')) uninstall: $text"
  } catch { }
}
# P296: whether this run has changed anything yet (read by install-thinclient.ps1 too, after a failure handed back).
$global:ThinClientRemoveChanged = $false
function Changing { $global:ThinClientRemoveChanged = $true }
trap {
  $err = $_
  if ($FromInstaller) { break }   # install-thinclient.ps1 logs it and shows the text
  $line = "failed: $($err.Exception.Message)"
  if ($err.InvocationInfo) { $line += " | line $($err.InvocationInfo.ScriptLineNumber): $(([string]$err.InvocationInfo.Line).Trim())" }
  if ($err.ScriptStackTrace) { $line += " | $($err.ScriptStackTrace -replace '\r?\n', ' <- ')" }
  Log $line
  if ($global:ThinClientRemoveChanged) { Say 'The removal did not finish. Run it again to complete it.' }
  else { Say 'It did not work. Nothing was changed.'; Say 'Run install.cmd again, or tell IT.' }
  exit 2
}

$fromStick = $false
if ((-not (Test-Path $state)) -and (Test-Path "$state.removed-from-stick")) {
  # Removed from the stick: the boot files, the boot entry and TC_DATA are gone already.
  $state = "$state.removed-from-stick"; $fromStick = $true
  Say 'The thin client was removed from this PC with the stick: finishing what Windows has to do itself'
}
$xbootldrType = '{bc13c2ff-59e6-4262-a352-b275fd6f7172}'
$sdMark = '# thinclient-sdboot'

# The record, read safely (P271): $null when it is missing, empty, not JSON, or not one of our records (no disk).
function Read-Record($path) {
  try { $raw = [IO.File]::ReadAllText($path) } catch { return $null }
  if (-not $raw -or -not $raw.Trim()) { return $null }
  try { $r = $raw | ConvertFrom-Json } catch { return $null }
  if ($r -isnot [pscustomobject] -or -not $r.PSObject.Properties['disk']) { return $null }
  return $r
}

# What an earlier setup left on this PC, found on the disk (P271): a record to undo, as install-thinclient.ps1 writes
# one, with "found" listing what is there in words for the screen. Only what is certainly ours counts: a partition
# labelled TC_DATA or of systemd-boot's XBOOTLDR type after C: on C:'s disk, our marked boot files on the EFI partition,
# a firmware entry that starts \EFI\thinclient\shimx64.efi. C: grows back only over a TC_DATA right after it, or over
# unallocated room right after it of the size a setup takes (1 to 8 GB). Reads only; never throws.
function Find-Leftovers {
  $c = Get-Partition -DriveLetter C
  $r = [ordered]@{ stage = 'started'; disk = $c.DiskNumber; c_size_before = [int64]$c.Size; leftovers = $true
                   found = @() }
  $order = @('started', 'shrunk', 'partition', 'efi', 'entry')
  function Up($to) { if ($order.IndexOf($to) -gt $order.IndexOf($r.stage)) { $r.stage = $to } }
  $cEnd = [int64][math]::Ceiling(($c.Offset + $c.Size) / 1MB) * 1MB
  try {
    $tc = Get-Partition -DiskNumber $c.DiskNumber | Where-Object { $_.Offset -ge $cEnd } | Where-Object {
      $_.GptType -eq $xbootldrType -or (Get-Volume -Partition $_ -ErrorAction SilentlyContinue).FileSystemLabel -eq 'TC_DATA'
    } | Select-Object -First 1
  } catch { $tc = $null }
  if ($tc) {
    Up 'partition'
    $r.partition_offset = [int64]$tc.Offset
    $r.found += "partition|$([math]::Round($tc.Size / 1GB, 1))"
    if ($tc.Offset -eq $cEnd) { $r.c_size_before = [int64]($tc.Offset + $tc.Size - $c.Offset) }
  } else {
    try {
      $gap = [int64](Get-PartitionSupportedSize -DriveLetter C).SizeMax - [int64]$c.Size
      if ($gap -ge 1023MB -and $gap -le 8193MB) {
        Up 'shrunk'
        $r.c_size_before = [int64]$c.Size + $gap
        $r.found += "shrunk|$([math]::Round($gap / 1GB, 1))"
      }
    } catch { }
  }
  $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
  if ($letter) {
    & mountvol "$($letter):" /S 2>$null | Out-Null
    try {
      $e = "$($letter):"
      $ours = (Test-Path "$e\EFI\thinclient") -or (Test-Path "$e\EFI\thinclient-record") -or
              ((Test-Path "$e\EFI\debian\grub.cfg") -and ((Get-Content "$e\EFI\debian\grub.cfg" -TotalCount 1) -like "$marker*")) -or
              ((Test-Path "$e\loader\loader.conf") -and ((Get-Content "$e\loader\loader.conf" -TotalCount 1) -like "$sdMark*"))
      if ($ours) { Up 'efi'; $r.found += 'efi|' }
    } catch { } finally {
      & mountvol "$($letter):" /D 2>$null | Out-Null
    }
  }
  try {
    $blocks = ((& bcdedit /enum firmware /v) -join "`n") -split "`n\s*`n"
    $entry = $blocks | Where-Object { $_ -match '\\EFI\\thinclient\\shimx64\.efi' } | Select-Object -First 1
    if ($entry -and $entry -match '\{[0-9a-fA-F-]{36}\}') { Up 'entry'; $r.entry = $Matches[0]; $r.found += 'entry|' }
  } catch { }
  [pscustomobject]$r
}

if ($Survey) { return Find-Leftovers }
if (-not (Test-Path $state)) { throw "No thin client set up by install-thinclient.ps1 on this PC ($state is missing)." }
$s = Read-Record $state
if (-not $s) {
  # P271: the record of an earlier setup is empty or damaged. What it left is found on the disk and undone.
  Say 'The note of an earlier setup is damaged: removing what that setup left on this PC'
  $s = Find-Leftovers
  if ($fromStick) { $s.stage = 'started' }   # removed with the stick: only Windows' part is left
  Copy-Item -Force $state "$(Join-Path $stateDir 'install.json').damaged"
  $s | ConvertTo-Json | Set-Content $state
}
# A record from before the stages is a finished setup. A setup that stopped part-way has a stage, and only what that
# stage reached is undone: started (nothing on the disk), shrunk, partition, efi, entry, done.
$stage = if ($s.stage) { $s.stage } else { 'done' }
if ($stage -like 'regrow-*') { $stage = 'done' }   # a larger TC_DATA was being made (P222): the setup itself is complete
$order = @('started', 'shrunk', 'partition', 'efi', 'entry', 'done')
function Reached($name) { $order.IndexOf($stage) -ge $order.IndexOf($name) }
if (-not $PSCmdlet.ShouldProcess('this PC', "remove the thin client (setup stage: $stage)")) { return }

$bl = Get-BitLockerVolume -MountPoint 'C:' -ErrorAction SilentlyContinue
if ((Reached 'efi') -and $bl -and $bl.ProtectionStatus -eq 'On') {
  Say 'BitLocker is on: suspending it for the next restart only'
  Changing
  Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null
}

Say 'Removing the boot entry and the scheduled task'
if ($s.entry) {
  Changing
  & bcdedit /delete $s.entry | Out-Null
  & bcdedit /set '{fwbootmgr}' displayorder '{bootmgr}' /addfirst | Out-Null
}
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
  Changing
  Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
}

if ((Reached 'efi') -and -not $fromStick) {
  Say 'Removing the boot files from the EFI partition'
  $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
  & mountvol "$($letter):" /S
  try {
    $e = "$($letter):"
    Changing
    if (Test-Path "$e\EFI\thinclient") { Remove-Item -Recurse -Force "$e\EFI\thinclient" }
    # The copy of the record the stick reads (P218, 11 December 2026).
    if (Test-Path "$e\EFI\thinclient-record") { Remove-Item -Recurse -Force "$e\EFI\thinclient-record" }
    if ((Test-Path "$e\EFI\debian\grub.cfg") -and ((Get-Content "$e\EFI\debian\grub.cfg" -TotalCount 1) -like "$marker*")) {
      Remove-Item -Force "$e\EFI\debian\grub.cfg"
      if (-not (Get-ChildItem "$e\EFI\debian" -Force)) { Remove-Item -Force "$e\EFI\debian" }
    }
    # P223: systemd-boot's settings and our lines on the EFI partition (only ours: their first line is our mark)
    $files = @("$e\loader\loader.conf") + @(Get-ChildItem "$e\loader\entries" -Filter 'tc-*.conf' -File -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
    foreach ($f in $files) {
      if ((Test-Path $f) -and ((Get-Content $f -TotalCount 1) -like '# thinclient-sdboot*')) { Remove-Item -Force $f }
    }
    foreach ($dir in "$e\loader\entries", "$e\loader") {
      if ((Test-Path $dir) -and -not (Get-ChildItem $dir -Force)) { Remove-Item -Force $dir }
    }
  } finally {
    & mountvol "$($letter):" /D
  }
}

# TC_DATA is wiped before it is deleted (P218, owner's coordinator, 11 December 2026: nothing of the thin client stays
# in the freed space). Only inside the TC_DATA volume, never by raw writes to the disk that holds C:: TC_DATA gets a
# drive letter for a moment, each of its files is overwritten with zeros and deleted, then Windows' own
# "cipher /w" overwrites all of the volume's free space (0x00, 0xFF, then random), and the letter is removed. Only then
# is the partition deleted and C: grown back. If any step fails, the script stops before deleting the partition, says
# so, and leaves TC_DATA as it was (letter removed, hidden again), so it can be run again.
# P296 (18 December 2026, a laptop whose Windows had started its device encryption on TC_DATA while a setup that
# stopped at stage "partition" left it with a drive letter): the wipe opened BitLocker's own file
# 'System Volume Information\FVE2.{...}', Windows holds it open, and the removal stopped, again at every run. Now:
# - Windows' own folders on the volume (System Volume Information, which holds BitLocker's files, and $RECYCLE.BIN)
#   are not ours and are never opened; a file the system holds open is skipped and named in the log;
# - BitLocker on TC_DATA is read first (owner, 18 December 2026): when Get-BitLockerVolume reports that it has started
#   there (encrypting, encrypted, paused, decrypting, or locked), TC_DATA is not wiped: it is deleted as it is, since
#   it is removed anyway, and C: grows back. An encryption or decryption in progress is paused first, so it does not
#   race the delete. C:'s BitLocker is never touched here, but for the one-restart suspend above. The installer, since
#   P296, never leaves TC_DATA with a drive letter, so Windows' device encryption cannot start on it again.
$systemFolders = @('System Volume Information', '$RECYCLE.BIN')
function Wipe-Files([string]$root) {
  $count = 0
  $zeros = New-Object byte[] 1048576
  $listErrors = @()
  $files = foreach ($top in (Get-ChildItem -LiteralPath $root -Force)) {
    if ($systemFolders -contains $top.Name) { continue }
    if ($top.PSIsContainer) {
      Get-ChildItem -LiteralPath $top.FullName -Recurse -File -Force -ErrorAction SilentlyContinue -ErrorVariable +listErrors
    } else { $top }
  }
  foreach ($err in $listErrors) { Log "wipe: could not list $($err.TargetObject): $($err.Exception.Message)" }
  foreach ($file in $files) {
    $left = [int64]$file.Length
    try { $stream = [System.IO.File]::Open($file.FullName, 'Open', 'Write', 'None') }
    catch { Log "wipe: skipped $($file.FullName), held by the system: $($_.Exception.Message)"; continue }
    Changing
    try {
      while ($left -gt 0) { $n = [int][math]::Min($left, [int64]$zeros.Length); $stream.Write($zeros, 0, $n); $left -= $n }
      $stream.Flush($true)
    } finally { $stream.Close() }
    Remove-Item -LiteralPath $file.FullName -Force
    $count++
  }
  return $count
}
# A program's output, its error lines too, kept for the log and never on the screen; Windows PowerShell would stop at
# its first error line while $ErrorActionPreference is 'Stop'. $LASTEXITCODE is the program's.
function Run-Quiet([scriptblock]$program) {
  $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  try { & $program 2>&1 | ForEach-Object { [string]$_ } } finally { $ErrorActionPreference = $eap }
}
# BitLocker on the volume at $mount ("Z:"), or $null: Get-BitLockerVolume, which Windows' device encryption has too.
function Get-TcBitLocker([string]$mount) {
  try { Get-BitLockerVolume -MountPoint $mount -ErrorAction SilentlyContinue } catch { $null }
}
function Wipe-TcData($part, [string]$label) {
  $mb = [int64]($part.Size / 1MB)
  if (-not $label) {
    # A setup that stopped before the format: no file system, so nothing of the thin client was ever written there.
    # (A volume BitLocker has locked shows no label either: it is deleted as it is, as below.) Logged, not shown.
    Log 'TC_DATA has no file system label (never formatted, or locked by BitLocker): not wiped, deleted'
    return
  }
  $hidden = $part.IsHidden
  if ($hidden) { Set-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -IsHidden $false }
  $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
  if (-not $letter) { throw 'No free drive letter for TC_DATA, so it could not be wiped' }
  Add-PartitionAccessPath -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -AccessPath "$($letter):\"
  try {
    $bv = Get-TcBitLocker "$($letter):"
    if ($bv -and (([string]$bv.VolumeStatus -and [string]$bv.VolumeStatus -ne 'FullyDecrypted') -or [string]$bv.LockStatus -eq 'Locked')) {
      Log "TC_DATA has BitLocker ($($bv.VolumeStatus), protection $($bv.ProtectionStatus), $($bv.LockStatus)): not wiped, deleted as it is"
      if ([string]$bv.VolumeStatus -like '*InProgress') {
        Changing
        $paused = Run-Quiet { & manage-bde.exe -pause "$($letter):" }
        Log "manage-bde -pause: $($paused -join ' ')"
      }
      return
    }
    Say "Wiping the thin client's data ($mb MB): its files overwritten with zeros and deleted"
    $files = Wipe-Files "$($letter):\"
    Say "Wiping the free space of the thin client's data with Windows' cipher /w (zeros, ones, then random; this takes a few minutes)"
    Changing
    $out = Run-Quiet { & cipher.exe "/w:$($letter):\" }
    $code = $LASTEXITCODE
    if ($code -ne 0) {
      Log "cipher /w ended with code $($code): $(($out | Select-Object -Last 3) -join ' ')"
      throw "cipher /w ended with code $code"
    }
    Say "Wiped $files files and all the free space of the thin client's data ($mb MB in all)"
  } finally {
    Remove-PartitionAccessPath -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -AccessPath "$($letter):\" -ErrorAction SilentlyContinue
    if ($hidden) { Set-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -IsHidden $true -ErrorAction SilentlyContinue }
  }
}

# A larger TC_DATA being made when the setup stopped (P222): its files wait on C:, and are wiped with it below.
$regrowCopy = Join-Path $stateDir 'regrow'
if (Test-Path $regrowCopy) {
  Say "Wiping the copy of the thin client's data that waited on C: (it was being made larger)"
  Changing
  Wipe-Files $regrowCopy | Out-Null
  Remove-Item -Recurse -Force $regrowCopy
}
if ($s.partition_offset -and -not $fromStick) {
  Say "Removing the thin client's data"
  $part = Get-Partition -DiskNumber $s.disk | Where-Object { $_.Offset -eq [int64]$s.partition_offset }
  if ($part) {
    if ($part.GptType -eq '{bc13c2ff-59e6-4262-a352-b275fd6f7172}') {
      # P223: systemd-boot's XBOOTLDR type; Windows reads the volume only as a basic data partition
      Changing
      Set-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -GptType '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}'
      $part = Get-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber
    }
    $label = (Get-Volume -Partition $part -ErrorAction SilentlyContinue).FileSystemLabel
    # A setup that stopped before the format leaves a partition with no label: still ours, at the recorded place.
    if ($label -and $label -ne 'TC_DATA') { throw "The partition at the recorded place is '$label', not TC_DATA: not removed." }
    try { Wipe-TcData $part $label }
    catch {
      throw "The wipe of TC_DATA failed ($($_.Exception.Message)). TC_DATA is not deleted and C: is not grown back; nothing else was changed in this step."
    }
    Changing
    Remove-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -Confirm:$false
  }
}
# Also at stage "started": a stop right after the shrink, before the record caught up, still gets C: back. Only to
# its size before the setup: free space the PC had before stays free.
$max = (Get-PartitionSupportedSize -DriveLetter C).SizeMax
if ($s.c_size_before) { $max = [math]::Min([int64]$max, [int64]$s.c_size_before) }
if ($max -gt (Get-Partition -DriveLetter C).Size) {
  Say 'Growing C: back'
  Changing
  Resize-Partition -DriveLetter C -Size $max
}
# Fast startup as it was before the setup (recorded by install-thinclient.ps1 since 8 December 2026).
if ($null -ne $s.hiberboot_before) {
  $power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
  Changing
  if ($s.hiberboot_before -eq 'unset') { Remove-ItemProperty -Path $power -Name HiberbootEnabled -ErrorAction SilentlyContinue }
  else { Set-ItemProperty -Path $power -Name HiberbootEnabled -Value ([int]$s.hiberboot_before) -Type DWord }
  Say 'Fast startup is set back as it was'
}
Remove-Item -Force $state
if (Reached 'entry') {
  Say 'Done. The PC starts Windows as before. Delete its node on the private network server.'
} else {
  Say 'Done. The part-way setup is undone; the PC is as it was.'
}
