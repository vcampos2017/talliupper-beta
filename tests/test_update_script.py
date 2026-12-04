"""Basic checks for the Windows one-step update script (RL-97)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "Update-TalliUpper.ps1"
WRAPPER = ROOT / "update_talliupper.bat"


def test_update_script_files_exist():
    assert SCRIPT.is_file()
    assert WRAPPER.is_file()


def test_update_script_is_ascii_for_windows_powershell():
    # Windows PowerShell 5.1 reads BOM-less files as ANSI, so non-ASCII
    # characters would be garbled.
    SCRIPT.read_bytes().decode("ascii")
    WRAPPER.read_bytes().decode("ascii")


def test_update_script_never_discards_local_work():
    text = SCRIPT.read_text().lower()
    for forbidden in ("git stash", "git clean", "git reset", "git checkout --", "remove-item"):
        assert forbidden not in text, forbidden
    assert "merge --ff-only" in text


def test_wrapper_calls_script_with_pause():
    text = WRAPPER.read_text()
    assert "Update-TalliUpper.ps1" in text
    assert "-PauseAtEnd" in text
