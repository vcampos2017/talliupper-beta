<#
.SYNOPSIS
    Stop the installed copy of TalliUpper (RL-103).

.DESCRIPTION
    Stops only Python processes that run from this install folder, so a Git
    copy of TalliUpper, or any other Python program, is never touched.
    Used by the "Stop TalliUpper" Start menu shortcut, and by setup and
    uninstall before they replace or remove files.

.PARAMETER ShowMessage
    Show a small window saying whether TalliUpper was stopped or was not
    running (RL-113). The Start menu shortcut passes it, because the shortcut
    runs hidden; setup, uninstall and CI do not, so they never wait on a click.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = '',
    [switch]$ShowMessage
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
    $message = 'TalliUpper stopped. You can close its browser tab.'
} else {
    $message = 'TalliUpper was not running.'
}
Write-Host $message

if ($ShowMessage) {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [void][System.Windows.Forms.MessageBox]::Show(
            $message, 'Stop TalliUpper',
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Information)
    } catch {
        # No desktop to show it on; the result is already written above.
    }
}
exit 0
