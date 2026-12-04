# Local AI second opinion — first experiment

This optional pilot asks a small local model to identify descriptions and printed
line amounts in existing OCR text. It does not alter the normal parser, save
suggestions, or call a cloud service. It runs only when you ask for it (or, if
you turn on the optional auto-run setting, when a receipt looks shaky), and it
changes the review table only when you select **Add to review table** on one of
its rows.

## Set it up (any tester, Windows)

Each model is a download of a few gigabytes. No Python package, API key or
account is needed.

1. Install Ollama for Windows from <https://ollama.com/download/windows> and
   start it. It runs in the background (look for the llama icon by the clock).
2. Open PowerShell and download the model:

   ```powershell
   ollama pull qwen3.5:4b
   ```

   On a computer with less memory, or if the 4b model is too slow, use the
   smaller one instead (or as well):

   ```powershell
   ollama pull qwen3.5:2b
   ```

3. Check that the model is installed. It should be listed:

   ```powershell
   ollama list
   ```

4. Optional, for a local-only installation: set `OLLAMA_NO_CLOUD=1` in your
   Windows user environment variables and quit/restart Ollama. Keep its server
   bound to localhost. Do not expose Ollama to the network; iPhone requests
   still go through TalliUpper on the Dell.
5. Start TalliUpper and read a receipt with **Local OCR**.

## Use it on a receipt

1. In step 1 of the review, open **Local AI second opinion (experimental)**.
2. Select the model you downloaded, then **Get local AI second opinion**. The
   first run loads the model and can take several minutes on a slower computer;
   the TalliUpper terminal window shows progress.
3. Compare each proposed row and its numbered OCR evidence with the photo.
4. For a row that is correct and missing from the review table, select
   **Add to review table: _name_ — _price_**. When there are several, **Add all
   suggested rows** adds them together. The row is added with quantity 1 where
   it was printed, and the comparison marks it as added. A UPC/SKU printed at
   the start or end of the name goes in the **UPC / SKU** column, not the name.
5. Check the new row in the review table, fill in the UPC/SKU (if it was not
   printed), tax marker and category if needed, then save as usual. Nothing is
   saved automatically.

Only rows that passed the OCR source checks get an Add button, and each one is
checked again against the current OCR text when you add it.

## When it is offered (low confidence, RL-80)

When a receipt looks shaky, the review step shows **Low confidence, get a
second opinion?** with the reasons, and a button **Get a second opinion on _N_
uncertain lines**. The prompt appears when any of these is true:

1. The reading confidence score is below **88%**. The score is the parser's
   own: 65% average OCR line confidence + 35% completeness (store, date, items,
   total found), minus 12 points when the numbers do not add up.
2. The item rows do not add up to the printed subtotal (more than 2 cents off;
   a charged tip outside the subtotal is allowed for).
3. A printed item count (for example `# ITEMS SOLD 11`) matches neither the
   number of item rows nor the number of units.

The button sends **only the uncertain lines** to the model, which is faster on a
slow computer: the lines in the item area (from two lines above the first item
row down to the subtotal or total) that the parser did not use, plus any line it
did use but OCR read with less than 80% confidence. If nothing there stands
out, or most of the item area is uncertain anyway, the whole item area is sent.
Lines keep their receipt numbers, and a suggestion may only cite lines that were
sent. Because the model did not see the rows that were already read, some of
its rows may repeat rows already in the review table: add only the ones that are
missing or wrong. **Get local AI second opinion** in the expander still sends the
whole receipt.

**Auto-run (optional, off by default).** In the sidebar, under Local OCR, turn on
**Auto-run local AI second opinion when confidence is low** to start the check by
itself once per receipt, without the click. It is off by default because the
model can take several minutes on a slower computer like the Dell. The setting
lasts until TalliUpper is restarted. If the run fails it is not retried; the
button stays available. Suggestions are still only added with **Add to review
table**.

### How the 88% cutoff was chosen

The maintainer's "60%" was only an example. The cutoff was picked by running the
regression library (`tests/receipt_library`, November 5, 2026) and the three
live-rerun OCR Diagnostic JSON files from the Dell:

| Receipt | Score | Prompt | Why |
| --- | --- | --- | --- |
| Camera Exchange, H-E-B, Petco, Rockler, Sherwin-Williams, UPS Store (library) | 95–98% | No | Clean item reading |
| Lucky Noodle House (library, date not read) | 90% | No | Items are right; the model cannot help with a date |
| H-E-B live JSON (date digits masked in the export) | 89% | No | Same: only the date is missing |
| Walmart faded rows (library) | 85% | Yes | 7 of 11 items read; items add to $64.34 of $78.50 |
| Petco live JSON, before the RL-81 fix | 67% | Yes | Extra row; items add to $86.94 of $43.47 |

Clean receipts score 95–98%. Missing one header field (store or date) with good
OCR scores about 88–90%, which is deliberately just above the cutoff, since the
model only proposes item rows. Any math mismatch costs 12 points and puts even a
clear photo near 85%, so a broken item reading is flagged by the score and by
the subtotal check. The cutoff is `LOW_CONFIDENCE_CUTOFF` in
`receipt_reader/second_opinion.py`; `tests/test_second_opinion.py` checks that
only Walmart is flagged in the library. Re-run that test, and revisit the
cutoff, when receipts are added to the library.

### Dell check (November 15, 2026)

On the Dell, the library gives the same scores as above. Only Walmart is
flagged, and 8 of its 19 OCR lines are sent.

The Dell's 72 saved receipts, using the confidence stored when each was first
read, would get the prompt from the score alone at these cutoffs:

| Cutoff | Receipts flagged (of 72) |
| --- | --- |
| 85% | 11 |
| **88% (chosen)** | **16** |
| 90% | 20 |
| 92% | 29 |

At 88%, multi-item Walmart, H-E-B, DAISO and PetSmart readings at 85–87% get
the prompt; 85% would miss them. Raising the cutoff to 90% mostly adds receipts
whose items were fine but whose date or store was missing, such as the 90%
Lucky Noodle House receipt. A receipt above the cutoff whose items don't add up
to the subtotal (one at 89%, one at 99%) still gets the prompt from the subtotal
check.

Timing with `qwen3.5:4b` (Ollama 0.40.16) on the Walmart faded-rows receipt:

| Request | Time | Result |
| --- | --- | --- |
| 8 uncertain lines, model not loaded yet | 116 s | 1 row accepted (CHEESECAKE 1.68), 2 rejected |
| 8 uncertain lines, model already loaded | 25 s | Same |
| Whole receipt (19 lines), model already loaded | 128 s | Failed: invalid item list |

Sending only the uncertain lines was about 5 times faster than the whole
receipt, and it was the only request that returned a usable answer.

## If it does not work

| Message in TalliUpper | What to do |
| --- | --- |
| Local AI is not running on this computer | Install or start Ollama (step 1 above), then try again. |
| Ollama is running, but the model … is not downloaded | Run the `ollama pull` command shown, or select the other model if the message says it is installed. |
| Local AI had not started answering after 10 minutes | The computer is slow to load this model. Try `qwen3.5:2b`. |
| Local AI stopped responding / took longer than 20 minutes | Try again, or try `qwen3.5:2b`. |

In every case the receipt review is unchanged and you can continue normally.

No extra Python model library, API key, or per-receipt API charge is required.
Ollama and weights are separate installations. TalliUpper never downloads models
automatically. Download size is not the RAM requirement; measure memory and speed
on the Dell before deciding whether either candidate is suitable. The model is
not installed or benchmarked by automated tests.

## Boundaries and checks

- Only `qwen3.5:4b` and `qwen3.5:2b` are selectable. The adapter checks installed
  models and records the selected model's digest for comparing runs.
- Requests go directly to `127.0.0.1:11434` using the standard library, without
  environment proxies, redirect following, or configurable remote URLs.
- The prompt contains OCR text and a fixed schema, not images, credentials,
  saved receipt history, parser answers, or expected answers from tests.
- Pydantic validates structured JSON. Descriptions must quote cited OCR lines;
  prices must exist at specified source occurrences. Descriptions must match whole
  words and contain at least two letters. Reusing a price occurrence or a
  description occurrence for multiple rows is rejected. A trailing minus
  (`2.00-`) is read as a negative amount. Genuine repeated purchases remain separate.
- Sums use `Decimal`. No amount is invented to balance a subtotal.
- Source checks and arithmetic do **not** establish semantic correctness: a model
  can still select a summary or associate the wrong name and price.
- This pilot evaluates descriptions and printed line totals only. Quantities,
  unit prices, discounts, tax and merchant metadata remain outside its scope.
- Missing models, service errors, timeouts and invalid/truncated output leave
  normal review available. There are no automatic retries. Inputs over 12,000
  characters or 160 OCR lines are rejected before network access, never silently
  truncated. Response size and generated output are bounded. Chat replies are
  streamed and tolerate slow, CPU-only computers: Ollama gets up to 10 minutes
  to load the model and read the receipt before its first piece of reply, then
  fails only if silent for 90 seconds, with a 20-minute cap on the whole reply.
  The model stays loaded for 30 minutes so a second try skips loading. The
  terminal shows when the model starts answering. Model-list lookup has a
  separate 3-second timeout.
- Suggestions stay in transient session state and are cleared when changing or
  clearing receipts. A suggestion enters the review table only when the user
  selects its Add button, as an ordinary editable row (name, line price, qty 1);
  it is saved only when the user saves the receipt. Terminal output reports only timing and counts. Suggestions
  do not enter SQLite, OCR diagnostics, CSVs or PDFs. Ollama's own configuration
  and logging remain managed by its installation.

## Evaluate before automatic filling

Keep existing regressions. Reserve receipt images not used to tune the parser or
prompt. Do not commit real receipts or purchase data. Record a manual evaluation
outside the repository:

| Case | Parser correct rows | AI correct rows | Missing / invented rows | Manual corrections | Time | Model digest |
| --- | --- | --- | --- | --- | --- | --- |
| Unfamiliar store / products | | | | | | |
| Split description and price | | | | | | |
| Repeated identical purchases | | | | | | |
| Faint / incomplete OCR | | | | | | |
| Weighted / multi-buy items | | | | | | |
| Discount / zero-price rows | | | | | | |

Ground truth comes from the photo, not the model or a matching total. Count extra
rows and incorrect name/amount pairings as errors even when sums match. Compare
both models on the same held-out images. Keep the feature optional unless it
reduces manual corrections at acceptable latency. Unit tests simulate model
responses; they are not accuracy benchmarks. Real-model acceptance and the
difficult Walmart receipt remain separate manual tasks.

## Existing Walmart change audit

At implementation time, PR #67 remained open. Its new `FRENCH BREAD` strings
were in regression fixtures, not new production matching rules. Production
changes concern OCR region segmentation and printed-count spacing. An older
H-E-B parser repair explicitly matches `AVOCADOS|ONIONS`; that is a separate,
existing product-specific heuristic. This experiment leaves that rule and the
pending Walmart fix unchanged. Evaluate generic replacements before removing
existing behavior.

## Primary references

- Models: <https://ollama.com/library/qwen3.5:4b>
- Structured output: <https://docs.ollama.com/capabilities/structured-outputs>
- Chat API: <https://docs.ollama.com/api/chat>
- Installed models: <https://docs.ollama.com/api/tags>
- Local-only configuration: <https://docs.ollama.com/faq>
