#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Remove the thin client from a Windows office desktop (P195): the boot entry, the scheduled task, the boot files on
  the EFI partition, the TC_DATA partition, and C: grows back to its old size. Run in PowerShell as administrator:
  .\uninstall-thinclient.ps1   (Windows must be started; start it from the menu's "Windows" entry).
  Afterwards delete the PC's node on the private network's server (headscale nodes delete -i <id>).
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param()
$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$taskName = 'ThinClientBootOrder'
$marker = '# thinclient-desktop'
function Say($text) { Write-Host "[thin client] $text" }

if (-not (Test-Path $state)) { throw "No thin client set up by install-thinclient.ps1 on this PC ($state is missing)." }
$s = Get-Content $state -Raw | ConvertFrom-Json
# A record from before the stages is a finished setup. A setup that stopped part-way has a stage, and only what that
# stage reached is undone: started (nothing on the disk), shrunk, partition, efi, entry, done.
$stage = if ($s.stage) { $s.stage } else { 'done' }
$order = @('started', 'shrunk', 'partition', 'efi', 'entry', 'done')
function Reached($name) { $order.IndexOf($stage) -ge $order.IndexOf($name) }
if (-not $PSCmdlet.ShouldProcess('this PC', "remove the thin client (setup stage: $stage)")) { return }

$bl = Get-BitLockerVolume -MountPoint 'C:' -ErrorAction SilentlyContinue
if ((Reached 'efi') -and $bl -and $bl.ProtectionStatus -eq 'On') {
  Say 'BitLocker is on: suspending it for the next restart only'
  Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null
}

Say 'Removing the boot entry and the scheduled task'
if ($s.entry) {
  & bcdedit /delete $s.entry | Out-Null
  & bcdedit /set '{fwbootmgr}' displayorder '{bootmgr}' /addfirst | Out-Null
}
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue

if (Reached 'efi') {
  Say 'Removing the boot files from the EFI partition'
  $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
  & mountvol "$($letter):" /S
  try {
    $e = "$($letter):"
    if (Test-Path "$e\EFI\thinclient") { Remove-Item -Recurse -Force "$e\EFI\thinclient" }
    if ((Test-Path "$e\EFI\debian\grub.cfg") -and ((Get-Content "$e\EFI\debian\grub.cfg" -TotalCount 1) -like "$marker*")) {
      Remove-Item -Force "$e\EFI\debian\grub.cfg"
      if (-not (Get-ChildItem "$e\EFI\debian" -Force)) { Remove-Item -Force "$e\EFI\debian" }
    }
  } finally {
    & mountvol "$($letter):" /D
  }
}

if ($s.partition_offset) {
  Say 'Removing the TC_DATA partition'
  $part = Get-Partition -DiskNumber $s.disk | Where-Object { $_.Offset -eq [int64]$s.partition_offset }
  if ($part) {
    $label = (Get-Volume -Partition $part -ErrorAction SilentlyContinue).FileSystemLabel
    # A setup that stopped before the format leaves a partition with no label: still ours, at the recorded place.
    if ($label -and $label -ne 'TC_DATA') { throw "The partition at the recorded place is '$label', not TC_DATA: not removed." }
    Remove-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -Confirm:$false
  }
}
# Also at stage "started": a stop right after the shrink, before the record caught up, still gets C: back. Only to
# its size before the setup: free space the PC had before stays free.
$max = (Get-PartitionSupportedSize -DriveLetter C).SizeMax
if ($s.c_size_before) { $max = [math]::Min([int64]$max, [int64]$s.c_size_before) }
if ($max -gt (Get-Partition -DriveLetter C).Size) {
  Say 'Growing C: back'
  Resize-Partition -DriveLetter C -Size $max
}
# Fast startup as it was before the setup (recorded by install-thinclient.ps1 since 8 December 2026).
if ($null -ne $s.hiberboot_before) {
  $power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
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
