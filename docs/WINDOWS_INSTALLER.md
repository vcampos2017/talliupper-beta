# Windows installer (RL-103)

`TalliUpper-Setup-<version>.exe` installs TalliUpper for one Windows user, with
its own private Python, so nobody has to install Python or use PowerShell.

## Downloading and opening the setup file

The setup file is not code signed yet, so Edge and Windows warn about it the
first time. That is expected.

1. Save the file to your **Downloads** folder. Don't save or run it from a
   folder that iCloud Drive or OneDrive keeps in sync: Windows may say the file
   is "corrupted and unreadable" while the sync app is still handling it.
2. If Edge says the file "isn't commonly downloaded", open the download list,
   click the arrow (or **...**) next to **Delete**, and choose **Keep anyway**.
3. Double-click the file. If Windows shows **"Windows protected your PC"**,
   click **More info**, then **Run anyway**.

## What setup does

Setup is standalone (RL-137): it needs no internet connection, and nothing
is downloaded during setup or when TalliUpper reads its first receipt. The
Microsoft Store requires this (policy 10.2.9).

1. Copies TalliUpper, a private Python 3.12 with every package already
   installed (the local OCR engine included, at the exact versions in
   `constraints.txt`), and the OCR models for English, Spanish and Portuguese
   to `%LOCALAPPDATA%\Programs\TalliUpper`. No administrator prompt.
2. Checks that the packages load (about a minute, no window). If they somehow
   don't, it repairs them with pip, which is the only step that needs internet.
3. Adds **Start TalliUpper** (green GO sign) and **Stop TalliUpper** (red
   STOP sign) to the Start menu. A **Start TalliUpper** desktop shortcut
   and "start when I sign in" are optional checkboxes. Setup 0.2.0 named the
   start shortcuts just **TalliUpper**; newer setup files remove the old Start
   menu one, and the old desktop one when the desktop box is ticked.

If that check fails, setup still finishes and TalliUpper tries the repair
again the first time it is opened.

## Where things live

| What | Folder | On uninstall |
| --- | --- | --- |
| App, private Python, packages, OCR models | `%LOCALAPPDATA%\Programs\TalliUpper` | Removed |
| Receipts, settings | `%LOCALAPPDATA%\TalliUpper\data` | Kept, unless the person chooses to delete them |
| OCR models from setup files before RL-137 | `%LOCALAPPDATA%\TalliUpper\models` | Same as receipts (no longer used) |
| Logs | `%LOCALAPPDATA%\TalliUpper\logs` | Same as receipts |

The app reads the data folder from `RECEIPT_DATA_DIR` and PaddleOCR reads the
models folder from `PADDLE_PDX_CACHE_HOME`; `Launch-TalliUpper.ps1` sets both.

## How the installed copy runs

- It opens at <http://localhost:8520> and listens on this computer only. A Git
  copy keeps using port 8501, so both can be on the same computer. To reach it
  from a phone, use Tailscale HTTPS (`tailscale serve --bg 8520`), which hands
  requests to it on the computer itself; see [PHONE_ACCESS.md](PHONE_ACCESS.md).
- It runs hidden with `pythonw.exe`. Use **Stop TalliUpper** in the Start menu
  to stop it. A small window then says "TalliUpper stopped" or "TalliUpper was
  not running". Setup and uninstall stop it without showing that window.
- The shortcut icons are made from `talliupper.ico` by
  `python scripts/make_shortcut_icons.py`. Run it again if the logo changes.
- Streamlit's developer menu items (**Deploy**, **Rerun**, **Clear cache**)
  are hidden with `--client.toolbarMode viewer`. A Git copy keeps them.
- Streamlit's anonymous usage statistics are off, set in
  `app\.streamlit\config.toml` inside the install folder. To opt in, change
  `gatherUsageStats = false` to `true` and restart TalliUpper. Setup keeps
  that file as it is when you install a newer version.
- The Git-based Update tab is hidden (there is no `.git` folder). To update,
  run a newer setup file. Setup stops TalliUpper and replaces the app files,
  the private Python with its packages, and the OCR models. Receipts stay.

## Building

GitHub builds and tests the setup file in
`.github/workflows/windows-installer.yml`:

- On a pull request that changes the installer or a requirements file.
- By hand: Actions > windows-installer > Run workflow.
- When a GitHub release is published, the tested setup file is attached to it.

The workflow blocks the installed Python from the internet with a Windows
Firewall rule, installs the setup file silently on a clean Windows runner,
checks setup used the bundled packages, reads the sample receipt in all three
languages, checks the packages load, starts TalliUpper, checks the page answers, stops
it, uninstalls it, and checks a stand-in receipt file was kept. Download the
setup file from the run's **Artifacts** section.

`build.ps1` installs the packages and downloads the OCR models while it
builds, so the build computer needs internet (about 1 GB) and the setup file
is several hundred MB.

To build on a Windows computer with [Inno Setup 6](https://jrsoftware.org/isdl.php):

```powershell
.\installer\build.ps1 -Version 0.2.0
```

The result is in `installer\Output`.

## Known limits

- Not code signed yet, so Edge and SmartScreen warn about the download. See
  [Downloading and opening the setup file](#downloading-and-opening-the-setup-file).
- Ollama (local AI second opinion) is not installed; it is linked as optional.
- Windows 10 or 11, 64-bit only.
