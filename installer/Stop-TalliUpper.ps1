<#
.SYNOPSIS
    Stop the installed copy of TalliUpper (RL-103).

.DESCRIPTION
    Stops only Python processes that run from this install folder, so a Git
    copy of TalliUpper, or any other Python program, is never touched.
    Used by the "Stop TalliUpper" Start menu shortcut, and by setup and
    uninstall before they replace or remove files.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = ''
)

$ErrorActionPreference = 'Continue'
# Windows PowerShell 5.1 leaves $PSScriptRoot empty inside param() defaults.
if (-not $InstallDir) { $InstallDir = Split-Path -Parent $PSScriptRoot }
$pythonFolder = (Join-Path $InstallDir 'python') + '\'

$ours = Get-Process -Name 'python', 'pythonw' -ErrorAction SilentlyContinue | Where-Object {
    try { $_.Path -and $_.Path.StartsWith($pythonFolder, [System.StringComparison]::OrdinalIgnoreCase) } catch { $false }
}

foreach ($process in $ours) {
    Write-Host "Stopping TalliUpper (process $($process.Id))"
    Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
}

if ($ours) {
    # Give Windows a moment to release the files.
    Start-Sleep -Seconds 2
} else {
    Write-Host 'TalliUpper is not running.'
}
exit 0
