"""In-app Update tab helpers (RL-98).

The app cannot stop and restart itself from inside its own process, so the
buttons hand the work to ``Update-TalliUpper.ps1`` (RL-97), started as a
separate, detached process. That script does the safety checks, stops every
TalliUpper copy, pulls fast-forward only, and starts TalliUpper again.

The tab is off by default. It only appears on a Windows Git copy where the
owner turned it on with ``update_talliupper.bat -EnableUpdateTab``, which
writes ``on`` to ``update_tab_enabled`` in the data folder.
"""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

UPDATE_SCRIPT_NAME = "Update-TalliUpper.ps1"
ENABLE_MARKER_NAME = "update_tab_enabled"
LAST_UPDATE_LOG = Path("logs") / "last-update.log"
LAUNCH_LOG = Path("logs") / "last-update-launch.log"
BRANCH = "main"

# Windows process creation flags (subprocess has constants only on Windows).
# Not DETACHED_PROCESS: on the Dell, powershell.exe started with it (plus
# CREATE_NO_WINDOW) exits without running the script at all.
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_CREATE_NO_WINDOW = 0x08000000


def update_tab_enabled(project_dir: str | Path, data_dir: str | Path, platform: str | None = None) -> bool:
    """True only where the buttons can work and the owner turned them on."""

    platform = platform or sys.platform
    project = Path(project_dir)
    if not platform.startswith("win"):
        return False
    if not (project / ".git").exists() or not (project / UPDATE_SCRIPT_NAME).is_file():
        return False
    try:
        marker = (Path(data_dir) / ENABLE_MARKER_NAME).read_text(encoding="utf-8-sig")
    except OSError:
        return False
    return marker.strip().lower() == "on"


@dataclass
class UpdateCheck:
    current: str = ""
    incoming: list[str] = field(default_factory=list)
    error: str = ""


def _git(project_dir: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(project_dir), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=_CREATE_NO_WINDOW if sys.platform.startswith("win") else 0,
    )


def check_for_updates(project_dir: str | Path) -> UpdateCheck:
    """Fetch from GitHub and list commits not yet pulled. Changes no files."""

    project = Path(project_dir)
    result = UpdateCheck()
    try:
        current = _git(project, "log", "-1", "--format=%h %s")
        result.current = current.stdout.strip()
        fetched = _git(project, "fetch", "origin", BRANCH, timeout=120)
        if fetched.returncode != 0:
            result.error = "Could not reach GitHub: " + (fetched.stderr.strip() or "git fetch failed")
            return result
        log = _git(project, "log", "--oneline", f"HEAD..origin/{BRANCH}")
        if log.returncode != 0:
            result.error = log.stderr.strip() or "git log failed"
            return result
        result.incoming = [line for line in log.stdout.splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError) as exc:
        result.error = f"Git could not run: {exc}"
    return result


def update_command(project_dir: str | Path, restart_only: bool) -> list[str]:
    script = Path(project_dir) / UPDATE_SCRIPT_NAME
    command = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-LogFile",
        str(Path(project_dir) / LAST_UPDATE_LOG),
    ]
    if restart_only:
        command.append("-RestartOnly")
    return command


def launch_update(project_dir: str | Path, restart_only: bool = False) -> None:
    """Start the update script in its own hidden process group.

    PowerShell's own output goes to logs/last-update-launch.log, so a script
    that fails before it can write last-update.log still leaves a trace.
    """

    project = Path(project_dir)
    command = update_command(project, restart_only)
    base_flags = _CREATE_NEW_PROCESS_GROUP | _CREATE_NO_WINDOW
    launch_log = project / LAUNCH_LOG
    launch_log.parent.mkdir(parents=True, exist_ok=True)
    with open(launch_log, "wb") as output:
        kwargs = dict(
            cwd=str(project),
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            close_fds=True,
        )
        try:
            # Leave TalliUpper's job object (it runs inside one on the Dell),
            # so stopping the app cannot take the script down with it.
            subprocess.Popen(command, creationflags=base_flags | _CREATE_BREAKAWAY_FROM_JOB, **kwargs)
        except OSError:
            # The job does not allow breaking away; stopping the app's
            # processes still leaves this one running.
            subprocess.Popen(command, creationflags=base_flags, **kwargs)


def update_started(project_dir: str | Path, launched_at: float, timeout: float = 10.0, poll: float = 0.25) -> bool:
    """True once the script has (re)written last-update.log after launched_at."""

    path = Path(project_dir) / LAST_UPDATE_LOG
    deadline = time.monotonic() + timeout
    while True:
        try:
            if path.stat().st_mtime >= launched_at - 1:
                return True
        except OSError:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll)


# Printed by Update-TalliUpper.ps1 when another run holds logs/update.lock.
ALREADY_RUNNING_MARKER = "ALREADY RUNNING:"


def update_already_running(project_dir: str | Path) -> bool:
    """True if the last launch exited because another update was in progress."""

    return ALREADY_RUNNING_MARKER in read_launch_output(project_dir)


def read_launch_output(project_dir: str | Path, limit: int = 2000) -> str:
    try:
        raw = (Path(project_dir) / LAUNCH_LOG).read_bytes()
    except OSError:
        return ""
    return raw.decode("utf-8", errors="replace").strip()[-limit:]


@dataclass
class LastUpdate:
    when: datetime | None = None
    succeeded: bool | None = None
    lines: list[str] = field(default_factory=list)


def read_last_update(project_dir: str | Path) -> LastUpdate | None:
    """Summary of the last update run from the app, or None if there was none."""

    path = Path(project_dir) / LAST_UPDATE_LOG
    try:
        raw = path.read_bytes()
        stat = path.stat()
    except OSError:
        return None
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", errors="replace")
    else:
        text = raw.decode("utf-8-sig", errors="replace")
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    succeeded = None
    for line in reversed(lines):
        if line.startswith("RESULT:"):
            succeeded = line.strip() == "RESULT: OK"
            break
    keep = [
        line.strip()
        for line in lines
        if line.strip().startswith(("OK:", "PROBLEM:", "RESULT:", "Running revision:"))
    ]
    return LastUpdate(
        when=datetime.fromtimestamp(stat.st_mtime),
        succeeded=succeeded,
        lines=keep,
    )
