<#
.SYNOPSIS
    Build TalliUpper-Setup-<version>.exe (RL-103).

.DESCRIPTION
    Runs on a Windows computer or the GitHub Actions Windows runner:

      1. Download the official Python 3.12 "python" package from nuget.org
         (published by the Python team; a full Python with pip, no installer,
         no registry entries) and check its SHA-256.
      2. Copy the repository's constraints.txt (the exact versions tested on
         the Dell, RL-77) to build\constraints.txt. Without a constraints.txt,
         resolve the newest versions once and write those instead.
      3. Install every package into that private Python now (RL-137), with
         Install-Packages.ps1, the same script setup runs. It writes the
         "packages ready" marker, so setup only checks that they load.
      4. Download the OCR models for every receipt language the app offers
         (English, Spanish, Portuguese) into build\models.
      5. Compile installer\TalliUpper.iss with Inno Setup 6.

    The setup file is standalone (Microsoft Store policy 10.2.9): nothing is
    downloaded during setup or when TalliUpper first reads a receipt.

.PARAMETER Version
    Version shown in Windows Settings > Apps, for example 0.2.0.

.PARAMETER SkipCompile
    Prepare build\ but do not run Inno Setup.
#>
[CmdletBinding()]
param(
    [string]$Version = '0.0.0-dev',
    [switch]$SkipCompile
)

$ErrorActionPreference = 'Stop'
$PythonVersion = '3.12.10'
$PythonSha256 = '0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8'
$PythonUrl = "https://api.nuget.org/v3-flatcontainer/python/$PythonVersion/python.$PythonVersion.nupkg"

$InstallerFolder = $PSScriptRoot
$RepoRoot = Split-Path -Parent $InstallerFolder
$BuildFolder = Join-Path $InstallerFolder 'build'
$PythonFolder = Join-Path $BuildFolder 'python'
$ModelsFolder = Join-Path $BuildFolder 'models'
# The receipt languages app.py offers (LANGUAGES). Each needs its OCR model.
$OcrLanguages = @('en', 'es', 'pt')

function Invoke-Checked([string]$FilePath, [string[]]$Arguments) {
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $FilePath $($Arguments -join ' ')" }
}

# Only the build folder is ever replaced.
if (Test-Path -LiteralPath $BuildFolder) { Remove-Item -LiteralPath $BuildFolder -Recurse -Force }
New-Item -ItemType Directory -Force -Path $BuildFolder | Out-Null

# 1. Private Python.
Write-Host "Downloading Python $PythonVersion..."
$package = Join-Path $BuildFolder "python.$PythonVersion.zip"
$ProgressPreference = 'SilentlyContinue'
Invoke-WebRequest -Uri $PythonUrl -OutFile $package -UseBasicParsing
$hash = (Get-FileHash -LiteralPath $package -Algorithm SHA256).Hash.ToLowerInvariant()
if ($hash -ne $PythonSha256) { throw "Python package checksum mismatch: $hash" }

$extracted = Join-Path $BuildFolder 'python-package'
Expand-Archive -LiteralPath $package -DestinationPath $extracted
Move-Item -LiteralPath (Join-Path $extracted 'tools') -Destination $PythonFolder
Remove-Item -LiteralPath $extracted -Recurse -Force
Remove-Item -LiteralPath $package -Force
Set-Content -LiteralPath (Join-Path $PythonFolder 'talliupper-python-version.txt') -Value $PythonVersion -NoNewline

$python = Join-Path $PythonFolder 'python.exe'
$env:PYTHONNOUSERSITE = '1'
Invoke-Checked $python @('-m', 'pip', 'install', '--upgrade', '--no-warn-script-location', 'pip')

# 2. Exact package versions.
$TestedConstraints = Join-Path $RepoRoot 'constraints.txt'
$BuildConstraints = Join-Path $BuildFolder 'constraints.txt'
if (Test-Path -LiteralPath $TestedConstraints) {
    # RL-77: ship the versions tested on the Dell, not whatever is newest today.
    Copy-Item -LiteralPath $TestedConstraints -Destination $BuildConstraints -Force
}

# 3. Install the packages into the private Python (RL-137). Same script and
#    same requirements*.txt files that setup checks, so the marker matches.
Write-Host 'Installing the packages into the private Python (about 1 GB)...'
$packagesLog = Join-Path $BuildFolder 'install-packages.log'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $InstallerFolder 'Install-Packages.ps1') `
    -InstallDir $BuildFolder -AppFolder $RepoRoot -LogFile $packagesLog -SkipModels
if ($LASTEXITCODE -ne 0) { throw "Installing the packages failed. See $packagesLog" }
if (-not (Test-Path -LiteralPath (Join-Path $PythonFolder '.talliupper_packages_ready'))) {
    throw 'Install-Packages.ps1 did not write the packages ready marker.'
}
if (-not (Test-Path -LiteralPath $BuildConstraints)) {
    $frozen = & $python -m pip freeze --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { throw 'pip freeze failed' }
    $header = @(
        "# Exact versions for TalliUpper $Version, resolved $(Get-Date -Format 'yyyy-MM-dd') on Python $PythonVersion.",
        '# Written by installer\build.ps1. Do not edit by hand.'
    )
    Set-Content -LiteralPath $BuildConstraints -Value ($header + $frozen) -Encoding ASCII
    # The marker lists the constraints too; write it again so setup still matches.
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $InstallerFolder 'Install-Packages.ps1') `
        -InstallDir $BuildFolder -AppFolder $RepoRoot -LogFile $packagesLog -SkipModels
    if ($LASTEXITCODE -ne 0) { throw "Installing the packages failed. See $packagesLog" }
}
# pip's .exe launchers in python\Scripts point at this build folder, so they
# would not work after install. TalliUpper only uses "python -m".
Get-ChildItem -LiteralPath (Join-Path $PythonFolder 'Scripts') -Filter '*.exe' -ErrorAction SilentlyContinue |
    Remove-Item -Force
# The __pycache__ folders are kept: setup keeps file times, so they stay
# valid and the first start is faster.

# 4. OCR models for every receipt language, loaded once so they are complete.
Write-Host "Downloading the OCR models ($($OcrLanguages -join ', '))..."
New-Item -ItemType Directory -Force -Path $ModelsFolder | Out-Null
$env:PADDLE_PDX_CACHE_HOME = $ModelsFolder
$languageList = ($OcrLanguages | ForEach-Object { "'$_'" }) -join ', '
Push-Location -LiteralPath $RepoRoot
try {
    # Single quotes inside: Windows PowerShell 5.1 drops embedded double quotes.
    Invoke-Checked $python @('-c', "from receipt_reader.local_ocr import _load_engine; [_load_engine(code) for code in ($languageList)]")
} finally {
    Pop-Location
    Remove-Item Env:PADDLE_PDX_CACHE_HOME -ErrorAction SilentlyContinue
}
# Lock files and download leftovers are not needed in the setup file.
foreach ($leftover in 'locks', 'temp') {
    $path = Join-Path $ModelsFolder $leftover
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
}
if (-not (Test-Path -LiteralPath (Join-Path $ModelsFolder 'official_models'))) {
    throw "No OCR models were saved in $ModelsFolder"
}
Get-ChildItem -LiteralPath (Join-Path $ModelsFolder 'official_models') -Directory | ForEach-Object {
    Write-Host "  model: $($_.Name)"
}

if ($SkipCompile) { Write-Host "Prepared $BuildFolder"; exit 0 }

# 3. Inno Setup.
$iscc = @(
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $iscc) {
    $command = Get-Command 'iscc.exe' -ErrorAction SilentlyContinue
    if ($command) { $iscc = $command.Source }
}
if (-not $iscc) { throw 'Inno Setup 6 was not found. Install it from https://jrsoftware.org/isdl.php' }

Invoke-Checked $iscc @("/DAppVersion=$Version", "/DPythonVersion=$PythonVersion", (Join-Path $InstallerFolder 'TalliUpper.iss'))
Get-ChildItem -LiteralPath (Join-Path $InstallerFolder 'Output') -Filter '*.exe' | ForEach-Object {
    Write-Host "Built $($_.FullName) ($([math]::Round($_.Length / 1MB, 1)) MB)"
}
