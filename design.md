# Design

The application separates the command line, domain operations, and CSV storage.

- `validation.py` defines the accepted dates, amounts, kinds, categories, currencies,
  and IDs. `models.py` applies these checks at construction and creates immutable
  transactions with `date` and `Decimal` values.
- `services.py` adds transactions, checks collection-level ID uniqueness, generates
  IDs, filters records, and calculates totals and balances. These functions have no
  terminal or filesystem access and do not mutate the caller's collection.
- `storage.py` validates CSV imports and reports row numbers. Saves validate the
  complete collection before writing to a temporary file in the destination
  directory. The temporary file is flushed, synchronized, and closed before
  `os.replace` commits the new contents. Failed saves clean up temporary files.
- `analysis.py` turns the validated CSV into a pandas DataFrame and builds the
  reports: `overview`, `monthly_summary`, `expense_ranking`,
  `category_percentages`, and `filter_transactions`. Each function takes a
  DataFrame and returns a new one; none of them print, read, or write files.
- `cli.py` uses `argparse` for `add`, `list`, `summary`, `validate`, the analysis
  commands, and `export`. Inputs are validated before writes; results use stdout,
  errors and diagnostics use stderr. Exit codes are 0 for success, 1 for file
  errors, and 2 for invalid input.

## Analysis and export

The analysis layer reuses the existing validation instead of reading the CSV
itself. `load_transactions_frame` calls `storage.load_dataset`, so the reports see
exactly the rows `list` and `summary` accept, and invalid, missing, or empty files
fail with the usual exit codes. `Decimal` amounts become floats only inside the
DataFrame, and money results are rounded to two decimals. Totals are grouped by
currency so a later non-EUR currency would not be added to EUR amounts.

`cli.py` maps one command to each analysis function:

| Command | Function | Default export file |
|---|---|---|
| `overview` | `overview` | `overview.csv` |
| `monthly` | `monthly_summary` | `monthly_summary.csv` |
| `ranking` | `expense_ranking` | `category_ranking.csv` |
| `percentages` | `category_percentages` | `category_percentages.csv` |
| `filter` | `filter_transactions` | `filtered_transactions.csv` |

The names are kept in two dictionaries, `ANALYSIS_COMMANDS` (subcommands and help
text) and `EXPORT_FILES` (file names), and one helper, `_build_report`, calls the
matching function. The single-report commands and `export` both go through
`_build_report`, so a printed report and its exported file cannot differ.

- **Single reports.** `_run_analysis` prints the result as a table. With
  `--output PATH` it also writes that table to a CSV.
- **All reports.** `export` writes the overview, monthly summary, category ranking,
  and category percentages to `--output-dir` (default `exports/`). With `--month`
  and/or `--category` it also writes `filtered_transactions.csv`. The filter applies
  only to that file; the summaries always cover the whole transaction file.
- **Filters.** `--month` is checked as `YYYY-MM` by an argparse type, and
  `--category` is limited to the allowed categories, so bad values are rejected
  before any file is read.

Exports use the DataFrame column names as the CSV header (for example `month`,
`total_income`, `balance`), write amounts with two decimals, and create missing
folders. Dates in the filtered export use `YYYY-MM-DD`, the same as the transaction
file.

**Protecting the original file.** Every output path is resolved to an absolute
path and compared with the resolved `--file` path before anything is loaded or
written. `export` checks all of its targets first, so a clash stops the command
with exit code 2 and leaves no partial export behind. Reports are only ever
written to their own paths; the analysis commands never call `save_transactions`.

The default store is `data/transactions.csv` relative to the current working
directory. `--file` provides an explicit override; absolute paths are required in
the documented scheduler examples so execution does not depend on its directory.
Commands never request interactive input. No scheduler is configured automatically.

Atomic replacement protects a previous file from incomplete writes but does not
coordinate simultaneous writers. The first version expects sequential writes and
supports EUR only. Tests cover validation, calculations, persistence, failed saves,
and CLI execution across separate processes and working directories.
`tests/test_cli_analysis.py` checks each analysis command's printed output and
exported CSV against a small hand-calculated dataset, the overwrite protection,
and invalid filters. `test_validation.py` also checks that every row of
`data/transactions.csv` is valid.
