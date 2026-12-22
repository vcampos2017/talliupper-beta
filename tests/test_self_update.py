"""In-app Update tab helpers (RL-98)."""

import os
import subprocess
from pathlib import Path

from receipt_reader import self_update
from receipt_reader.self_update import (
    check_for_updates,
    read_last_update,
    update_command,
    update_tab_enabled,
)


def make_project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project"
    (project / ".git").mkdir(parents=True)
    (project / "Update-TalliUpper.ps1").write_text("# script", encoding="ascii")
    data = project / "data"
    data.mkdir()
    return project, data


def test_update_tab_off_by_default(tmp_path):
    project, data = make_project(tmp_path)
    assert not update_tab_enabled(project, data, platform="win32")


def test_update_tab_on_when_enabled_on_windows(tmp_path):
    project, data = make_project(tmp_path)
    (data / "update_tab_enabled").write_text("on\r\n", encoding="ascii")
    assert update_tab_enabled(project, data, platform="win32")


def test_update_tab_off_when_turned_off(tmp_path):
    project, data = make_project(tmp_path)
    (data / "update_tab_enabled").write_text("off", encoding="ascii")
    assert not update_tab_enabled(project, data, platform="win32")


def test_update_tab_hidden_where_it_cannot_work(tmp_path):
    project, data = make_project(tmp_path)
    (data / "update_tab_enabled").write_text("on", encoding="ascii")
    assert not update_tab_enabled(project, data, platform="darwin")
    assert not update_tab_enabled(project, data, platform="linux")
    (project / "Update-TalliUpper.ps1").rename(project / "other.ps1")
    assert not update_tab_enabled(project, data, platform="win32")


def test_update_tab_hidden_on_zip_install(tmp_path):
    project, data = make_project(tmp_path)
    (data / "update_tab_enabled").write_text("on", encoding="ascii")
    (project / ".git").rmdir()
    assert not update_tab_enabled(project, data, platform="win32")


def test_update_command_passes_log_and_restart_only(tmp_path):
    command = update_command(tmp_path, restart_only=True)
    assert command[0] == "powershell.exe"
    assert str(tmp_path / "Update-TalliUpper.ps1") in command
    assert command[command.index("-LogFile") + 1] == str(tmp_path / "logs" / "last-update.log")
    assert command[-1] == "-RestartOnly"
    assert "-RestartOnly" not in update_command(tmp_path, restart_only=False)
    assert "-PauseAtEnd" not in update_command(tmp_path, restart_only=False)


def write_log(project: Path, text: str, encoding: str = "utf-8-sig") -> None:
    (project / "logs").mkdir(parents=True, exist_ok=True)
    (project / "logs" / "last-update.log").write_text(text, encoding=encoding)


def test_read_last_update_none_when_never_run(tmp_path):
    assert read_last_update(tmp_path) is None


def test_read_last_update_success(tmp_path):
    write_log(
        tmp_path,
        "TalliUpper update started\n== Checking\nOK: On branch main.\n   noise\n"
        "   Running revision: abc1234 Merge pull request #1\nRESULT: OK\n",
    )
    last = read_last_update(tmp_path)
    assert last.succeeded is True
    assert last.lines == [
        "OK: On branch main.",
        "Running revision: abc1234 Merge pull request #1",
        "RESULT: OK",
    ]


def test_read_last_update_problem_utf16(tmp_path):
    write_log(tmp_path, "PROBLEM: These tracked files have local changes\nRESULT: PROBLEM\n", "utf-16")
    last = read_last_update(tmp_path)
    assert last.succeeded is False
    assert last.lines[0].startswith("PROBLEM: These tracked files")


def test_read_last_update_still_running(tmp_path):
    write_log(tmp_path, "TalliUpper update started\nOK: On branch main.\n")
    assert read_last_update(tmp_path).succeeded is None


def git(cwd: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=env).stdout


def test_check_for_updates_lists_new_commits_without_changing_files(tmp_path):
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    (origin / "a.txt").write_text("1")
    git(origin, "add", "a.txt")
    git(origin, "commit", "-q", "-m", "first")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    (origin / "a.txt").write_text("2")
    git(origin, "commit", "-q", "-am", "second change")

    result = check_for_updates(clone)
    assert result.error == ""
    assert len(result.incoming) == 1 and result.incoming[0].endswith("second change")
    assert result.current.endswith("first")
    assert (clone / "a.txt").read_text() == "1"


def test_check_for_updates_reports_unreachable_remote(tmp_path):
    clone = tmp_path / "clone"
    clone.mkdir()
    git(clone, "init", "-q", "-b", "main")
    git(clone, "remote", "add", "origin", str(tmp_path / "missing"))
    result = check_for_updates(clone)
    assert result.error.startswith("Could not reach GitHub")


def test_launch_update_falls_back_without_breakaway(tmp_path, monkeypatch):
    calls = []

    def fake_popen(command, creationflags=0, **kwargs):
        calls.append(creationflags)
        if creationflags & self_update._CREATE_BREAKAWAY_FROM_JOB:
            raise OSError("access denied")

    monkeypatch.setattr(self_update.subprocess, "Popen", fake_popen)
    self_update.launch_update(tmp_path, restart_only=True)
    assert len(calls) == 2
    assert not calls[1] & self_update._CREATE_BREAKAWAY_FROM_JOB


APP_PATH = Path(__file__).parents[1] / "app.py"


def test_app_hides_update_tab_by_default(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path / "data"))
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs][:6] == [
        "Scan or enter",
        "Saved receipts",
        "Expense totals",
        "Item insights",
        "Export center",
        "Learn the pipeline",
    ]
    assert "Update" not in [tab.label for tab in app.tabs]
    assert not any(button.label == "Update and restart" for button in app.button)


def test_app_update_tab_buttons_need_confirmation(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    launched = []
    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(self_update, "update_tab_enabled", lambda *args, **kwargs: True)
    monkeypatch.setattr(self_update, "read_last_update", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        self_update, "launch_update", lambda project, restart_only=False: launched.append(restart_only)
    )
    monkeypatch.setattr(self_update, "update_started", lambda *args, **kwargs: True)

    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    assert not app.exception
    assert "Update" in [tab.label for tab in app.tabs]
    update_button = next(b for b in app.button if b.label == "Update and restart")
    restart_button = next(b for b in app.button if b.label == "Restart TalliUpper")
    assert update_button.disabled and restart_button.disabled

    next(c for c in app.checkbox if c.key == "update_confirm").check().run()
    next(b for b in app.button if b.label == "Restart TalliUpper").click().run()
    assert not app.exception
    assert launched == [True]
    assert any("Restarting now" in w.value for w in app.warning)



def test_launch_update_never_uses_detached_process(tmp_path, monkeypatch):
    # powershell.exe started with DETACHED_PROCESS exits without running
    # the script on Windows (RL-98 Dell check).
    calls = []
    monkeypatch.setattr(
        self_update.subprocess, "Popen", lambda command, creationflags=0, **kwargs: calls.append((creationflags, kwargs))
    )
    self_update.launch_update(tmp_path)
    flags, kwargs = calls[0]
    assert not flags & 0x00000008
    assert flags & self_update._CREATE_NO_WINDOW
    assert kwargs["stdout"].name == str(tmp_path / "logs" / "last-update-launch.log")


def test_update_started_sees_fresh_log(tmp_path):
    import time

    launched_at = time.time()
    write_log(tmp_path, "TalliUpper update started\n")
    assert self_update.update_started(tmp_path, launched_at, timeout=0.1, poll=0.01)


def test_update_started_ignores_old_log(tmp_path):
    import time

    write_log(tmp_path, "old run\n")
    old = time.time() - 3600
    os.utime(tmp_path / "logs" / "last-update.log", (old, old))
    assert not self_update.update_started(tmp_path, time.time(), timeout=0.1, poll=0.01)
    assert not self_update.update_started(tmp_path / "missing", time.time(), timeout=0.1, poll=0.01)


def test_read_launch_output(tmp_path):
    assert self_update.read_launch_output(tmp_path) == ""
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "last-update-launch.log").write_bytes(b"File cannot be loaded\r\n")
    assert self_update.read_launch_output(tmp_path) == "File cannot be loaded"


def test_app_says_so_when_update_script_does_not_start(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(self_update, "update_tab_enabled", lambda *args, **kwargs: True)
    monkeypatch.setattr(self_update, "read_last_update", lambda *args, **kwargs: None)
    monkeypatch.setattr(self_update, "launch_update", lambda project, restart_only=False: None)
    monkeypatch.setattr(self_update, "update_started", lambda *args, **kwargs: False)
    monkeypatch.setattr(self_update, "read_launch_output", lambda *args, **kwargs: "boom")

    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    next(c for c in app.checkbox if c.key == "update_confirm").check().run()
    next(b for b in app.button if b.label == "Restart TalliUpper").click().run()
    assert not app.exception
    assert any("did not start" in e.value for e in app.error)
    assert not any("Restarting now" in w.value for w in app.warning)


def test_update_already_running_reads_the_launch_log(tmp_path):
    assert not self_update.update_already_running(tmp_path)
    (tmp_path / "logs").mkdir()
    launch_log = tmp_path / "logs" / "last-update-launch.log"
    launch_log.write_text(
        "ALREADY RUNNING: another TalliUpper update is in progress. This one did nothing.\r\n",
        encoding="utf-8",
    )
    assert self_update.update_already_running(tmp_path)
    launch_log.write_text("Some other PowerShell error\r\n", encoding="utf-8")
    assert not self_update.update_already_running(tmp_path)


def test_update_script_takes_its_lock_before_touching_the_log():
    script = (Path(__file__).resolve().parents[1] / "Update-TalliUpper.ps1").read_text(encoding="utf-8")
    lock = script.index("[System.IO.FileShare]::None")
    assert lock < script.index("Set-Content -Path $LogFile")
    assert self_update.ALREADY_RUNNING_MARKER in script
