<#
.SYNOPSIS
Install Ventoy to a whole disk from Windows. ERASES the disk.

.DESCRIPTION
Downloads the Ventoy release pinned in catalog.json, checks its SHA-256 and runs
Ventoy's own Ventoy2Disk.exe with its defaults (MBR style, Secure Boot support on,
exFAT data partition labelled "Ventoy"). On its command line that program asks
nothing and doesn't look whether Windows runs from the disk. This does, and it
shows what is on the disk and waits for a typed confirmation.

From the repo's folder, in a terminal opened with "Run as administrator":

  powershell -ExecutionPolicy Bypass -File scripts\install-ventoy-windows.ps1           lists the USB drives
  powershell -ExecutionPolicy Bypass -File scripts\install-ventoy-windows.ps1 -Disk 2   installs to disk 2

.PARAMETER Disk
The disk's number, as in this script's list or in Disk Management.

.PARAMETER AnyDisk
Allow a disk that is not a USB drive or memory card.

.PARAMETER Yes
Skip the typed confirmation.
#>
[CmdletBinding()]
param([string]$Disk, [switch]$AnyDisk, [switch]$Yes)

# Keep this file plain ASCII: Windows PowerShell 5.1 reads it in the local code page.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'    # the progress bar makes 5.1 download many times slower
$Root = Split-Path -Parent $PSScriptRoot
$External = 'USB', 'SD', 'MMC'

function Stop-Install([string]$Message) {
    [Console]::Error.WriteLine("error: $Message")
    exit 1
}

# In the units Disk Management and Explorer use.
function Format-Size([uint64]$Bytes) {
    if ($Bytes -lt 1GB) { '{0:N0} MB' -f ($Bytes / 1MB) } else { '{0:N1} GB' -f ($Bytes / 1GB) }
}

# Get-Partition | Get-Volume finds nothing on some USB drives, so go by the path.
function Get-PartitionVolume($Part) {
    Get-Volume -ErrorAction SilentlyContinue | Where-Object { $Part.AccessPaths -contains $_.Path }
}

# One line for each partition: drive letter, label, file system and size.
function Get-Contents([int]$Number) {
    $parts = @(Get-Partition -DiskNumber $Number -ErrorAction SilentlyContinue)
    if (-not $parts) { return 'nothing that Windows recognises' }
    foreach ($part in $parts) {
        $volume = Get-PartitionVolume $part
        $letter = if ($part.DriveLetter) { "$($part.DriveLetter):" } else { '-' }
        $what = @($volume.FileSystemLabel, $volume.FileSystem | Where-Object { $_ }) -join ', '
        '{0,-3} {1}, {2}' -f $letter, $(if ($what) { $what } else { 'unknown' }), (Format-Size $part.Size)
    }
}

# Download, verify and unpack the pinned release; returns its folder.
function Get-Ventoy {
    $pin = (Get-Content -LiteralPath (Join-Path $Root 'catalog.json') -Raw -Encoding UTF8 | ConvertFrom-Json).ventoy
    $cache = Join-Path $Root '.cache\windows'
    $folder = Join-Path $cache "ventoy-$($pin.version)"
    if (-not (Test-Path -LiteralPath $folder)) {
        $name = "ventoy-$($pin.version)-windows.zip"
        $zip = Join-Path $cache $name
        $part = Join-Path $cache 'part'
        [void][IO.Directory]::CreateDirectory($cache)
        Write-Host "Downloading $name ..."
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        (New-Object Net.WebClient).DownloadFile("https://github.com/ventoy/Ventoy/releases/download/v$($pin.version)/$name", $zip)
        $got = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLower()
        if ($got -ne $pin.windows_sha256) {
            [IO.File]::Delete($zip)
            Stop-Install "$name SHA-256 $got does not match catalog.json ($($pin.windows_sha256))"
        }
        # Unpack aside and rename, so an interrupted run never leaves half a release behind.
        if (Test-Path -LiteralPath $part) { [IO.Directory]::Delete($part, $true) }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($zip, $part)
        [IO.Directory]::Move((Join-Path $part "ventoy-$($pin.version)"), $folder)
        [IO.Directory]::Delete($part, $true)
    }
    # Ventoy2Disk.exe stops at a message box when one of these is missing.
    foreach ($file in 'Ventoy2Disk.exe', 'boot\boot.img', 'boot\core.img.xz', 'ventoy\ventoy.disk.img.xz', 'ventoy\version') {
        if (-not (Test-Path -LiteralPath (Join-Path $folder $file))) {
            Stop-Install "$file is missing from $folder; delete that folder and run this again"
        }
    }
    $folder
}

if (-not $Disk) {
    $drives = @(Get-Disk | Where-Object { $External -contains $_.BusType -and $_.Size -gt 0 } | Sort-Object Number)
    if (-not $drives) { Stop-Install 'no USB drive or memory card found' }
    foreach ($drive in $drives) {
        Write-Host ("disk {0}: {1}, {2}" -f $drive.Number, "$($drive.FriendlyName)".Trim(), (Format-Size $drive.Size))
        Get-Contents $drive.Number | ForEach-Object { Write-Host "    $_" }
    }
    Write-Host "`nRun this again with -Disk and the number of the drive to erase."
    exit 0
}

if ($Disk -notmatch '^\d{1,4}$') {
    Stop-Install "-Disk takes the number of a disk, not '$Disk'; run this without -Disk to list the USB drives"
}
$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Stop-Install 'writing to a disk needs administrator rights; open the terminal with "Run as administrator"'
}
$target = Get-Disk | Where-Object { $_.Number -eq $Disk }
if (-not $target) { Stop-Install "there is no disk $Disk; run this without -Disk to list the USB drives" }
if ($target.IsBoot -or $target.IsSystem) { Stop-Install "disk $Disk is the disk Windows runs from" }
if ((Get-Partition -DriveLetter $Root[0] -ErrorAction SilentlyContinue).DiskNumber -eq $Disk) {
    Stop-Install "$Root is on disk $Disk; copy that folder to another disk and run it from there"
}
if ($External -notcontains $target.BusType -and -not $AnyDisk) {
    Stop-Install "disk $Disk is not a USB drive or memory card (it is $($target.BusType)); add -AnyDisk if you are sure"
}
if ($target.Size -eq 0) { Stop-Install "there is no card or disc in disk $Disk" }
if ($target.IsOffline) { Stop-Install "disk $Disk is offline; bring it online in Disk Management first" }
if ($target.IsReadOnly) { Stop-Install "disk $Disk is write-protected" }
if ($target.LogicalSectorSize -ne 512) { Stop-Install 'only 512-byte-sector disks are supported' }
if ($target.Size -gt 2TB) { Stop-Install 'disk is over 2 TiB; MBR style cannot address it' }
if ($target.Size -le 64MB) { Stop-Install 'disk too small' }

$ventoy = Get-Ventoy
$version = (Get-Content -LiteralPath (Join-Path $ventoy 'ventoy\version')).Trim()

Write-Host "Ventoy $version -> disk $Disk"
Write-Host "  device : $("$($target.FriendlyName)".Trim()) ($($target.BusType))"
Write-Host "  size   : $(Format-Size $target.Size)"
Write-Host '  holds  :'
Get-Contents $Disk | ForEach-Object { Write-Host "    $_" }
if (-not $Yes) {
    Write-Host "`nALL DATA ON DISK $Disk WILL BE LOST."
    if ((Read-Host "Type disk $Disk to continue") -ne "disk $Disk") { Stop-Install 'aborted' }
}

Write-Host 'Installing (a minute or two on a slow drive) ...'
$log = Join-Path $ventoy 'cli_log.txt'
[IO.File]::Delete($log)    # Ventoy2Disk.exe appends to it
$start = New-Object Diagnostics.ProcessStartInfo
$start.FileName = Join-Path $ventoy 'Ventoy2Disk.exe'
$start.Arguments = "VTOYCLI /I /PhyDrive:$Disk"
if ($target.BusType -ne 'USB') { $start.Arguments += ' /NoUSBCheck' }
$start.WorkingDirectory = $ventoy
$start.UseShellExecute = $false
$process = [Diagnostics.Process]::Start($start)
$process.WaitForExit()

if ($process.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 20 | ForEach-Object { [Console]::Error.WriteLine($_) } }
    Stop-Install "Ventoy2Disk.exe failed (exit code $($process.ExitCode)); full log: $log"
}

# Ventoy2Disk.exe has read back what it wrote. Wait until Windows shows the drive as well.
foreach ($try in 1..20) {
    $parts = @(Get-Partition -DiskNumber $Disk -ErrorAction SilentlyContinue)
    $data = $parts | Where-Object { $_.Offset -eq 1MB }
    $volume = if ($data) { Get-PartitionVolume $data }
    $found = $parts.Count -eq 2 -and $volume.FileSystem -eq 'exFAT' -and $volume.FileSystemLabel -eq 'Ventoy'
    if ($found -and $data.DriveLetter) { break }
    Start-Sleep -Seconds 1
}
if (-not $found) {
    Stop-Install "Ventoy2Disk.exe reports success, but Windows doesn't show the new drive; unplug it, plug it in again and check it with scripts\check-drive.py"
}

Write-Host "`nVentoy $version installed to disk $Disk."
if ($data.DriveLetter) {
    Write-Host "The drive is $($data.DriveLetter): - next, download the ISOs: py scripts\fetch-isos.py $($data.DriveLetter):"
} else {
    Write-Host 'Windows gave it no drive letter; assign one in Disk Management.'
}
