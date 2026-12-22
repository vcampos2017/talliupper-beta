<#
.SYNOPSIS
    One-step update for a Git copy of TalliUpper on Windows: stop every running
    copy, pull the latest code from GitHub, and start it again.

.DESCRIPTION
    Steps, in order:
      1. Safety checks (on main, no edited tracked files, update can fast-forward).
         If a check fails, nothing is stopped or changed.
      2. Stop every TalliUpper copy: anything LISTENING on port 8501, every
         "streamlit run app.py" Python process, and any start_receipt_lens.bat
         window.
      3. Pull with fast-forward only, list the new commits, and reinstall
         packages if a requirements file changed.
      4. Start TalliUpper again (Start-TalliUpper.ps1 hidden, like auto-start,
         or start_receipt_lens.bat if that script is not here) and wait until
         port 8501 is LISTENING.

    This script never stashes, cleans, resets or deletes files.

.PARAMETER RestartOnly
    Skip the Git steps; only stop and start TalliUpper.

.PARAMETER CreateShortcut
    Put an "Update TalliUpper" shortcut on the desktop, then exit.

.PARAMETER PauseAtEnd
    Wait for Enter before closing (used by update_talliupper.bat).

.PARAMETER LogFile
    Also write the messages to this file, ending with "RESULT: OK" or
    "RESULT: PROBLEM". The in-app Update tab (RL-98) uses this.

.PARAMETER EnableUpdateTab
    Show the Update tab inside TalliUpper on this computer, then exit.

.PARAMETER DisableUpdateTab
    Hide the Update tab inside TalliUpper on this computer, then exit.
#>
[CmdletBinding()]
param(
    [switch]$RestartOnly,
    [switch]$CreateShortcut,
    [switch]$PauseAtEnd,
    [string]$LogFile = '',
    [switch]$EnableUpdateTab,
    [switch]$DisableUpdateTab
)

$ErrorActionPreference = 'Continue'
$ProjectFolder = $PSScriptRoot
$Port = 8501
$Branch = 'main'
$StartScript = Join-Path $ProjectFolder 'Start-TalliUpper.ps1'
$Launcher = Join-Path $ProjectFolder 'start_receipt_lens.bat'
$VenvPython = Join-Path $ProjectFolder '.venv\Scripts\python.exe'
$ConsoleLog = Join-Path $ProjectFolder 'logs\streamlit-console.log'

# ---------------------------------------------------------------- one run at a time
# Two runs at once (a double tap on the Update tab, two browsers, or the tab
# plus the desktop shortcut) interleave: both stop, pull and start TalliUpper,
# the second one's Set-Content wipes the first one's log, and the merged log
# can end in PROBLEM even though the update worked (12/13 update of #135).
# Hold an exclusive handle on a lock file for the life of this run. Windows
# releases it when this process exits, even after a crash, so a leftover file
# never blocks the next update. Checked before the log is touched.
$LockFolder = Join-Path $ProjectFolder 'logs'
if (-not (Test-Path $LockFolder)) { New-Item -ItemType Directory -Path $LockFolder | Out-Null }
try {
    $script:UpdateLock = [System.IO.File]::Open(
        (Join-Path $LockFolder 'update.lock'),
        [System.IO.FileMode]::OpenOrCreate,
        [System.IO.FileAccess]::ReadWrite,
        [System.IO.FileShare]::None)
} catch {
    Write-Host 'ALREADY RUNNING: another TalliUpper update is in progress. This one did nothing; wait for it to finish.' -ForegroundColor Yellow
    if ($PauseAtEnd) { [void](Read-Host 'Press Enter to close this window') }
    exit 3
}

if ($LogFile) {
    $logFolder = Split-Path -Parent $LogFile
    if ($logFolder -and -not (Test-Path $logFolder)) { New-Item -ItemType Directory -Path $logFolder | Out-Null }
    Set-Content -Path $LogFile -Value "TalliUpper update started $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" -Encoding UTF8
}
function Write-Log([string]$Text) {
    if ($LogFile) { Add-Content -Path $LogFile -Value $Text -Encoding UTF8 -ErrorAction SilentlyContinue }
}
function Write-Step([string]$Text) { Write-Host ''; Write-Host "== $Text" -ForegroundColor Cyan; Write-Log "== $Text" }
function Write-Ok([string]$Text) { Write-Host "   OK: $Text" -ForegroundColor Green; Write-Log "OK: $Text" }
function Write-Note([string]$Text) { Write-Host "   $Text"; Write-Log "   $Text" }
function Write-Problem([string]$Text) { Write-Host "   PROBLEM: $Text" -ForegroundColor Yellow; Write-Log "PROBLEM: $Text" }

function Finish([int]$Code) {
    Write-Host ''
    if ($Code -eq 0) {
        Write-Host 'Done.' -ForegroundColor Green
        Write-Log 'RESULT: OK'
    } else {
        Write-Host 'Stopped. Read the PROBLEM lines above.' -ForegroundColor Yellow
        Write-Log 'RESULT: PROBLEM'
    }
    if ($PauseAtEnd) { [void](Read-Host 'Press Enter to close this window') }
    exit $Code
}

function Get-ListenerPids {
    $rows = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    @($rows | ForEach-Object { $_.OwningProcess } | Where-Object { $_ -and $_ -ne 0 } | Sort-Object -Unique)
}

function Get-TalliUpperProcesses {
    # Every process that is part of a running TalliUpper copy.
    $found = @{}
    foreach ($listenerPid in (Get-ListenerPids)) { $found[[int]$listenerPid] = 'listening on port 8501' }
    $all = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue
    foreach ($p in $all) {
        $cmd = [string]$p.CommandLine
        if (-not $cmd -or $p.ProcessId -eq $PID) { continue }
        if ($cmd -match 'streamlit' -and $cmd -match 'app\.py') {
            $found[[int]$p.ProcessId] = 'streamlit run app.py'
        } elseif ($p.Name -eq 'cmd.exe' -and $cmd -match 'start_receipt_lens\.bat') {
            $found[[int]$p.ProcessId] = 'start_receipt_lens.bat window'
        }
    }
    $found
}

function Stop-TalliUpper {
    Write-Step 'Stopping every running TalliUpper copy'
    $targets = Get-TalliUpperProcesses
    if ($targets.Count -eq 0) {
        Write-Ok 'TalliUpper was not running.'
        return $true
    }
    foreach ($procId in $targets.Keys) {
        $name = (Get-Process -Id $procId -ErrorAction SilentlyContinue).ProcessName
        if (-not $name) { continue }  # already gone (a parent took it down)
        Write-Note "Stopping $name (PID $procId, $($targets[$procId]))"
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    }
    for ($i = 0; $i -lt 20; $i++) {
        if ((Get-ListenerPids).Count -eq 0) { break }
        Start-Sleep -Seconds 1
    }
    $left = Get-ListenerPids
    if ($left.Count -gt 0) {
        Write-Problem "Port $Port is still in use by PID $($left -join ', ')."
        Write-Note 'Windows may need an Administrator PowerShell to stop it. Open one and run:'
        Write-Note "Stop-Process -Id $($left[0]) -Force"
        return $false
    }
    Write-Ok "All copies stopped. Port $Port is free."
    return $true
}

function Start-TalliUpperAgain {
    Write-Step 'Starting TalliUpper'
    if (Test-Path $StartScript) {
        Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -ArgumentList @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$StartScript`""
        ) | Out-Null
        Write-Note 'Started Start-TalliUpper.ps1 in the background (same as auto-start).'
    } elseif (Test-Path $Launcher) {
        Start-Process -FilePath 'cmd.exe' -ArgumentList @('/c', "`"$Launcher`"") -WorkingDirectory $ProjectFolder | Out-Null
        Write-Note 'Started start_receipt_lens.bat in a new window.'
    } else {
        Write-Problem 'Neither Start-TalliUpper.ps1 nor start_receipt_lens.bat was found.'
        return $false
    }
    Write-Note "Waiting for port $Port (up to 2 minutes)..."
    for ($i = 0; $i -lt 120; $i++) {
        if ((Get-ListenerPids).Count -gt 0) {
            Write-Ok "TalliUpper is running at http://localhost:$Port"
            return $true
        }
        Start-Sleep -Seconds 1
    }
    Write-Problem "TalliUpper did not start listening on port $Port within 2 minutes."
    if (Test-Path $ConsoleLog) {
        Write-Note "Last lines of $ConsoleLog :"
        Get-Content -Path $ConsoleLog -Tail 15 -ErrorAction SilentlyContinue | ForEach-Object { Write-Note "  $_" }
    }
    return $false
}

function Update-Packages([string]$OldRev, [string]$NewRev) {
    $changed = @(git -C $ProjectFolder diff --name-only $OldRev $NewRev -- 'requirements*.txt' 'constraints.txt' 2>$null)
    if ($changed.Count -eq 0) { return $true }
    Write-Step 'Package list changed; updating packages'
    $changed | ForEach-Object { Write-Note "changed: $_" }
    if (-not (Test-Path $VenvPython)) {
        Write-Note 'No .venv yet. start_receipt_lens.bat will install packages on first start.'
        return $true
    }
    $pipArgs = @('-m', 'pip', 'install', '-r', (Join-Path $ProjectFolder 'requirements.txt'))
    # RL-77: hold packages to the exact versions tested on the Dell.
    $constraints = Join-Path $ProjectFolder 'constraints.txt'
    if (Test-Path $constraints) { $pipArgs += @('-c', $constraints) }
    & $VenvPython @pipArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Problem 'Package install failed. Run start_receipt_lens.bat once to retry it.'
        return $false
    }
    # Refresh the same "ready" marker start_receipt_lens.bat uses, so it does
    # not reinstall again next time.
    Push-Location $ProjectFolder
    cmd /c 'copy /b /y requirements.txt + requirements-local.txt + requirements-core.txt + constraints.txt ".venv\.requirements_snapshot" >nul && copy /b /y ".venv\.requirements_snapshot" ".venv\.receipt_lens_ready" >nul'
    Pop-Location
    Write-Ok 'Packages updated.'
    return $true
}

# ---------------------------------------------------------------- shortcut
if ($CreateShortcut) {
    $desktop = [Environment]::GetFolderPath('Desktop')
    $lnkPath = Join-Path $desktop 'Update TalliUpper.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut($lnkPath)
    $lnk.TargetPath = Join-Path $ProjectFolder 'update_talliupper.bat'
    $lnk.WorkingDirectory = $ProjectFolder
    $lnk.Description = 'Stop TalliUpper, pull the latest code, and start it again'
    $lnk.Save()
    Write-Ok "Shortcut created: $lnkPath"
    Finish 0
}

# ---------------------------------------------------------------- update tab on/off
if ($EnableUpdateTab -or $DisableUpdateTab) {
    $dataFolder = if ($env:RECEIPT_DATA_DIR) { $env:RECEIPT_DATA_DIR } else { Join-Path $ProjectFolder 'data' }
    if (-not (Test-Path $dataFolder)) { New-Item -ItemType Directory -Path $dataFolder | Out-Null }
    $state = if ($EnableUpdateTab) { 'on' } else { 'off' }
    Set-Content -Path (Join-Path $dataFolder 'update_tab_enabled') -Value $state -Encoding ASCII
    Write-Ok "Update tab turned $state. Refresh the TalliUpper page to see the change."
    Finish 0
}

Write-Host "TalliUpper update  ($ProjectFolder)" -ForegroundColor Cyan

# ---------------------------------------------------------------- restart only
if ($RestartOnly) {
    if (-not (Stop-TalliUpper)) { Finish 1 }
    if (-not (Start-TalliUpperAgain)) { Finish 1 }
    Finish 0
}

# ---------------------------------------------------------------- 1. checks
Write-Step 'Checking the code folder (nothing is changed yet)'
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Problem 'Git is not installed or not on PATH.'
    Finish 1
}
$inside = git -C $ProjectFolder rev-parse --is-inside-work-tree 2>$null
if ($inside -ne 'true') {
    Write-Problem "$ProjectFolder is not a Git copy (it may be a ZIP download). Update it by downloading the ZIP again."
    Finish 1
}

$current = (git -C $ProjectFolder rev-parse --abbrev-ref HEAD 2>$null) -join ''
if ($current -ne $Branch) {
    Write-Problem "This folder is on branch '$current', not '$Branch'. To switch back, run:"
    Write-Note "git -C `"$ProjectFolder`" switch $Branch"
    Finish 1
}
Write-Ok "On branch $Branch."

$edited = @(git -C $ProjectFolder status --porcelain --untracked-files=no 2>$null)
if ($edited.Count -gt 0) {
    Write-Problem 'These tracked files have local changes, so the update was not pulled:'
    $edited | ForEach-Object { Write-Note "  $_" }
    Write-Note 'Nothing was stopped or changed. Ask Claude how to handle these changes.'
    Finish 1
}
Write-Ok 'No edited tracked files. (Untracked files such as Start-TalliUpper.ps1 are left alone.)'

Write-Note "Getting the latest '$Branch' from GitHub..."
git -C $ProjectFolder fetch origin $Branch
if ($LASTEXITCODE -ne 0) {
    Write-Problem 'Could not reach GitHub (git fetch failed). Check the internet connection. TalliUpper was left running.'
    Finish 1
}

$oldRev = (git -C $ProjectFolder rev-parse HEAD 2>$null) -join ''
$newRev = (git -C $ProjectFolder rev-parse "origin/$Branch" 2>$null) -join ''
$upToDate = ($oldRev -eq $newRev)
if ($upToDate) {
    Write-Ok "Already up to date at $($oldRev.Substring(0,7)). TalliUpper will still be restarted."
} else {
    git -C $ProjectFolder merge-base --is-ancestor HEAD "origin/$Branch" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Problem "This folder has commits that are not on GitHub's '$Branch', so it can't fast-forward."
        Write-Note 'Nothing was stopped or changed. Ask Claude to look at it.'
        Finish 1
    }
    $incoming = @(git -C $ProjectFolder log --oneline "HEAD..origin/$Branch" 2>$null)
    Write-Ok "$($incoming.Count) new commit(s) to pull."
}

# ---------------------------------------------------------------- 2. stop
if (-not (Stop-TalliUpper)) {
    Write-Note 'The update was not pulled, because TalliUpper could not be fully stopped.'
    Finish 1
}

# ---------------------------------------------------------------- 3. pull
$pullOk = $true
if (-not $upToDate) {
    Write-Step 'Pulling the new code (fast-forward only)'
    git -C $ProjectFolder merge --ff-only "origin/$Branch"
    if ($LASTEXITCODE -ne 0) {
        $pullOk = $false
        Write-Problem 'Git refused the update (see its message above; an untracked file may be in the way).'
        Write-Note 'No files were changed. TalliUpper will be restarted on the old version.'
    } else {
        Write-Ok 'New commits:'
        git -C $ProjectFolder log --oneline "$oldRev..HEAD" | ForEach-Object { Write-Note "  $_" }
        if (-not (Update-Packages $oldRev $newRev)) { $pullOk = $false }
    }
}

# ---------------------------------------------------------------- 4. start
$started = Start-TalliUpperAgain
$rev = (git -C $ProjectFolder log -1 --format='%h %s' 2>$null) -join ''
Write-Step 'Summary'
Write-Note "Running revision: $rev"
if ($started -and $pullOk) { Finish 0 } else { Finish 1 }
