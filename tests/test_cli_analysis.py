"""Tests for the analysis commands: overview, monthly, ranking, percentages, filter."""

import csv

import pytest

from budget_manager.cli import main

HEADER = "id,date,kind,category,amount,currency\n"
ROWS = (
    "T001,2026-09-04,expense,food,20.00,EUR\n"
    "T002,2026-09-10,income,salary,1000.00,EUR\n"
    "T003,2026-10-02,expense,rent,500.00,EUR\n"
    "T004,2026-10-15,expense,food,30.00,EUR\n"
)


@pytest.fixture
def transactions_file(tmp_path):
    path = tmp_path / "transactions.csv"
    path.write_text(HEADER + ROWS, encoding="utf-8")
    return path


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def run(args, capsys):
    main(args)
    output = capsys.readouterr()
    assert output.err == ""
    return output.out


# --- Printed output --------------------------------------------------------


def test_overview_prints_totals(transactions_file, capsys):
    out = run(["overview", "--file", str(transactions_file)], capsys)
    lines = out.splitlines()
    assert lines[0].split() == [
        "currency",
        "total_transactions",
        "total_income",
        "total_expenses",
        "balance",
    ]
    assert lines[1].split() == ["EUR", "4", "1000.00", "550.00", "450.00"]


def test_monthly_prints_one_row_per_month(transactions_file, capsys):
    out = run(["monthly", "--file", str(transactions_file)], capsys)
    rows = [line.split() for line in out.splitlines()[1:]]
    assert rows == [
        ["2026-09", "EUR", "2", "1000.00", "20.00", "980.00"],
        ["2026-10", "EUR", "2", "0.00", "530.00", "-530.00"],
    ]


def test_ranking_prints_highest_expense_first(transactions_file, capsys):
    out = run(["ranking", "--file", str(transactions_file)], capsys)
    rows = [line.split() for line in out.splitlines()[1:]]
    assert rows == [["EUR", "rent", "500.00"], ["EUR", "food", "50.00"]]


def test_percentages_prints_category_shares(transactions_file, capsys):
    out = run(["percentages", "--file", str(transactions_file)], capsys)
    rows = [line.split() for line in out.splitlines()[1:]]
    assert rows == [
        ["EUR", "rent", "500.00", "550.00", "90.91"],
        ["EUR", "food", "50.00", "550.00", "9.09"],
    ]


@pytest.mark.parametrize(
    ("options", "expected_ids"),
    [
        ([], ["T001", "T002", "T003", "T004"]),
        (["--month", "2026-10"], ["T003", "T004"]),
        (["--category", "food"], ["T001", "T004"]),
        (["--month", "2026-10", "--category", "food"], ["T004"]),
    ],
)
def test_filter_selects_matching_rows(transactions_file, capsys, options, expected_ids):
    out = run(["filter", "--file", str(transactions_file), *options], capsys)
    lines = out.splitlines()
    assert lines[0].split() == ["id", "date", "kind", "category", "amount", "currency"]
    assert [line.split()[0] for line in lines[1:]] == expected_ids


def test_filter_shows_dates_without_time(transactions_file, capsys):
    out = run(
        ["filter", "--file", str(transactions_file), "--month", "2026-09"], capsys
    )
    assert "2026-09-04" in out
    assert "00:00:00" not in out


def test_filter_with_no_matches_says_so(transactions_file, capsys):
    out = run(
        ["filter", "--file", str(transactions_file), "--month", "2025-01"], capsys
    )
    assert out == "No matching transactions.\n"


# --- CSV export ------------------------------------------------------------


def test_monthly_export_has_named_columns(transactions_file, tmp_path, capsys):
    output = tmp_path / "monthly_summary.csv"
    out = run(
        ["monthly", "--file", str(transactions_file), "--output", str(output)], capsys
    )
    assert out.endswith(f"Exported 2 rows to {output}\n")
    assert read_csv(output) == [
        {
            "month": "2026-09",
            "currency": "EUR",
            "total_transactions": "2",
            "total_income": "1000.00",
            "total_expenses": "20.00",
            "balance": "980.00",
        },
        {
            "month": "2026-10",
            "currency": "EUR",
            "total_transactions": "2",
            "total_income": "0.00",
            "total_expenses": "530.00",
            "balance": "-530.00",
        },
    ]


def test_ranking_export_has_named_columns(transactions_file, tmp_path, capsys):
    output = tmp_path / "category_ranking.csv"
    run(["ranking", "--file", str(transactions_file), "--output", str(output)], capsys)
    assert read_csv(output) == [
        {"currency": "EUR", "category": "rent", "total_expenses": "500.00"},
        {"currency": "EUR", "category": "food", "total_expenses": "50.00"},
    ]


def test_overview_export(transactions_file, tmp_path, capsys):
    output = tmp_path / "overview.csv"
    run(["overview", "--file", str(transactions_file), "--output", str(output)], capsys)
    assert read_csv(output) == [
        {
            "currency": "EUR",
            "total_transactions": "4",
            "total_income": "1000.00",
            "total_expenses": "550.00",
            "balance": "450.00",
        }
    ]


def test_percentages_export(transactions_file, tmp_path, capsys):
    output = tmp_path / "percentages.csv"
    run(
        ["percentages", "--file", str(transactions_file), "--output", str(output)],
        capsys,
    )
    rows = read_csv(output)
    assert list(rows[0]) == [
        "currency",
        "category",
        "total_expenses",
        "currency_total_expenses",
        "percentage",
    ]
    assert [(row["category"], row["percentage"]) for row in rows] == [
        ("rent", "90.91"),
        ("food", "9.09"),
    ]


def test_filter_export_keeps_transaction_format(transactions_file, tmp_path, capsys):
    output = tmp_path / "food.csv"
    run(
        [
            "filter",
            "--file",
            str(transactions_file),
            "--category",
            "food",
            "--output",
            str(output),
        ],
        capsys,
    )
    assert output.read_text(encoding="utf-8") == (
        HEADER
        + "T001,2026-09-04,expense,food,20.00,EUR\n"
        + "T004,2026-10-15,expense,food,30.00,EUR\n"
    )


def test_empty_filter_export_writes_header_only(transactions_file, tmp_path, capsys):
    output = tmp_path / "empty.csv"
    run(
        [
            "filter",
            "--file",
            str(transactions_file),
            "--month",
            "2025-01",
            "--output",
            str(output),
        ],
        capsys,
    )
    assert output.read_text(encoding="utf-8") == HEADER


def test_export_creates_missing_folders(transactions_file, tmp_path, capsys):
    output = tmp_path / "exports" / "reports" / "ranking.csv"
    run(["ranking", "--file", str(transactions_file), "--output", str(output)], capsys)
    assert output.is_file()


def test_export_does_not_change_transaction_file(transactions_file, tmp_path, capsys):
    before = transactions_file.read_bytes()
    run(
        [
            "monthly",
            "--file",
            str(transactions_file),
            "--output",
            str(tmp_path / "monthly.csv"),
        ],
        capsys,
    )
    assert transactions_file.read_bytes() == before


# --- Overwrite protection --------------------------------------------------


@pytest.mark.parametrize(
    "command", ["overview", "monthly", "ranking", "percentages", "filter"]
)
def test_output_cannot_overwrite_transaction_file(transactions_file, capsys, command):
    before = transactions_file.read_bytes()
    with pytest.raises(SystemExit) as error:
        main(
            [
                command,
                "--file",
                str(transactions_file),
                "--output",
                str(transactions_file),
            ]
        )
    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "refusing to overwrite the transaction file" in output.err
    assert transactions_file.read_bytes() == before


def test_overwrite_check_resolves_relative_paths(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    data.mkdir()
    path = data / "transactions.csv"
    path.write_text(HEADER + ROWS, encoding="utf-8")
    before = path.read_bytes()
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as error:
        main(["ranking", "--output", "./data/../data/transactions.csv"])
    assert error.value.code == 2
    assert "refusing to overwrite the transaction file" in capsys.readouterr().err
    assert path.read_bytes() == before


# --- Invalid input ---------------------------------------------------------


@pytest.mark.parametrize("month", ["2026-13", "2026-00", "2026-9", "09-2026", "abc"])
def test_filter_rejects_bad_month(transactions_file, capsys, month):
    with pytest.raises(SystemExit) as error:
        main(["filter", "--file", str(transactions_file), "--month", month])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "YYYY-MM" in output.err


def test_filter_rejects_unknown_category(transactions_file, capsys):
    with pytest.raises(SystemExit) as error:
        main(["filter", "--file", str(transactions_file), "--category", "pizza"])
    assert error.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize(
    "command", ["overview", "monthly", "ranking", "percentages", "filter"]
)
def test_missing_file_exits_with_io_error(tmp_path, capsys, command):
    missing = tmp_path / "missing.csv"
    with pytest.raises(SystemExit) as error:
        main([command, "--file", str(missing)])
    assert error.value.code == 1
    assert "Error:" in capsys.readouterr().err
    assert not missing.exists()


@pytest.mark.parametrize(
    "command", ["overview", "monthly", "ranking", "percentages", "filter"]
)
def test_header_only_file_is_rejected(tmp_path, capsys, command):
    path = tmp_path / "transactions.csv"
    path.write_text(HEADER, encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        main([command, "--file", str(path)])
    assert error.value.code == 2
    assert "no transactions" in capsys.readouterr().err


def test_invalid_row_is_rejected(tmp_path, capsys):
    path = tmp_path / "transactions.csv"
    path.write_text(
        HEADER + "T001,2026-02-30,expense,food,18.50,EUR\n", encoding="utf-8"
    )
    with pytest.raises(SystemExit) as error:
        main(["monthly", "--file", str(path)])
    assert error.value.code == 2
    assert "row 2" in capsys.readouterr().err


def test_help_lists_analysis_commands(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    for command in [
        "overview",
        "monthly",
        "ranking",
        "percentages",
        "filter",
        "export",
    ]:
        assert command in out


# --- export command --------------------------------------------------------

REPORT_FILES = [
    "category_percentages.csv",
    "category_ranking.csv",
    "monthly_summary.csv",
    "overview.csv",
]


def test_export_writes_every_report(transactions_file, tmp_path, capsys):
    output_dir = tmp_path / "reports"
    out = run(
        ["export", "--file", str(transactions_file), "--output-dir", str(output_dir)],
        capsys,
    )
    assert sorted(path.name for path in output_dir.iterdir()) == REPORT_FILES
    assert out.count("Exported") == 4
    assert read_csv(output_dir / "monthly_summary.csv")[0] == {
        "month": "2026-09",
        "currency": "EUR",
        "total_transactions": "2",
        "total_income": "1000.00",
        "total_expenses": "20.00",
        "balance": "980.00",
    }
    assert read_csv(output_dir / "category_ranking.csv") == [
        {"currency": "EUR", "category": "rent", "total_expenses": "500.00"},
        {"currency": "EUR", "category": "food", "total_expenses": "50.00"},
    ]
    assert read_csv(output_dir / "overview.csv")[0]["balance"] == "450.00"
    assert [
        row["percentage"] for row in read_csv(output_dir / "category_percentages.csv")
    ] == ["90.91", "9.09"]


def test_export_defaults_to_exports_folder(tmp_path, monkeypatch, capsys):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "transactions.csv").write_text(HEADER + ROWS, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    run(["export"], capsys)
    assert sorted(path.name for path in (tmp_path / "exports").iterdir()) == (
        REPORT_FILES
    )


def test_export_with_filter_adds_filtered_transactions(
    transactions_file, tmp_path, capsys
):
    output_dir = tmp_path / "reports"
    run(
        [
            "export",
            "--file",
            str(transactions_file),
            "--output-dir",
            str(output_dir),
            "--month",
            "2026-10",
            "--category",
            "food",
        ],
        capsys,
    )
    assert (output_dir / "filtered_transactions.csv").read_text(
        encoding="utf-8"
    ) == HEADER + "T004,2026-10-15,expense,food,30.00,EUR\n"
    # The summary reports still cover the whole file.
    assert read_csv(output_dir / "overview.csv")[0]["total_transactions"] == "4"


def test_export_command_does_not_change_transaction_file(
    transactions_file, tmp_path, capsys
):
    before = transactions_file.read_bytes()
    run(
        [
            "export",
            "--file",
            str(transactions_file),
            "--output-dir",
            str(tmp_path / "reports"),
        ],
        capsys,
    )
    assert transactions_file.read_bytes() == before


def test_export_refuses_when_a_report_would_replace_transaction_file(tmp_path, capsys):
    # The transaction file has the same name as one of the reports, and the
    # export folder is the folder it lives in.
    path = tmp_path / "overview.csv"
    path.write_text(HEADER + ROWS, encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(SystemExit) as error:
        main(["export", "--file", str(path), "--output-dir", str(tmp_path)])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "refusing to overwrite the transaction file" in output.err
    assert path.read_bytes() == before
    # Nothing else was written either.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["overview.csv"]


def test_export_rejects_bad_month(transactions_file, tmp_path, capsys):
    output_dir = tmp_path / "reports"
    with pytest.raises(SystemExit) as error:
        main(
            [
                "export",
                "--file",
                str(transactions_file),
                "--output-dir",
                str(output_dir),
                "--month",
                "2026-13",
            ]
        )
    assert error.value.code == 2
    assert "YYYY-MM" in capsys.readouterr().err
    assert not output_dir.exists()


def test_export_missing_file_writes_nothing(tmp_path, capsys):
    output_dir = tmp_path / "reports"
    with pytest.raises(SystemExit) as error:
        main(
            [
                "export",
                "--file",
                str(tmp_path / "missing.csv"),
                "--output-dir",
                str(output_dir),
            ]
        )
    assert error.value.code == 1
    assert "Error:" in capsys.readouterr().err
    assert not output_dir.exists()
