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

1. Copies TalliUpper and a private Python 3.12 (about 30 MB) to
   `%LOCALAPPDATA%\Programs\TalliUpper`. No administrator prompt.
2. Downloads the Python packages, including the local OCR engine (about 1 GB),
   at the exact versions in `constraints.txt`. A window shows the progress.
   This takes about 5 to 10 minutes the first time.
3. Downloads the English OCR models once, so the first receipt is faster.
4. Adds a **TalliUpper** and a **Stop TalliUpper** shortcut to the Start menu.
   A desktop shortcut and "start when I sign in" are optional checkboxes.

If the download fails (no internet), setup still finishes and TalliUpper
installs the packages the first time it is opened.

## Where things live

| What | Folder | On uninstall |
| --- | --- | --- |
| App, private Python, packages | `%LOCALAPPDATA%\Programs\TalliUpper` | Removed |
| Receipts, settings | `%LOCALAPPDATA%\TalliUpper\data` | Kept, unless the person chooses to delete them |
| OCR models | `%LOCALAPPDATA%\TalliUpper\models` | Same as receipts |
| Logs | `%LOCALAPPDATA%\TalliUpper\logs` | Same as receipts |

The app reads the data folder from `RECEIPT_DATA_DIR` and PaddleOCR reads the
models folder from `PADDLE_PDX_CACHE_HOME`; `Launch-TalliUpper.ps1` sets both.

## How the installed copy runs

- It opens at <http://localhost:8520> and listens on this computer only. A Git
  copy keeps using port 8501, so both can be on the same computer.
- It runs hidden with `pythonw.exe`. Use **Stop TalliUpper** in the Start menu
  to stop it.
- Streamlit's developer menu items (**Deploy**, **Rerun**, **Clear cache**)
  are hidden with `--client.toolbarMode viewer`. A Git copy keeps them.
- The Git-based Update tab is hidden (there is no `.git` folder). To update,
  run a newer setup file. Setup stops TalliUpper, replaces the app files and
  reinstalls packages only if the package list changed.

## Building

GitHub builds and tests the setup file in
`.github/workflows/windows-installer.yml`:

- On a pull request that changes the installer or a requirements file.
- By hand: Actions > windows-installer > Run workflow.
- When a GitHub release is published, the tested setup file is attached to it.

The workflow installs the setup file silently on a clean Windows runner,
checks the packages load, starts TalliUpper, checks the page answers, stops
it, uninstalls it, and checks a stand-in receipt file was kept. Download the
setup file from the run's **Artifacts** section.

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
