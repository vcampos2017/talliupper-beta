<p align="center">
  <img src="assets/talliupper_mascot.webp" alt="Talli, the coffee-cup detective" width="140">
</p>

<h1 align="center">TalliUpper</h1>

<p align="center"><b>Know what you spent it <i>on</i>.</b></p>

<p align="center">
  <a href="https://github.com/vcampos2017/talliupper-beta/actions/workflows/tests.yml"><img src="https://github.com/vcampos2017/talliupper-beta/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <a href="https://github.com/vcampos2017/talliupper-beta/releases/latest"><img src="https://img.shields.io/github/v/release/vcampos2017/talliupper-beta?include_prereleases&label=beta" alt="latest beta"></a>
  <img src="https://img.shields.io/badge/runs%20on-your%20PC-2ea44f" alt="runs on your PC">
</p>

TalliUpper turns a photo of a receipt into an item-by-item record of what you
bought: eggs, ground beef, motor oil, dog food. It runs on your own computer.
Your receipts never leave your PC.

**[⬇ Download the Windows setup file](https://github.com/vcampos2017/talliupper-beta/releases/latest)**
(Windows 10 or 11, no Python needed) · [Setup steps](#get-started-on-windows) ·
[Watch the 1-minute demo](https://youtu.be/ANqxiu-Cw3A)

> TalliUpper is in beta. It is free for personal and household use. Please check
> every receipt before you save it.

## Why I built this

I first used Microsoft Money in the 1990s. It came with my Packard Bell Legend
22CD, and back then every transaction had to be typed in by hand. That is where
my wish started. I didn't just want to know that I spent $84 at the grocery
store. I wanted to know what was in the bag.

Microsoft eventually discontinued Money. In the 2010s I bought Quicken: less
typing, but still no items. Then I tried Mint, until Intuit bought it and shut
it down. Then Rocket Money, Monarch and Copilot. They are good apps, and every
one of them tells me *how much* I spent and *where*. None of them tells me
*what I bought*.

Thirty years later, that question matters more than ever. Prices keep climbing,
and a bank line that says `WALMART $142.37` can't tell you that the eggs you buy
every two weeks went up again. The receipt can. So I built the app I have been
wishing for since the Packard Bell.

## What it does

1. **Snap or upload a receipt.** Use a phone camera, a photo, several photos of
   one long receipt, or a PDF.
2. **TalliUpper reads it on your PC.** It finds the store, date, every item,
   quantity, price, discount, tax and total.
3. **You check it and save it.** Fix anything it misread, pick categories, and
   save. Talli, the coffee-cup detective, lets you know when something looks off.
4. **See what you spend it on.** **Item insights** shows every time you bought
   an item and what you paid, so you can watch prices change over time.

It also catches duplicate receipts, exports CSV files (including a
Quicken Simplifi format), and can ask an optional local AI for a second opinion
on lines it wasn't sure about.

## Your receipts never leave your PC

Receipts say a lot about you: what you eat, what medicine you take, where you
shop. Many receipt apps upload them to a server you don't control. TalliUpper
doesn't.

- Receipts are read with OCR (text recognition) **on your computer**.
- Your records are saved in a database **on your computer**.
- No account and no sign-up. Usage stats are off unless you turn them on.
- The optional AI second opinion runs on your own machine, through
  [Ollama](https://ollama.com/). A cloud reading mode exists only if you turn it
  on and bring your own key.

Read the full [privacy policy](https://talliupper.com/privacy.html).

## How I learned to build it

I wrote my first programs in BASIC on an Apple II in 7th or 8th grade, and
more BASIC on a TRS-80 as a high school junior. In the 2000s I took a Visual
Basic class as an undergrad, which showed me that a window full of buttons could
actually do something useful. In the 2010s I learned C# for a certificate.
TalliUpper is written in Python, because that is where today's text-recognition
and AI tools live, so I learned that too.

Every step taught me the same thing: the best way to learn a language is to
build something you need.

## How AI helps me

I build TalliUpper on my own, and AI is a big part of how one person can ship
an app like this. I started with ChatGPT and moved to Claude, which now helps
me write code, write tests and track down bugs. I decide what gets built, I review every
change, and I test it on my own receipts before it goes out.

AI also helps inside the app. When the text recognition isn't sure about a line,
a small AI model running on your own PC can suggest a fix. You decide whether to
accept it, and nothing is sent anywhere.

## About me

I'm Vincent, and I make TalliUpper under 210 Imagination Works LLC in Texas.
I build software no matter what I'm doing, because I enjoy it. You can reach me at [talliupper.com](https://talliupper.com).

## Is it free?

Yes, during the beta, for personal and household use under the
[TalliUpper Personal Use License](LICENSE). A paid version, with extras for
small businesses and landlords, is planned for later. Business use needs
written permission for now.

I also enjoy coffee. As you may have guessed, Talli, the app's mascot, is a
coffee cup. If you'd like to help support TalliUpper, you can
[buy me a cup of coffee](https://buymeacoffee.com/talliupper) ☕, and telling a
friend about it helps just as much.

## Get started on Windows

Use the Windows setup file. You don't need Python, PowerShell or Git.

1. Download `TalliUpper-Setup-<version>.exe` (for Beta 0.2,
   `TalliUpper-Setup-0.2.0.exe`) from the
   [release page](https://github.com/vcampos2017/talliupper-beta/releases/latest) to your **Downloads**
   folder, not an iCloud Drive or OneDrive folder. If Edge says the file isn't
   commonly downloaded, click the arrow next to **Delete**, then **Keep anyway**.
2. Double-click it. When Windows shows **"Windows protected your PC"**, click
   **More info**, then **Run anyway**. The setup file isn't code signed yet;
   that is why the warnings appear.
3. Follow the steps. No administrator password is needed. Setup downloads the
   OCR engine (about 1 GB), which takes about 5 to 10 minutes the first time.
4. Open **TalliUpper** from the Start menu. It opens at
   http://localhost:8520. Choose **Try included sample**, then
   **Read receipt**.
5. To stop it, choose **Stop TalliUpper** in the Start menu. To update, run a
   newer setup file; your receipts are kept.

Receipts are saved in `%LOCALAPPDATA%\TalliUpper\data`. If you used a Git copy
before, its receipts don't move over by themselves; the
[Beta 0.2 release notes](docs/RELEASE_NOTES_0.2.md#moving-from-a-beta-01-git-copy)
explain how to copy them. More about the installer:
[docs/WINDOWS_INSTALLER.md](docs/WINDOWS_INSTALLER.md).

## Report a misread receipt

Receipts are messy, and every store prints them differently. If TalliUpper
misreads one, please tell me. The
[release notes](docs/RELEASE_NOTES_0.2.md#reporting-a-misread-receipt) explain
what to send. Real receipts that were once misread become tests, so the same
mistake doesn't come back.

---

# For developers

TalliUpper is a local-first Python and Streamlit app. A receipt reader is not
one step. It is a small document-processing pipeline:

```mermaid
flowchart TD
    A["Photo or upload"] --> B["Prepare image"]
    B --> C["Local PaddleOCR"]
    C --> D["Rule-based receipt parser"]
    D --> E["Review and correct"]
    E --> F["SQLite history and CSV"]
```

TalliUpper keeps those stages independent, so OCR mistakes and parsing
mistakes can be diagnosed separately. The app also explains each parser decision
in plain language.

Optional pilot: [Local AI second opinion setup and evaluation](docs/LOCAL_AI_EXPERIMENT.md).
Beta 0.1 notes are in [RELEASE_NOTES_0.1.md](docs/RELEASE_NOTES_0.1.md).

## Run from a Git copy (developers, Mac, Linux, phone)

A Git copy is for developers, Mac and Linux, and for opening TalliUpper from
a phone (the installed copy only answers on its own computer). It runs at
http://localhost:8501, so it can sit next to an installed copy.

1. Open PowerShell and install Python 3.12. It can remain installed alongside
   another Python version:

   ```powershell
   winget install --id Python.Python.3.12 --exact --source winget
   ```

2. Close and reopen PowerShell, then confirm the compatible version is available:

   ```powershell
   py -3.12 --version
   ```

3. Get the code. Either:
   - on the GitHub page, choose **Code → Download ZIP** and extract it (the
     folder will be named `talliupper-beta-main`), or
   - clone it with Git (this makes a folder named `talliupper-beta`):

     ```powershell
     git clone https://github.com/vcampos2017/talliupper-beta.git
     ```

   Either folder works. Keep it somewhere easy to find, such as your user folder.
4. Open that folder and double-click `start_receipt_lens.bat`. If Windows shows
   "Windows protected your PC", choose **More info → Run anyway**.
5. Wait while the private Python environment and OCR packages are installed.
   This takes about 5 to 10 minutes the first time and only happens once.
6. If Windows Defender Firewall asks whether Python may communicate on networks,
   allow **Private networks** only. That is needed only if you want to open
   TalliUpper from a phone; choosing Cancel still works on this computer.
7. When the browser opens (at http://localhost:8501), choose **Try included
   sample** and select **Read receipt**. The first read takes about 1 to 2
   minutes while the OCR model files download (see below); later reads take
   seconds.

### Stop, restart, and update a Git copy

- **Stop:** close the black launcher window, or click in it and press Ctrl+C.
  If it stays on "Stopping...", just close the window.
- **Start again:** double-click `start_receipt_lens.bat`. It reuses the
  environment it already built, so it starts in a few seconds.
- **Update:** if you cloned with Git, double-click `update_talliupper.bat`.
  It stops every running TalliUpper copy, pulls the latest code (only if that
  is safe: it refuses, and leaves everything as it was, if tracked files were
  edited), updates packages when needed, and starts TalliUpper again. It never
  stashes or deletes files. `update_talliupper.bat -RestartOnly` just restarts,
  and `update_talliupper.bat -CreateShortcut` adds an "Update TalliUpper"
  shortcut to the desktop. To update from inside TalliUpper instead (also
  from a phone), run `update_talliupper.bat -EnableUpdateTab` once: an
  **Update** tab then offers "Check for updates", "Update and restart" and
  "Restart TalliUpper". It is off by default, and
  `update_talliupper.bat -DisableUpdateTab` hides it again. With a ZIP copy, stop TalliUpper, download the ZIP
  again, then start it. Updating while it is running can show errors until you
  restart.
- **Only run one copy.** If TalliUpper is already running on port 8501, the
  launcher says so and does not start a second copy. Open
  http://localhost:8501 to use the running one, or close its window first to
  restart it.

### Open a Git copy from a phone

Your phone must be on the same Wi-Fi network as the computer. When TalliUpper
starts, the launcher window prints a **Network URL** such as
`http://192.168.1.25:8501`. Type that address into the phone's browser. If it
does not load, check that the firewall prompt in step 6 was allowed for private
networks.

The launcher explicitly selects Python 3.12, with Python 3.11 as a fallback. It
will not use an incompatible newer interpreter such as Python 3.14. If it detects
an incomplete or incompatible project environment, it asks before deleting and
rebuilding only the local `.venv` folder.

The first local scan also downloads PaddleOCR's model files (about 80 MB) and
therefore needs an internet connection. The app shows no download progress, so
wait 1 to 2 minutes rather than refreshing. The files are saved in
`C:\Users\<you>\.paddlex\official_models`. Once they are cached, later local
scans can run without uploading receipt images.

## Start from a terminal

Clone the project:

```bash
git clone https://github.com/vcampos2017/talliupper-beta.git
cd talliupper-beta
```

On Windows PowerShell, explicitly create the environment with Python 3.12 and
install everything, including local OCR and the optional cloud fallback:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
.\.venv\Scripts\python.exe -m streamlit run .\app.py
```

On macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

To run a second copy next to one that is already running (for example, a test
install), give it its own port:

```powershell
.\.venv\Scripts\python.exe -m streamlit run .\app.py --server.port 8599
```

For local-only use, install `requirements-local.txt`. For a smaller cloud-only
environment, install `requirements-cloud.txt`.

## Try the included sample

Choose **Try included sample** in the app, or upload
`sample_data/sample_receipt.png`. Its intended structured result is in
`sample_data/expected_receipt.json`. The image is generated entirely in code and
contains no real purchase data.

Recreate it at any time:

```bash
python scripts/generate_sample_receipt.py
```

## How the code is organized

| Path | Responsibility |
|---|---|
| `app.py` | Streamlit camera/upload, review, history, and learning UI |
| `receipt_reader/image_utils.py` | Image rotation, resizing, and JPEG conversion |
| `receipt_reader/local_ocr.py` | Lazy local PaddleOCR engine and result adapter |
| `receipt_reader/parser.py` | Readable rules that turn OCR lines into receipt fields |
| `receipt_reader/models.py` | Validated receipt and item models |
| `receipt_reader/database.py` | SQLite persistence, migration, and CSV export |
| `receipt_reader/extractor.py` | Optional cloud vision fallback |
| `tests/` | Parser, OCR-adapter, model, image, database, and app smoke tests |

See [the architecture guide](docs/ARCHITECTURE.md) for the stage boundaries and
[the learning guide](docs/LEARNING_GUIDE.md) for small hands-on exercises. When
you are ready to publish it, follow [the GitHub setup guide](docs/GITHUB_SETUP.md).

## Run the tests

The automated suite uses representative OCR payloads and receipt text; it does
not download Paddle models or call a paid API.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

### Score the receipt library

Real receipts that were once misread live in `tests/receipt_library/` with
their correct readings. To see how the parser does across all of them:

```bash
python scripts/score_receipts.py --details
```

To add a receipt, see [the receipt library guide](tests/receipt_library/README.md).
[How TalliUpper reads receipts](docs/RECEIPT_STANDARD.md) explains the standard
parser and merchant profiles; [the beta 0.1 plan](docs/BETA_0.1_PLAN.md) lists
the receipt-reading work before release.

### Run the Playwright browser test

The browser test starts TalliUpper against a separate `.playwright-data` database,
loads a synthetic receipt, deletes an unwanted zero-dollar row through the real
Streamlit interface, reloads the page to prove the deletion persisted, and checks
that the saved-receipt PDF can still be downloaded. It never opens or modifies the
normal `data/receipts.db` file.

Install Node.js 22 or newer, then run:

```bash
npm install
npx playwright install chromium
npm run test:e2e
```

To watch the browser while practicing locally:

```bash
npm run test:e2e:headed
```

GitHub Actions runs this focused Chromium test for pull requests and changes to
`main`. Failed runs retain the Playwright HTML report for troubleshooting.

## Privacy and data

| Mode | What leaves the computer? | API key required? |
|---|---|---|
| Local OCR | No receipt image is uploaded by TalliUpper | No |
| Manual entry | Nothing | No |
| OpenAI vision | The prepared receipt image is sent for extraction | Yes |

The beta personal-finance export follows Quicken Simplifi's published custom CSV
columns and creates one expense transaction per receipt. Single-category receipts
use that category; mixed receipts use **Mixed purchase** and include category totals
in Notes. This is automated schema compatibility, not certification from a live
paid Quicken import.

Corrected fields are stored in `data/receipts.db`. Receipt images and API keys are
not stored by the app. The `data/` directory, `.env`, and virtual environments are
excluded from Git. Avoid committing real receipts or personal purchase data.

## Current limitations

- Generic receipt rules cannot cover every retailer or layout.
- Currency currently defaults to USD in the local parser.
- Local date rules favor ISO and US-style dates.
- Faded thermal paper, glare, skew, and multi-column receipts can reduce accuracy.
- Discounts are currently associated with the preceding item.
- Every result should be reviewed before use for accounting, reimbursement, or tax
  records.

Saved item categories are remembered for future scans, including recovered OCR items.
Matching ignores capitalization and extra spaces while keeping product codes distinct.
You can change any suggested category before saving. **Pet food** is included in the
built-in categories, and existing saved category choices are picked up automatically.

## Roadmap ideas

Merchant names can be reused under **Store, date, and currency** while reviewing a
receipt. Use **Saved receipts → Edit merchant** to correct a saved merchant or add
a location/store number to its name. This changes only the selected receipt.

- add receipt-specific fixtures and accuracy metrics;
- support more currencies and locale-aware dates;
- extend OCR row reconstruction for multi-column layouts;
- add duplicate-receipt detection and category suggestions;
- package a desktop version with a local webview;
- learn store-specific aliases from human corrections.

## Technical references

- [PaddleOCR Python pipeline documentation](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/OCR.html)
- [PaddleOCR installation guide](https://www.paddleocr.ai/main/en/version3.x/installation.html)
- [Streamlit documentation](https://docs.streamlit.io/)

## License

Free for personal and household, noncommercial use under the
[TalliUpper Personal Use License](LICENSE). This is proprietary software,
not an open-source license. Business use, redistribution, resale, and hosted
services require written permission. Your financial data and exported reports
remain yours to use and share.

Versions through commit `064530d` were released under MIT; those permissions
remain in effect for that material. See [the preserved MIT license](LICENSE-MIT-LEGACY).
Third-party dependencies retain their own licenses.
