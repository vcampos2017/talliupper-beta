# TalliUpper Beta 0.2 — release notes

**Version:** v0.2.0, a pre-release for beta testers. Planned release:
December 3, 2026.

The big change in Beta 0.2 is a **Windows setup file**. You no longer need to
install Python, use PowerShell, or download the code: download
`TalliUpper-Setup-0.2.0.exe`, double-click it, and follow the steps. Beta 0.2
also reads more receipts correctly and remembers more of your choices.

TalliUpper still runs entirely on your own computer. Local OCR reads the
receipt, and the photo is not uploaded.

## Install on Windows

You need Windows 10 or 11 (64-bit) and an internet connection during setup.
No administrator password is needed; TalliUpper installs for your Windows
account only.

1. Download `TalliUpper-Setup-0.2.0.exe` from the Beta 0.2 release page.
   Save it to your **Downloads** folder, not a folder that iCloud Drive or
   OneDrive syncs (running it from there can give a "corrupted and unreadable"
   error). If Edge says the file isn't commonly downloaded, click the arrow
   next to **Delete**, then **Keep anyway**.
2. Double-click the file.
3. Windows shows a blue box, **"Windows protected your PC"**. This appears
   because the setup file is not code signed yet, not because something is
   wrong. Click **More info**, then **Run anyway**.
4. Follow the steps. You can tick "Create a desktop shortcut" and "Start
   TalliUpper in the background when I sign in".
5. Setup downloads the OCR engine (about 1 GB) and the English OCR models. A
   window shows the progress. This takes about 5 to 10 minutes the first time.
6. Open **TalliUpper** from the Start menu. Your browser opens at
   <http://localhost:8520>. Choose **Try included sample**, then
   **Read receipt**, to check everything works.

To stop TalliUpper, open the Start menu and choose **Stop TalliUpper**. It
runs in the background, so there is no window to close.

**Updating later:** download the newer setup file and run it, the same way.
Setup stops TalliUpper, replaces the app, and keeps your receipts. The Update
tab is only for Git copies, so it does not show in the installed copy.

**Uninstalling:** Windows Settings > Apps > Installed apps > TalliUpper >
Uninstall. Your receipts are kept unless you choose to delete them.

More detail, including where files live, is in
[WINDOWS_INSTALLER.md](https://github.com/vcampos2017/talliupper-beta/blob/main/docs/WINDOWS_INSTALLER.md).

Mac and Linux: there is no setup file yet. Install from a Git copy as before
(see [Start from a terminal](https://github.com/vcampos2017/talliupper-beta/blob/main/README.md#start-from-a-terminal)). If you can
test on a Mac or Linux computer, we would love to hear from you.

## Moving from a Beta 0.1 (Git) copy

The installed copy keeps its receipts in its own folder,
`%LOCALAPPDATA%\TalliUpper\data`. A Git copy keeps them in the `data` folder
inside the TalliUpper folder (for example `C:\Users\<you>\talliupper\data`).
**Your Beta 0.1 receipts do not move over by themselves.**

You can keep both. The Git copy stays on <http://localhost:8501> and the
installed copy uses <http://localhost:8520>, so they don't get in each
other's way.

To move your receipts into the installed copy, do this **before** you save
any receipts in the installed copy. Copying replaces the installed copy's
receipts; the two sets are not merged.

1. Stop both copies: close the Git copy's black launcher window, then choose
   **Stop TalliUpper** in the Start menu.
2. Open the Git copy's `data` folder in File Explorer and copy everything in
   it (`receipts.db`, the `receipt_sources` folder, and the settings file).
3. Press **Windows+R**, type `%LOCALAPPDATA%\TalliUpper\data`, and press
   Enter.
4. Paste. If Windows asks, choose **Replace the files in the destination**.
5. Open **TalliUpper** from the Start menu and check your saved receipts are
   listed.

Receipt copies you saved to `Documents\TalliUpper Receipts` (or another
folder you picked) are ordinary files and stay where they are.

## What's new in Beta 0.2

| Change | Ticket |
| --- | --- |
| **Windows setup file.** One download with its own private Python, Start menu shortcuts (including Stop TalliUpper), optional start-at-sign-in, and an uninstaller that keeps your receipts. | RL-103 |
| **Voided entries left out.** When a receipt prints "VOIDED ENTRY" (or VOID, ITEM VOID, CANCELLED), the cancelled item is no longer counted, so the items match the subtotal. | RL-100 |
| **Update tab** (Git copies). Check for updates, then "Update and restart", from the computer or a phone. Off by default. | RL-98 |
| **One-step update** for Git copies: double-click `update_talliupper.bat`. | RL-97 |
| A price is restored when OCR reads its decimal point as a space. | RL-94 |
| The store's header is never offered as a missing item. | RL-95 |
| A price is read correctly when the tax letter looks like a digit ($5.00T). | RL-92 |
| The store is named correctly when its logo is misread (for example "five BELW" for Five Below). | RL-93 |
| No more "Access denied" on the first save on Windows. | RL-91 |
| Save choices are remembered, and saved receipt copies are named Store-Date-Time. | RL-90 |
| Year-first dates in October to December (2026-11-16) no longer become January 1. | RL-89 |
| A noisy "Taxable Total" row is no longer read as an item. | RL-88 |
| The Local AI second opinion is offered automatically when the reading confidence is low (optional; needs Ollama). | RL-80 |

## Known limitations

Always check the review page before saving. These receipts in the test
library still need a manual fix, as in Beta 0.1:

| Receipt | What happens | What to do | Ticket |
| --- | --- | --- | --- |
| Lucky Noodle House (date and time printed together) | The date is left blank. | Enter the date on the review page. | RL-57 |
| Rockler (tax printed on three lines) | OCR reads one tax line a cent low, and the app warns about a $0.01 difference. | Correct the tax to match the receipt. | RL-67 |
| Walmart (faded thermal paper) | Rows too faded to show a price are offered as missing items with no price. | Add those rows and type in their prices. | RL-68 |
| Sherwin-Williams | The store name is saved as "SHERWIN-WILLIAMS." | Edit the name if you like. Items and totals are correct. | RL-69 |

Also carried over from Beta 0.1:

- Amounts on a saved receipt can only be changed by rerunning it and choosing
  **Update saved receipt** (RL-45).
- Payment splits and rewards such as Walmart Cash aren't recorded separately
  (RL-39).
- Faded paper, glare, skew and multi-column receipts reduce accuracy. Currency
  defaults to USD, and dates favor US and ISO formats.

New with the setup file:

- Not code signed yet, so the SmartScreen warning appears (see step 3 above).
- The installed copy only answers on this computer, so you can't open it from
  a phone. To use TalliUpper from a phone, run a Git copy (port 8501).
- The Local AI second opinion needs Ollama, which setup does not install. See
  [LOCAL_AI_EXPERIMENT.md](https://github.com/vcampos2017/talliupper-beta/blob/main/docs/LOCAL_AI_EXPERIMENT.md).
- Windows 10 or 11, 64-bit only. No Mac or Linux setup file yet (RL-83).

## Reporting a misread receipt

1. On the review page, choose **Download OCR Diagnostic JSON**. The file holds
   the text TalliUpper read, not the photo.
2. Open the file and check it for anything personal. Redaction is best-effort.
   Look especially for:
   - names (yours, a cashier's, a server's)
   - street addresses, phone numbers and emails
   - card digits, approval or auth codes, account or loyalty numbers
   - card brand, bank or payment app (for example "Visa", "Capital One",
     "Apple Pay"). Replace these with `CREDIT CARD`.
3. Send the file with a short note on what was wrong, but only if you agree to
   it being kept as an anonymized test receipt.

Each report becomes a test receipt in the library, so that mistake can't come
back unnoticed.
