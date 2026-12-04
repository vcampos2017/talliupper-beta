"""Static checks for the Windows installer (RL-103).

The installer is compiled and tested end to end on a Windows runner by
.github/workflows/windows-installer.yml. These tests guard the promises that
matter most to people: receipts are never inside the folder that uninstall
removes, installed copies do not collide with a Git copy, and only this
installed copy is ever stopped.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
INSTALLER = ROOT / "installer"
ISS = (INSTALLER / "TalliUpper.iss").read_text(encoding="utf-8")
LAUNCH = (INSTALLER / "Launch-TalliUpper.ps1").read_text(encoding="utf-8")
PACKAGES = (INSTALLER / "Install-Packages.ps1").read_text(encoding="utf-8")
STOP = (INSTALLER / "Stop-TalliUpper.ps1").read_text(encoding="utf-8")
BUILD = (INSTALLER / "build.ps1").read_text(encoding="utf-8")
WORKFLOW = (ROOT / ".github" / "workflows" / "windows-installer.yml").read_text(encoding="utf-8")


def _section(name: str) -> str:
    match = re.search(rf"^\[{name}\]\n(.*?)(?=^\[|\Z)", ISS, re.S | re.M)
    assert match, f"[{name}] section missing"
    return match.group(1)


def test_installs_per_user_without_admin_to_a_fixed_folder() -> None:
    setup = _section("Setup")
    assert "PrivilegesRequired=lowest" in setup
    assert r"DefaultDirName={localappdata}\Programs\{#AppName}" in setup
    # A chosen folder could be the receipts folder, which uninstall must never remove.
    assert "DisableDirPage=yes" in setup


def test_receipts_live_outside_the_install_folder() -> None:
    data_root = r"Join-Path $env:LOCALAPPDATA 'TalliUpper'"
    assert data_root in LAUNCH
    assert data_root in PACKAGES
    assert r"$env:RECEIPT_DATA_DIR = Join-Path $DataRoot 'data'" in LAUNCH
    assert r"$env:PADDLE_PDX_CACHE_HOME = Join-Path $DataRoot 'models'" in LAUNCH
    # {localappdata}\TalliUpper is not inside {localappdata}\Programs\TalliUpper.
    assert r"ExpandConstant('{localappdata}\TalliUpper')" in ISS


def test_uninstall_keeps_receipts_unless_the_person_says_yes() -> None:
    uninstall_delete = _section("UninstallDelete")
    deletes = [line for line in uninstall_delete.splitlines() if line.startswith("Type:")]
    assert deletes == ['Type: filesandordirs; Name: "{app}"']
    assert "MB_YESNO or MB_DEFBUTTON2" in ISS  # "No" is the default button
    assert "(not UninstallSilent)" in ISS
    assert "DelTree(DataRoot(), True, True, True)" in ISS


def test_app_ships_the_files_app_py_reads_from_its_folder() -> None:
    files = _section("Files")
    for source in (r"..\app.py", r"..\receipt_reader\*", r"..\assets\*", r"..\sample_data\*", r"..\requirements*.txt"):
        assert f'Source: "{source}"' in files
    app_py = (ROOT / "app.py").read_text(encoding="utf-8")
    used = set(re.findall(r'BASE_DIR / "([^"]+)"', app_py))
    assert used <= {".env", "data", "sample_data", "assets"}


def test_every_requirements_file_is_shipped() -> None:
    # requirements.txt pulls in the others with -r, so all must be copied.
    assert sorted(path.name for path in ROOT.glob("requirements*.txt"))
    assert r'Source: "..\requirements*.txt"; DestDir: "{app}\app"' in ISS


def test_installed_copy_uses_its_own_port_on_this_computer_only() -> None:
    assert "$Port = 8520" in LAUNCH
    assert "-LocalPort 8501" not in LAUNCH
    assert "'--server.address', 'localhost'" in LAUNCH
    assert "'--server.headless', 'true'" in LAUNCH
    assert "'--browser.gatherUsageStats', 'false'" in LAUNCH
    assert "'--client.toolbarMode', 'viewer'" in LAUNCH


def test_launcher_only_reuses_a_port_held_by_this_install() -> None:
    assert "function Test-OurProcess" in LAUNCH
    assert "StartsWith($InstallDir" in LAUNCH
    assert "Another program is already using port" in LAUNCH


def test_launcher_runs_hidden_and_isolated_from_other_pythons() -> None:
    assert r"'python\pythonw.exe'" in LAUNCH
    assert "-WindowStyle Hidden" in LAUNCH
    assert "$env:PYTHONNOUSERSITE = '1'" in LAUNCH
    assert "$env:PYTHONNOUSERSITE = '1'" in PACKAGES


def test_launcher_installs_missing_packages_in_a_visible_window() -> None:
    assert "if (-not (Test-Path -LiteralPath $ReadyMarker))" in LAUNCH
    assert "'-PauseOnError'" in LAUNCH


def test_stop_script_only_stops_this_installed_python() -> None:
    assert "Get-Process -Name 'python', 'pythonw'" in STOP
    assert "StartsWith($pythonFolder" in STOP
    assert "8501" not in STOP


def test_setup_and_uninstall_stop_the_installed_copy_first() -> None:
    assert "function PrepareToInstall" in ISS
    assert "RunTool('Stop-TalliUpper.ps1'" in ISS
    assert "{#StopParams}" in _section("UninstallRun")


def test_packages_are_pinned_and_reinstalled_when_the_list_changes() -> None:
    assert "'-c', $Constraints" in PACKAGES
    assert "-Filter 'requirements*.txt'" in PACKAGES
    assert "== constraints.txt" in PACKAGES
    assert "import paddle, paddleocr, pypdfium2, pillow_heif, reportlab, streamlit" in PACKAGES
    assert "pip freeze" in BUILD
    assert "constraints.txt" in _section("Files")


def test_powershell_51_safe_python_one_liners() -> None:
    # Windows PowerShell 5.1 strips embedded double quotes from native
    # arguments, so Python code passed with -c must not contain any.
    for script in (PACKAGES, LAUNCH):
        for code in re.findall(r"-c (\"[^\"]*\"|'[^']*')", script):
            assert '"' not in code[1:-1], code


def test_build_checks_the_python_download() -> None:
    assert re.search(r"\$PythonSha256 = '[0-9a-f]{64}'", BUILD)
    assert "Get-FileHash" in BUILD
    version = re.search(r"\$PythonVersion = '([0-9.]+)'", BUILD).group(1)
    assert f'#define PythonVersion "{version}"' in ISS


def test_shortcuts_and_tasks() -> None:
    icons = _section("Icons")
    assert r"{autoprograms}\{#AppName}\{#AppName}" in icons
    assert r"{autoprograms}\{#AppName}\Stop TalliUpper" in icons
    assert "Tasks: desktopicon" in icons
    assert "{userstartup}" in icons and "-NoBrowser" in icons
    tasks = _section("Tasks")
    assert tasks.count("Flags: unchecked") == 2


def test_update_tab_stays_hidden_on_installed_copies() -> None:
    from receipt_reader.self_update import update_tab_enabled

    # Installed copies have no .git folder, so the Git-based Update tab is off.
    assert "..\\.git" not in ISS
    assert update_tab_enabled(INSTALLER, INSTALLER, platform="win32") is False


def test_workflow_installs_starts_and_uninstalls() -> None:
    assert "runs-on: windows-latest" in WORKFLOW
    assert "/VERYSILENT" in WORKFLOW
    assert "_stcore/health" in WORKFLOW
    assert "unins000.exe" in WORKFLOW
    assert "keep-me.txt" in WORKFLOW
    assert "gh release upload" in WORKFLOW


def test_no_psscriptroot_in_param_defaults() -> None:
    # Windows PowerShell 5.1 leaves $PSScriptRoot empty inside param().
    for script in (LAUNCH, PACKAGES, STOP):
        params = re.search(r"param\((.*?)\n\)", script, re.S).group(1)
        assert "$PSScriptRoot" not in params
