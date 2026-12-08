"""The five required assignment scenarios, with explicit expected results.

Run with: uv run pytest tests/test_assignment.py -v
"""

from datetime import date
from decimal import Decimal

import pytest

from budget_manager.cli import main
from budget_manager.storage import load_transactions

HEADER = "id,date,kind,category,amount,currency\n"


@pytest.fixture
def assignment_csv(tmp_path):
    """Two months, both kinds, and three categories with hand-calculated totals."""
    path = tmp_path / "transactions.csv"
    path.write_text(
        HEADER
        + "T001,2026-09-01,income,salary,2000.00,EUR\n"
        + "T002,2026-09-30,expense,food,100.25,EUR\n"
        + "T003,2026-10-01,income,salary,500.00,EUR\n"
        + "T004,2026-10-02,expense,transport,40.00,EUR\n"
        + "T005,2026-10-31,expense,food,59.75,EUR\n",
        encoding="utf-8",
    )
    return path


def test_normal_summary(assignment_csv, capsys):
    """Income = 2000 + 500; expenses = 100.25 + 40 + 59.75."""
    main(["summary", "--file", str(assignment_csv)])

    output = capsys.readouterr()
    assert output.out == (
        "Income: 2500.00 EUR\nExpenses: 200.00 EUR\nBalance: 2300.00 EUR\n"
    )
    assert output.err == ""


def test_filter_by_category_and_kind(assignment_csv, capsys):
    """Only the two food expenses should be listed, in their original order."""
    main(
        [
            "list",
            "--file",
            str(assignment_csv),
            "--category",
            "food",
            "--kind",
            "expense",
        ]
    )

    output = capsys.readouterr()
    assert output.out == (
        HEADER
        + "T002,2026-09-30,expense,food,100.25,EUR\n"
        + "T005,2026-10-31,expense,food,59.75,EUR\n"
    )
    assert output.err == ""


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        (
            "income",
            "Income: 0.01 EUR\nExpenses: 0.00 EUR\nBalance: 0.01 EUR\n",
        ),
        (
            "expense",
            "Income: 0.00 EUR\nExpenses: 0.01 EUR\nBalance: -0.01 EUR\n",
        ),
    ],
)
def test_boundary_smallest_valid_amount(tmp_path, capsys, kind, expected):
    """One cent is the smallest valid amount; an absent kind totals zero."""
    path = tmp_path / "one_cent.csv"
    path.write_text(
        HEADER + f"T001,2026-09-01,{kind},other,0.01,EUR\n",
        encoding="utf-8",
    )

    main(["summary", "--file", str(path)])

    output = capsys.readouterr()
    assert output.out == expected
    assert output.err == ""


@pytest.mark.parametrize(
    ("invalid_row", "expected_error"),
    [
        (
            "T001,2026-09-02,expense,food,10.00,EUR\n",
            "row 3: duplicate id found; every id must be unique.",
        ),
        (
            "T002,2026-02-30,expense,food,10.00,EUR\n",
            (
                "row 3: transaction T002: date '2026-02-30' must be a valid date "
                "in YYYY-MM-DD format."
            ),
        ),
        (
            "T002,2026-09-02,expense,food,-10.00,EUR\n",
            "row 3: transaction T002: amount must be finite and greater than 0.",
        ),
        (
            "T002,2026-09-02,expense,food,0.00,EUR\n",
            "row 3: transaction T002: amount must be finite and greater than 0.",
        ),
        (
            "T002,2026-09-02,expense,food,0.001,EUR\n",
            (
                "row 3: transaction T002: amount '0.001' must have no more than "
                "2 decimal places."
            ),
        ),
    ],
    ids=["duplicate-id", "invalid-date", "negative-amount", "zero", "sub-cent"],
)
def test_invalid_data_is_rejected(tmp_path, capsys, invalid_row, expected_error):
    """Each invalid case must fail independently without changing the CSV."""
    path = tmp_path / "invalid.csv"
    path.write_text(
        HEADER + "T001,2026-09-01,income,salary,2000.00,EUR\n" + invalid_row,
        encoding="utf-8",
    )
    original = path.read_bytes()

    with pytest.raises(SystemExit) as error:
        main(["validate", str(path)])

    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.endswith(f"error: {expected_error}\n")
    assert path.read_bytes() == original


def test_export_and_read_back(assignment_csv, tmp_path, capsys):
    """The list command's CSV output must load back with all six fields intact."""
    main(["list", "--file", str(assignment_csv)])
    output = capsys.readouterr()
    assert output.err == ""
    exported = tmp_path / "exported.csv"
    exported.write_text(output.out, encoding="utf-8")

    transactions = load_transactions(exported)
    assert [
        (t.id, t.date, t.kind, t.category, t.amount, t.currency) for t in transactions
    ] == [
        ("T001", date(2026, 9, 1), "income", "salary", Decimal("2000.00"), "EUR"),
        ("T002", date(2026, 9, 30), "expense", "food", Decimal("100.25"), "EUR"),
        ("T003", date(2026, 10, 1), "income", "salary", Decimal("500.00"), "EUR"),
        ("T004", date(2026, 10, 2), "expense", "transport", Decimal("40.00"), "EUR"),
        ("T005", date(2026, 10, 31), "expense", "food", Decimal("59.75"), "EUR"),
    ]

    main(["summary", "--file", str(exported)])
    output = capsys.readouterr()
    assert output.out == (
        "Income: 2500.00 EUR\nExpenses: 200.00 EUR\nBalance: 2300.00 EUR\n"
    )
    assert output.err == ""
