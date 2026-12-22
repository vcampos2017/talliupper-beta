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
    # RL-137: the OCR models ship inside the install folder.
    assert r"$env:PADDLE_PDX_CACHE_HOME = Join-Path $InstallDir 'models'" in LAUNCH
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


def _icon_line(name: str) -> str:
    lines = [line for line in _section("Icons").splitlines() if line.startswith(f'Name: "{name}"')]
    assert len(lines) == 1, f"shortcut {name} missing"
    return lines[0]


def test_shortcuts_and_tasks() -> None:
    icons = _section("Icons")
    # RL-113: the start shortcut says what it does, next to "Stop TalliUpper".
    start = _icon_line(r"{autoprograms}\{#AppName}\Start TalliUpper")
    stop = _icon_line(r"{autoprograms}\{#AppName}\Stop TalliUpper")
    assert "{#LaunchParams}" in start
    assert "{#StopShortcutParams}" in stop
    assert r"{autoprograms}\{#AppName}\{#AppName}" not in icons
    desktop = _icon_line(r"{autodesktop}\Start TalliUpper")
    assert "Tasks: desktopicon" in desktop and r"{app}\talliupper-start.ico" in desktop
    assert "Tasks: desktopicon" in icons
    assert "{userstartup}" in icons and "-NoBrowser" in icons
    tasks = _section("Tasks")
    assert tasks.count("Flags: unchecked") == 2


def test_upgrade_removes_the_old_start_shortcut() -> None:
    """RL-113: 0.2.0 named the start shortcut just "TalliUpper"."""
    install_delete = _section("InstallDelete")
    assert r'Type: files; Name: "{autoprograms}\{#AppName}\{#AppName}.lnk"' in install_delete
    assert r'Type: files; Name: "{autodesktop}\{#AppName}.lnk"; Tasks: desktopicon' in install_delete
    assert "'Old \"TalliUpper\" Start menu shortcut still there'" in WORKFLOW


def test_start_and_stop_shortcuts_have_their_own_icons() -> None:
    from PIL import Image

    files = _section("Files")
    for kind in ("start", "stop"):
        assert f'Source: "talliupper-{kind}.ico"; DestDir: "{{app}}"' in files
        with Image.open(INSTALLER / f"talliupper-{kind}.ico") as icon:
            assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= set(icon.info["sizes"])
    assert r"{app}\talliupper-start.ico" in _icon_line(r"{autoprograms}\{#AppName}\Start TalliUpper")
    assert r"{app}\talliupper-stop.ico" in _icon_line(r"{autoprograms}\{#AppName}\Stop TalliUpper")


def test_stop_shortcut_says_whether_it_stopped() -> None:
    """RL-113: the shortcut runs hidden, so Stop shows a message box instead."""
    assert "[switch]$ShowMessage" in STOP
    assert "'TalliUpper stopped." in STOP
    assert "'TalliUpper was not running.'" in STOP
    assert "MessageBox]::Show(" in STOP
    assert "#define StopShortcutParams StopParams + ' -ShowMessage'" in ISS
    # Setup, uninstall and CI must never wait for someone to click OK.
    assert "-ShowMessage" not in _section("UninstallRun")
    assert "RunTool('Stop-TalliUpper.ps1', ''," in ISS
    assert "-ShowMessage" not in WORKFLOW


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


def test_usage_stats_off_by_default_and_the_person_can_opt_in() -> None:
    """RL-112: config.toml decides, ships off, and an update keeps their choice."""
    config = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert re.search(r"^\[browser\]\s*\ngatherUsageStats = false$", config, re.M)
    assert "gatherUsageStats" not in LAUNCH
    assert "-WorkingDirectory $AppFolder" in LAUNCH
    assert (
        r'Source: "..\.streamlit\config.toml"; DestDir: "{app}\app\.streamlit"; '
        "Flags: onlyifdoesntexist"
    ) in ISS


def test_setup_file_is_standalone_and_downloads_nothing() -> None:
    """RL-137: Microsoft Store policy 10.2.9 needs an offline installer."""
    files = _section("Files")
    # Packages are installed into the private Python at build time, with the
    # same script setup runs, so the "packages ready" marker matches.
    assert "Install-Packages.ps1" in BUILD
    assert "-InstallDir $BuildFolder -AppFolder $RepoRoot" in BUILD
    assert "'.talliupper_packages_ready'" in BUILD
    assert 'Source: "build\\python\\*"; DestDir: "{app}\\python"' in files
    # OCR models for every receipt language the app offers.
    app_py = (ROOT / "app.py").read_text(encoding="utf-8")
    languages = re.search(r"^LANGUAGES = \{(.*?)\}", app_py, re.M).group(1)
    codes = re.findall(r'": "([a-z]+)"', languages)
    build_codes = re.search(r"\$OcrLanguages = @\((.*?)\)", BUILD).group(1)
    assert sorted(codes) == sorted(re.findall(r"'([a-z]+)'", build_codes))
    assert 'Source: "build\\models\\*"; DestDir: "{app}\\models"' in files
    assert r"$ModelsFolder = Join-Path $InstallDir 'models'" in PACKAGES
    assert "$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = 'True'" in LAUNCH
    # Setup only checks the bundled packages; no 1 GB download wording.
    assert "Downloading the local OCR engine" not in ISS
    assert "-SkipModels" in ISS
    info = (INSTALLER / "setup-info.txt").read_text(encoding="utf-8")
    assert "does not need an internet connection" in info
    # CI proves it with the installed Python blocked from the internet.
    assert "-Direction Outbound -Action Block" in WORKFLOW
    assert "TalliUpper packages are already installed." in WORKFLOW
    assert "TalliUpper packages are already installed." in PACKAGES
    assert "Offline OCR ok" in WORKFLOW


def test_upgrade_replaces_the_bundled_python_and_models() -> None:
    """RL-137: packages dropped in a newer version must not linger."""
    install_delete = _section("InstallDelete")
    assert 'Type: filesandordirs; Name: "{app}\\python"\n' in install_delete
    assert 'Type: filesandordirs; Name: "{app}\\models"' in install_delete
    assert "LZMAUseSeparateProcess=yes" in _section("Setup")
