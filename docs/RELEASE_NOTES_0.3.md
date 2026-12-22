# TalliUpper Beta 0.3 — release notes

**Version:** v0.3.0, a pre-release for beta testers, December 2026.

Beta 0.3 is about **less waiting and less lost work**. Drop receipt photos
into Talli's Case Files and review them later, read a saved receipt again
with the newest reader, and pick up an unfinished review on any device. The
**setup file now works offline**: the OCR engine and models are inside it, so
nothing is downloaded during setup. It also reads more kinds of receipts:
Walmart app order screenshots, gas pump receipts, Costco, and identical items
scanned back to back.

TalliUpper still runs entirely on your own computer. Local OCR reads the
receipt, and the photo is not uploaded.

## Install on Windows

You need Windows 10 or 11 (64-bit). Setup needs no internet connection; only
the download of the setup file itself (about 290 MB) does.
No administrator password is needed; TalliUpper installs for your Windows
account only.

1. Download `TalliUpper-Setup-0.3.0.exe` from the Beta 0.3 release page.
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
5. Setup copies TalliUpper, its private Python, the OCR engine and the OCR
   models (English, Spanish and Portuguese). Nothing is downloaded. It takes
   a few minutes; the last step checks everything loads.
6. Open **TalliUpper** from the Start menu. Your browser opens at
   <http://localhost:8520>. Choose **Try included sample**, then
   **Read receipt**, to check everything works.

To stop TalliUpper, open the Start menu and choose **Stop TalliUpper**. It
runs in the background, so there is no window to close.

**Updating from Beta 0.2:** download `TalliUpper-Setup-0.3.0.exe` and run
it the same way. Setup stops TalliUpper, replaces the app, and keeps your
receipts and photos. It also replaces the OCR engine and models with the
bundled ones; the models Beta 0.2 downloaded to
`%LOCALAPPDATA%\TalliUpper\models` are no longer used. The Update
tab is only for Git copies, so it does not show in the installed copy.

**Uninstalling:** Windows Settings > Apps > Installed apps > TalliUpper >
Uninstall. Your receipts are kept unless you choose to delete them.

More detail, including where files live, is in
[WINDOWS_INSTALLER.md](https://github.com/vcampos2017/talliupper-beta/blob/main/docs/WINDOWS_INSTALLER.md).

Mac and Linux: there is no setup file yet. Install from a Git copy as before
(see [Start from a terminal](https://github.com/vcampos2017/talliupper-beta/blob/main/README.md#start-from-a-terminal)). If you can
test on a Mac or Linux computer, we would love to hear from you.

## What's new in Beta 0.3

| Change | Ticket |
| --- | --- |
| **Offline setup file.** The OCR engine (at the tested versions) and the English, Spanish and Portuguese OCR models are inside the setup file, so setup and the first receipt need no internet. Needed for the Microsoft Store. | RL-137 |
| **Talli's Case Files.** Drop photos or PDFs into `Documents\TalliUpper Case Files` (or use **Add to Talli's Case Files** on a phone). TalliUpper reads them in the background and keeps them under Unfinished receipts until you review them. | RL-114 |
| **Unfinished receipts.** A review you didn't finish is kept, even if the phone's browser reloads or the computer restarts. Resume or Discard it from the list, or clear out older ones in one go. | RL-107 |
| **Reprocess a saved receipt.** Read a saved receipt again from its stored photo with the newest reader, see what changed, and choose Update saved receipt. Nothing changes until you click it. | RL-129 |
| **Discard this review** button on the Verify and save step. | RL-131 |
| **Save test report.** One sidebar button saves a named report of the page you're on (HTML + JSON), with Print and Share. Handy for sending us a problem. | RL-130 |
| **Duplicate clean-up** in Saved receipts finds receipts saved twice and lets you mark or keep them. | RL-116 |
| The **Local AI second opinion** is kept with the review, so a reload or Resume shows it again without waiting for the model. | RL-122 |
| **Identical items scanned back to back** are no longer dropped when OCR merges their prices. | RL-128 |
| **Walmart app order screenshots** (several screenshots of one order) are read in the right order, with quantities from the "each" price. | RL-123, RL-124, RL-125 |
| **Gas pump receipts** read the fuel line (gallons, price per gallon, amount). | RL-121 |
| **Costco** receipts are recognized without the logo, with the footer date and ITEMS SOLD count. | — |
| **Start / Stop shortcuts** with green GO and red STOP icons, a desktop Start shortcut, and a message when TalliUpper is stopped. | RL-113 |
| **Usage statistics off.** Streamlit's anonymous usage statistics are now off by default; you can opt in. | RL-112 |
| Package versions are fixed to the set we tested, so everyone installs the same thing. | RL-77 |
| The phone address can use https (a padlock) through Tailscale (guide in PHONE_ACCESS.md, Git copies). | RL-119 |

## Known limitations

Always check the review page before saving. Still open from Beta 0.2:

| Receipt | What happens | What to do | Ticket |
| --- | --- | --- | --- |
| Lucky Noodle House (date and time printed together) | The date is left blank. | Enter the date on the review page. | RL-57 |
| Rockler (tax printed on three lines) | OCR reads one tax line a cent low, and the app warns about a $0.01 difference. | Correct the tax to match the receipt. | RL-67 |
| Walmart (faded thermal paper) | Rows too faded to show a price are offered as missing items with no price. | Add those rows and type in their prices. | RL-68 |
| Sherwin-Williams | The store name is saved as "SHERWIN-WILLIAMS." | Edit the name if you like. Items and totals are correct. | RL-69 |
| Some receipts | The store name can be an address or city line. | Fix the store name on the review page. | RL-118 |
| Restaurant receipts | Split checks, seat labels and $0.00 modifiers aren't understood yet. | Check items and totals by hand. | RL-106 |

Also carried over:

- Payment splits and rewards such as Walmart Cash aren't recorded separately
  (RL-39).
- Faded paper, glare, skew and multi-column receipts reduce accuracy. Currency
  defaults to USD, and dates favor US and ISO formats.
- Not code signed yet, so the SmartScreen warning appears (see step 3 above).
- The setup file is larger (about 290 MB) because the OCR engine is inside it.
- The installed copy only answers on this computer. To use TalliUpper from a
  phone, run a Git copy (port 8501).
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
