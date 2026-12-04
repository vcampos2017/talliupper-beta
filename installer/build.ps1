<#
.SYNOPSIS
    Build TalliUpper-Setup-<version>.exe (RL-103).

.DESCRIPTION
    Runs on a Windows computer or the GitHub Actions Windows runner:

      1. Download the official Python 3.12 "python" package from nuget.org
         (published by the Python team; a full Python with pip, no installer,
         no registry entries) and check its SHA-256.
      2. Install the app's packages into a throwaway environment once, and
         write the exact versions to build\constraints.txt. Every computer
         that runs this setup file then installs those same versions.
      3. Compile installer\TalliUpper.iss with Inno Setup 6.

    The setup file ships only Python and the app (about 30 MB). The 1 GB of
    OCR packages are downloaded on the person's computer during setup.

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
$LockEnv = Join-Path $BuildFolder 'lockenv'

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
Write-Host 'Resolving exact package versions...'
Invoke-Checked $python @('-m', 'venv', $LockEnv)
$lockPython = Join-Path $LockEnv 'Scripts\python.exe'
Invoke-Checked $lockPython @('-m', 'pip', 'install', '--disable-pip-version-check', '--progress-bar', 'off',
    '-r', (Join-Path $RepoRoot 'requirements.txt'))
$frozen = & $lockPython -m pip freeze --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw 'pip freeze failed' }
$header = @(
    "# Exact versions for TalliUpper $Version, resolved $(Get-Date -Format 'yyyy-MM-dd') on Python $PythonVersion.",
    '# Written by installer\build.ps1. Do not edit by hand.'
)
Set-Content -LiteralPath (Join-Path $BuildFolder 'constraints.txt') -Value ($header + $frozen) -Encoding ASCII
Remove-Item -LiteralPath $LockEnv -Recurse -Force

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
