<#
.SYNOPSIS
    Start TalliUpper from an installed copy (RL-103) and open it in the browser.

.DESCRIPTION
    Used by the Start menu, desktop and "Start with Windows" shortcuts that the
    Windows installer creates. It is not used by Git copies, which keep using
    start_receipt_lens.bat and Start-TalliUpper.ps1.

      1. If this copy of TalliUpper is already running, just open the browser.
      2. If the OCR packages are missing or damaged (they ship inside the
         setup file since RL-137), reinstall them in a visible window first.
      3. Start Streamlit hidden with pythonw.exe, wait until the port answers,
         then open the browser.

    Installed copies use port 8520 and listen on this computer only, so they
    never collide with a Git copy on port 8501 and Windows Firewall does not ask.

.PARAMETER NoBrowser
    Start TalliUpper but do not open the browser (used at Windows sign-in).
#>
[CmdletBinding()]
param(
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$InstallDir = Split-Path -Parent $PSScriptRoot
$Port = 8520
$Url = "http://localhost:$Port"
$Python = Join-Path $InstallDir 'python\pythonw.exe'
$AppFolder = Join-Path $InstallDir 'app'
$DataRoot = Join-Path $env:LOCALAPPDATA 'TalliUpper'
$LogFolder = Join-Path $DataRoot 'logs'
$ReadyMarker = Join-Path $InstallDir 'python\.talliupper_packages_ready'
$InstallPackages = Join-Path $PSScriptRoot 'Install-Packages.ps1'

function Show-Problem([string]$Message) {
    Add-Type -AssemblyName PresentationFramework
    [void][System.Windows.MessageBox]::Show($Message, 'TalliUpper', 'OK', 'Warning')
}

function Get-PortOwner {
    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $listener) { return $null }
    return Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
}

function Test-OurProcess($Process) {
    if (-not $Process) { return $false }
    try { $path = $Process.Path } catch { $path = '' }
    return [bool]($path -and $path.StartsWith($InstallDir, [System.StringComparison]::OrdinalIgnoreCase))
}

function Open-Browser {
    if (-not $NoBrowser) { Start-Process $Url }
}

New-Item -ItemType Directory -Force -Path $LogFolder | Out-Null

# 1. Already running?
$owner = Get-PortOwner
if ($owner) {
    if (Test-OurProcess $owner) {
        Open-Browser
        exit 0
    }
    Show-Problem ("Another program is already using port $Port, so TalliUpper cannot start.`n`n" +
        "Close that program, then open TalliUpper again.")
    exit 1
}

# 2. Packages missing? Install them where the person can see the progress.
if (-not (Test-Path -LiteralPath $ReadyMarker)) {
    $arguments = @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$InstallPackages`"",
        '-InstallDir', "`"$InstallDir`"", '-PauseOnError'
    )
    $process = Start-Process -FilePath 'powershell.exe' -ArgumentList $arguments -Wait -PassThru
    if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $ReadyMarker)) {
        Show-Problem ("TalliUpper could not finish installing its OCR packages.`n`n" +
            "Check your internet connection, then open TalliUpper again.`n`n" +
            "Details: $LogFolder\install-packages.log")
        exit 1
    }
}

# 3. Start Streamlit hidden.
# Keep this copy separate from any other Python on the computer.
foreach ($name in 'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP') {
    Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
}
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONUTF8 = '1'
$env:RECEIPT_DATA_DIR = Join-Path $DataRoot 'data'
# RL-137: the OCR models ship inside the install folder, so no download.
$env:PADDLE_PDX_CACHE_HOME = Join-Path $InstallDir 'models'
# Models are already here; skip PaddleX's start-up check of model websites.
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = 'True'
$env:TALLIUPPER_INSTALLED = '1'

$streamlitArgs = @(
    '-m', 'streamlit', 'run', "`"$AppFolder\app.py`"",
    '--server.port', "$Port",
    '--server.address', 'localhost',
    '--server.headless', 'true',
    # Streamlit usage statistics: .streamlit\config.toml in the app folder
    # decides (off unless the person changes it). RL-112.
    # Hide Streamlit's developer menu items (Deploy, Rerun, Clear cache) in
    # the installed copy. Git copies keep the default toolbar.
    '--client.toolbarMode', 'viewer'
)
Start-Process -FilePath $Python -ArgumentList $streamlitArgs -WorkingDirectory $AppFolder `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $LogFolder 'streamlit-output.log') `
    -RedirectStandardError (Join-Path $LogFolder 'streamlit-error.log') | Out-Null

$deadline = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $deadline) {
    if (Test-OurProcess (Get-PortOwner)) {
        Open-Browser
        exit 0
    }
    Start-Sleep -Milliseconds 500
}

Show-Problem ("TalliUpper did not start within 2 minutes.`n`n" +
    "Details: $LogFolder\streamlit-error.log")
exit 1
