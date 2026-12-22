<#
.SYNOPSIS
  The thin client's start-order guard on a Windows PC (P305, 20 December 2026). Run by the scheduled task
  ThinClientBootOrder as SYSTEM: at every Windows start, every 15 minutes, and at once when BitLocker logs anything.
  Written with AI assistance (Claude Code).

.DESCRIPTION
  Before P305 the task only put the thin client first in the firmware's start order again (a Windows update may move
  it). It now first checks that the thin client can start: its data partition (TC_DATA, found by its place on the disk
  from the installer's record) is there, still systemd-boot's XBOOTLDR type, not BitLocker (its first sector does not
  read "-FVE-FS-") and readable as FAT32 labelled TC_DATA.
  - All well: the thin client goes first in the start order, as before.
  - Not well (a Lenovo IdeaPad that encrypts every fixed drive encrypted TC_DATA on 20 December 2026, and the PC no
    longer reached Windows by itself): Windows Boot Manager goes first instead, so the PC starts Windows; the EFI
    partition gets systemd-boot's Windows line (tc-ow-windows, "Windows", the line P249 agreed), so systemd-boot starts
    Windows by itself when someone picks "Thin Client" in the firmware's menu (with TC_DATA unreadable it has no other
    line); and the finding goes to C:\ProgramData\ThinClient\install-errors.log (once per change). Nothing is shown
    on the screen. Running install.cmd and choosing Remove, then install.cmd again, sets the thin client up afresh.
  It never changes BitLocker, a partition, or anything of Windows' own.

  Windows jobs (owner, 21 December 2026: "if you ever have to do install or something in booted os, can you automate
  the process like booting into windows, doing what is necessary and rebooting back into TC?", then "yes"): while
  TC_DATA is well, the task also
  - writes windows-jobs-ready.json on TC_DATA: the kinds it can do ($jobKinds), so the thin client starts only those,
    and none on a PC whose task is older than this;
  - reads the thin client's job note (windows-job.json on TC_DATA); when it is waiting, it does that kind only, from
    its own fixed list (nothing in the note is run: the boot entry is the one in Windows' own record), writes the
    result back into the note, and, when nobody is signed in to Windows, sets Windows' one-time start to the thin
    client and restarts. With someone signed in it does not restart (the result says so); the thin client stays first
    in the start order, so the next restart reaches it. A note it refuses gets "failed" with the reason. Nothing is
    shown on the screen. The rules against a loop are the thin client's (tcwinjob.py: two tries, then given up).
.PARAMETER Check
  Change nothing: print what was found (used by install-thinclient.ps1 right after a setup or an upgrade).
#>
param([switch]$Check)
$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$errorsLog = Join-Path $stateDir 'install-errors.log'
$last = Join-Path $stateDir 'boot-guard.txt'
$xbootldrType = '{bc13c2ff-59e6-4262-a352-b275fd6f7172}'
$sdMark = '# thinclient-sdboot'
$windowsLine = "$sdMark`ntitle Windows`nefi /EFI/Microsoft/Boot/bootmgfw.efi`n"   # tcsdboot.windows_entry(), P249
function Log($text) { try { Add-Content -Path $errorsLog -Value "$((Get-Date).ToString('s')) boot-guard: $text" } catch { } }
# Windows jobs: the kinds this task does (tcwinjob.KINDS on the thin client), the note's names and its fields.
$jobKinds = @('entry-name', 'boot-order')
$jobNote = 'windows-job.json'
$jobReady = 'windows-jobs-ready.json'
$jobFields = 'format', 'id', 'kind', 'created', 'tries', 'state', 'result', 'finished', 'reported'
$bootName = 'Thin Client'   # the boot entry's name everywhere (install-thinclient.ps1, tcfwentry.BOOT_NAME)

# What is wrong with TC_DATA: '' when the thin client can start from it.
function Tc-Problem($r) {
  if (-not ('TcDisk' -as [type])) { Add-Type -Path (Join-Path $PSScriptRoot 'tcdisk.cs') }
  $dev = [TcDisk]::Find([int]$r.disk, [int64]$r.partition_offset)
  if (-not $dev) { return 'TC_DATA is not on the disk at the place the record names' }
  $type = ([TcDisk]::Info($dev) -split '\|')[2]
  if ($type -ne $xbootldrType) { return "TC_DATA's type is $type, not systemd-boot's XBOOTLDR" }
  if ([TcDisk]::BitLocker($dev)) { return 'Windows BitLocker has encrypted TC_DATA (its first sector reads -FVE-FS-)' }
  try { $label = ([TcDisk]::Volume($dev) -split '\|')[0] } catch { return "TC_DATA cannot be read: $($_.Exception.Message)" }
  if ($label -ne 'TC_DATA') { return "the partition at TC_DATA's place is labelled '$label'" }
  ''
}

# Someone is signed in to Windows (any session): then a job never restarts the PC. In doubt: yes.
function Signed-In {
  try {
    if ([string](Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop).UserName) { return $true }
    return [bool]@(Get-CimInstance -ClassName Win32_Process -Filter "Name='explorer.exe'" -ErrorAction Stop | Where-Object { $_ }).Count
  } catch { return $true }
}
# Why the job note is refused ('' when it is one this task does).
function Job-Refusal($job) {
  $names = @($job.PSObject.Properties | ForEach-Object { $_.Name })
  if ((@($names | Sort-Object) -join ',') -ne (@($jobFields | Sort-Object) -join ',')) { return 'its fields are not the agreed ones' }
  if ([string]$job.format -ne '1') { return "format $($job.format)" }
  if ([string]$job.id -cnotmatch '^[0-9a-f]{16}$') { return 'its id' }
  if ($jobKinds -cnotcontains [string]$job.kind) { return "kind '$($job.kind)' is not on this PC's list" }
  if (-not ($job.tries -is [int]) -or $job.tries -lt 1 -or $job.tries -gt 2) { return "tries $($job.tries)" }
  ''
}
# The job, when the thin client left one waiting on TC_DATA ($dev). $orderCode: bcdedit's exit code when this run put
# the thin client first in the start order.
function Run-Job($dev, $r, $orderCode) {
  $ready = "$dev\$jobReady"
  $want = '{"format": 1, "kinds": ["' + ($jobKinds -join '", "') + '"]}'
  $have = try { [IO.File]::ReadAllText($ready).Trim() } catch { '' }
  if ($have -ne $want) { [IO.File]::WriteAllText($ready, "$want`n", [Text.Encoding]::ASCII) }
  $path = "$dev\$jobNote"
  if (-not [IO.File]::Exists($path)) { return }
  $job = [IO.File]::ReadAllText($path) | ConvertFrom-Json
  if ([string]$job.state -ne 'waiting') { return }
  $why = Job-Refusal $job
  if ($why) { $state = 'failed'; $result = "refused by Windows: $why" }
  elseif ($job.kind -ceq 'boot-order') {
    # the guard above has just put the thin client first (as at every Windows start)
    if ($orderCode -eq 0) { $state = 'done'; $result = 'the thin client is first in the start order' }
    else { $state = 'failed'; $result = "bcdedit could not put the thin client first (exit $orderCode)" }
  } else {   # entry-name: the boot entry in Windows' own record is renamed, as an upgrade does
    & bcdedit /set $r.entry description $bootName | Out-Null
    if ($LASTEXITCODE -eq 0) { $state = 'done'; $result = "the boot entry is named $bootName" }
    else { $state = 'failed'; $result = "bcdedit could not rename the boot entry (exit $LASTEXITCODE)" }
  }
  $restart = -not (Signed-In)
  $result += $(if ($restart) { '; restarting into the thin client' } else { '; not restarted: someone is signed in to Windows' })
  if ($result.Length -gt 290) { $result = $result.Substring(0, 290) }   # the thin client reads at most 300
  $out = [ordered]@{}
  foreach ($name in $jobFields) { $out[$name] = $job.$name }
  $out.state = $state; $out.result = $result; $out.finished = (Get-Date).ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss'Z'")
  $out.reported = $false
  [IO.File]::WriteAllText($path, ($out | ConvertTo-Json -Compress) + "`n", [Text.Encoding]::ASCII)
  Log "Windows job $($job.id) ($($job.kind)): $state, $result"
  if ($restart) {
    & bcdedit /set '{fwbootmgr}' bootsequence $r.entry | Out-Null
    & shutdown.exe /r /t 0 /d p:4:1 | Out-Null
  }
}

try { $r = [IO.File]::ReadAllText($state) | ConvertFrom-Json } catch { $r = $null }
if (-not $r -or ([string]$r.stage) -ne 'done' -or -not $r.entry -or -not $r.partition_offset) {
  if ($Check) { 'no finished setup' }
  return   # no finished setup (or one being changed): nothing to guard
}
try { $why = Tc-Problem $r } catch { $why = "TC_DATA could not be checked: $($_.Exception.Message)" }
if ($Check) { if ($why) { "problem: $why" } else { 'ok' }; return }

$before = try { [IO.File]::ReadAllText($last).Trim() } catch { '' }
if (-not $why) {
  & bcdedit /set '{fwbootmgr}' displayorder $r.entry /addfirst | Out-Null
  $orderCode = $LASTEXITCODE
  if ($before -and $before -ne 'ok') { Log 'TC_DATA is readable again: the thin client is first in the start order again' }
  Set-Content -Path $last -Value 'ok'
  # Windows jobs: a failure here is logged and never changes what the guard did.
  try { Run-Job ([TcDisk]::Find([int]$r.disk, [int64]$r.partition_offset)) $r $orderCode }
  catch { Log "Windows job not done: $($_.Exception.Message)" }
  return
}
& bcdedit /set '{fwbootmgr}' displayorder '{bootmgr}' /addfirst | Out-Null
$code = $LASTEXITCODE
# systemd-boot's Windows line on the EFI partition, when the EFI partition holds our systemd-boot settings.
$esp = ''
try {
  $letter = 68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1
  if ($letter) {
    & mountvol "$($letter):" /S | Out-Null
    try {
      $conf = "$($letter):\loader\loader.conf"
      $line = "$($letter):\loader\entries\tc-ow-windows.conf"
      if ((Test-Path -LiteralPath $conf) -and ((Get-Content -LiteralPath $conf -TotalCount 1) -like "$sdMark*") -and
          (Test-Path -LiteralPath "$($letter):\EFI\Microsoft\Boot\bootmgfw.efi") -and -not (Test-Path -LiteralPath $line)) {
        New-Item -ItemType Directory -Force -Path "$($letter):\loader\entries" | Out-Null
        [IO.File]::WriteAllText($line, $windowsLine, [Text.Encoding]::ASCII)
        $esp = '; systemd-boot''s Windows line written on the EFI partition'
      }
    } finally { & mountvol "$($letter):" /D | Out-Null }
  }
} catch { $esp = "; the EFI partition could not be changed: $($_.Exception.Message)" }
if ($before -ne $why) {
  Log "$why. Windows Boot Manager is first in the start order (bcdedit exit $code)$esp. To set the thin client up again: install.cmd, Remove, then install.cmd."
}
Set-Content -Path $last -Value $why
