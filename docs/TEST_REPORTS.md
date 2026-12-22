# Test reports (RL-130)

One button saves a standard record of what a TalliUpper page showed and the
settings that produced it. Use it instead of naming screenshots by hand.

## Saving a report

1. Open the tab you want to record (Scan or enter, Saved receipts, Expense
   totals, Item insights, and so on).
2. Optional: in the sidebar, open **Ticket, result and note** and fill in the
   Jira ticket (for example `RL-128`), the result (Pass, Fail or Note) and a
   short note.
3. Select **Save test report** at the top of the sidebar.

Two files with the same name are saved on the computer running TalliUpper,
even when the button is tapped on a phone:

- `.html`: the report to read, share or print.
- `.json`: the same facts for comparing runs.

Then use **Share report** (the device's share sheet), **Print report** (the
browser's print dialog; choose Save as PDF), or the **⬇ HTML** / **⬇ JSON**
downloads.

On an iPhone, sharing needs the padlock (https) address from
[PHONE_ACCESS](PHONE_ACCESS.md). If sharing isn't offered, use **⬇ HTML** and
share the file from the Files app.

## Name and folder

```
TR-<date>-<time>-<Tab>-<Store>-<ReceiptDate>-<RL number or job>-<Ticket>
TR-2026-12-16-1011-Scan-Walmart-2026-12-15-RL-000120-RL-128.html
```

Parts that don't apply are left out. A second report in the same minute gets
`-2`. Files go to `Documents\TalliUpper Test Reports\<YYYY-MM>\`; change the
folder in the sidebar under **Saving > Folder for test reports**.

## What a report holds

- The page's results: for a receipt review, the check result, printed vs
  calculated amounts, item rows and counts, and reader notes; for a saved
  receipt, its amounts, items and saved file names; for Expense totals and
  Item insights, the filters and tables shown.
- The parameters used: git commit and branch, package versions, Windows and
  device, receipt language, extraction method, parser confidence and the 88%
  second-opinion cutoff, Local AI model and whether it ran, source file names,
  photo fingerprint, job id, and remembered settings.

Card brands, banks, card numbers, approval codes and phone numbers are masked.
Receipt photos are not included, and the home folder shows as `~`.
