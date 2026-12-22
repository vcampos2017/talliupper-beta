<#
.SYNOPSIS
    Download and install TalliUpper's Python packages into the private Python
    that the Windows installer put on this computer (RL-103).

.DESCRIPTION
    Since RL-137 the setup file already carries the packages and OCR models
    (installed by build.ps1, which runs this script against installer\build),
    so on a person's computer this script only confirms they load. It still
    downloads with pip if the packages are missing or broken, and
    Launch-TalliUpper.ps1 runs it again in that case.

      1. Skip everything if the same package list is already installed.
      2. pip install requirements.txt, held to the exact versions in
         constraints.txt (written when the setup file was built and tested).
      3. Download the English OCR models once, so the first receipt is faster.
         This step is optional: if it fails, TalliUpper downloads them on first use.

    Exit code 0 means the packages are ready; 1 means pip failed.
    Output also goes to %LOCALAPPDATA%\TalliUpper\logs\install-packages.log.

.PARAMETER InstallDir
    The TalliUpper install folder (the one holding python, app and tools).

.PARAMETER AppFolder
    Folder holding requirements*.txt (default: <InstallDir>\app). build.ps1
    points it at the repository.

.PARAMETER LogFile
    Where to write the log (default:
    %LOCALAPPDATA%\TalliUpper\logs\install-packages.log).

.PARAMETER SkipModels
    Do not download the OCR models now.

.PARAMETER PauseOnError
    Wait for Enter before closing if something failed.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = '',
    [string]$AppFolder = '',
    [string]$LogFile = '',
    [switch]$SkipModels,
    [switch]$PauseOnError
)

$ErrorActionPreference = 'Continue'
# Windows PowerShell 5.1 leaves $PSScriptRoot empty inside param() defaults.
if (-not $InstallDir) { $InstallDir = Split-Path -Parent $PSScriptRoot }
$Python = Join-Path $InstallDir 'python\python.exe'
if (-not $AppFolder) { $AppFolder = Join-Path $InstallDir 'app' }
$Requirements = Join-Path $AppFolder 'requirements.txt'
$Constraints = Join-Path $InstallDir 'constraints.txt'
$ReadyMarker = Join-Path $InstallDir 'python\.talliupper_packages_ready'
$DataRoot = Join-Path $env:LOCALAPPDATA 'TalliUpper'
# RL-137: OCR models ship inside the install folder.
$ModelsFolder = Join-Path $InstallDir 'models'
if ($LogFile) {
    $Log = $LogFile
    $LogFolder = Split-Path -Parent $Log
} else {
    $LogFolder = Join-Path $DataRoot 'logs'
    $Log = Join-Path $LogFolder 'install-packages.log'
}

New-Item -ItemType Directory -Force -Path $LogFolder | Out-Null
Set-Content -LiteralPath $Log -Value "TalliUpper package install, $(Get-Date -Format 's')" -Encoding UTF8

function Write-Step([string]$Message) {
    Write-Host $Message
    Add-Content -LiteralPath $Log -Value $Message -Encoding UTF8
}

function Stop-WithProblem([string]$Message) {
    Write-Step ''
    Write-Step "PROBLEM: $Message"
    Write-Step "Details are in $Log"
    if ($PauseOnError) { Read-Host 'Press Enter to close' | Out-Null }
    exit 1
}

# Keep this copy separate from any other Python on the computer.
foreach ($name in 'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP') {
    Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
}
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONUTF8 = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'

if (-not (Test-Path -LiteralPath $Python)) { Stop-WithProblem "Python was not found at $Python. Run TalliUpper setup again." }
if (-not (Test-Path -LiteralPath $Requirements)) { Stop-WithProblem "requirements.txt was not found in $AppFolder. Run TalliUpper setup again." }

# 1. Same package list already installed? The snapshot holds every
#    requirements file plus the constraints, so any change reinstalls once.
$snapshotParts = @()
foreach ($file in (Get-ChildItem -LiteralPath $AppFolder -Filter 'requirements*.txt' | Sort-Object Name)) {
    $snapshotParts += "== $($file.Name)"
    $snapshotParts += (Get-Content -LiteralPath $file.FullName -Raw)
}
if (Test-Path -LiteralPath $Constraints) {
    $snapshotParts += '== constraints.txt'
    $snapshotParts += (Get-Content -LiteralPath $Constraints -Raw)
}
$snapshot = ($snapshotParts -join "`n")

if (Test-Path -LiteralPath $ReadyMarker) {
    $previous = Get-Content -LiteralPath $ReadyMarker -Raw
    if ($previous -eq $snapshot) {
        & $Python -c 'import paddle, paddleocr, pypdfium2, pillow_heif, reportlab, streamlit' 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Step 'TalliUpper packages are already installed.'
            exit 0
        }
    }
    Remove-Item -LiteralPath $ReadyMarker -Force
}

# 2. Install the packages.
Write-Step 'Downloading and installing TalliUpper and the local OCR engine (about 1 GB).'
Write-Step 'This takes about 5 to 10 minutes the first time. Please keep this window open.'
Write-Step ''

$pipArgs = @('-m', 'pip', 'install', '--no-warn-script-location', '--progress-bar', 'off', '-r', $Requirements)
if (Test-Path -LiteralPath $Constraints) { $pipArgs += @('-c', $Constraints) }

& $Python @pipArgs 2>&1 | ForEach-Object {
    $line = "$_"
    Write-Host $line
    Add-Content -LiteralPath $Log -Value $line -Encoding UTF8
}
if ($LASTEXITCODE -ne 0) { Stop-WithProblem 'The packages could not be installed. Check your internet connection, then try again.' }

& $Python -c 'import paddle, paddleocr, pypdfium2, pillow_heif, reportlab, streamlit' 2>&1 | ForEach-Object {
    Add-Content -LiteralPath $Log -Value "$_" -Encoding UTF8
}
if ($LASTEXITCODE -ne 0) { Stop-WithProblem 'The packages were installed but could not be loaded.' }

Set-Content -LiteralPath $ReadyMarker -Value $snapshot -Encoding UTF8 -NoNewline
Write-Step ''
Write-Step 'Packages are ready.'

# 3. Optional: download the English OCR models now.
if (-not $SkipModels) {
    Write-Step 'Downloading the English OCR models (one time)...'
    $env:PADDLE_PDX_CACHE_HOME = $ModelsFolder
    Push-Location -LiteralPath $AppFolder
    try {
        # Single quotes inside: Windows PowerShell 5.1 drops embedded double
        # quotes when it passes arguments to a program.
        & $Python -c "from receipt_reader.local_ocr import _load_engine; _load_engine('en')" 2>&1 | ForEach-Object {
            Add-Content -LiteralPath $Log -Value "$_" -Encoding UTF8
        }
        if ($LASTEXITCODE -eq 0) {
            Write-Step 'OCR models are ready.'
        } else {
            Write-Step 'The OCR models could not be downloaded now. TalliUpper will download them the first time it reads a receipt.'
        }
    } finally {
        Pop-Location
    }
}

Write-Step 'RESULT: OK'
exit 0
