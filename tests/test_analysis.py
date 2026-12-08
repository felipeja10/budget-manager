import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from budget_manager.analysis import load_transactions_frame, monthly_summary, overview
from budget_manager.storage import EmptyDatasetError


def test_frame_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="transaction file not found"):
        load_transactions_frame(tmp_path / "missing.csv")


def test_frame_empty_dataset_raises(tmp_path):
    path = tmp_path / "transactions.csv"
    path.write_text("id,date,kind,category,amount,currency\n", encoding="utf-8")
    with pytest.raises(EmptyDatasetError, match="no transactions found"):
        load_transactions_frame(path)


def test_frame_loads_rows(tmp_path):
    path = tmp_path / "transactions.csv"
    path.write_text(
        "id,date,kind,category,amount,currency\n"
        "T001,2026-09-04,expense,food,18.50,EUR\n",
        encoding="utf-8",
    )
    frame = load_transactions_frame(path)
    assert list(frame["id"]) == ["T001"]
    assert frame["amount"].iloc[0] == 18.50


def test_overview_counts_ids_and_totals_by_kind(tmp_path):
    path = tmp_path / "transactions.csv"
    path.write_text(
        "id,date,kind,category,amount,currency\n"
        "T001,2026-09-01,income,salary,2000.00,EUR\n"
        "T002,2026-09-02,expense,food,150.00,EUR\n"
        "T003,2026-10-01,income,freelance,500.00,EUR\n"
        "T004,2026-10-02,expense,transport,50.00,EUR\n",
        encoding="utf-8",
    )

    assert overview(load_transactions_frame(path)).to_dict("records") == [
        {
            "currency": "EUR",
            "total_transactions": 4,
            "total_income": 2500.00,
            "total_expenses": 200.00,
            "balance": 2300.00,
        },
    ]


@pytest.mark.parametrize(
    ("rows", "count", "income", "expenses", "balance"),
    [
        ([("T001", "income", 0.01)], 1, 0.01, 0.00, 0.01),
        ([("T001", "expense", 0.01)], 1, 0.00, 0.01, -0.01),
        (
            [("T001", "expense", 0.10), ("T002", "expense", 0.20)],
            2,
            0.00,
            0.30,
            -0.30,
        ),
    ],
    ids=["income-only", "expense-only", "decimal-amounts"],
)
def test_overview_boundary_cases(rows, count, income, expenses, balance):
    frame = pd.DataFrame(rows, columns=["id", "kind", "amount"])
    frame["currency"] = "EUR"

    assert overview(frame).to_dict("records") == [
        {
            "currency": "EUR",
            "total_transactions": count,
            "total_income": income,
            "total_expenses": expenses,
            "balance": balance,
        },
    ]


@pytest.fixture
def summary_frame():
    frame = pd.DataFrame(
        [
            ("T001", "2026-10-01", "expense", 50.00, "USD"),
            ("T002", "2026-09-01", "income", 1000.00, "EUR"),
            ("T003", "2026-09-30", "expense", 100.00, "EUR"),
            ("T004", "2026-10-01", "expense", 200.00, "EUR"),
            ("T005", "2026-09-01", "income", 500.00, "USD"),
            ("T006", "2025-09-01", "income", 100.00, "EUR"),
        ],
        columns=["id", "date", "kind", "amount", "currency"],
    )
    frame["date"] = pd.to_datetime(frame["date"])
    frame.index = [0, 0, 1, 1, 2, 2]
    return frame


def test_overview_keeps_currencies_separate(summary_frame):
    assert overview(summary_frame).to_dict("records") == [
        {
            "currency": "EUR",
            "total_transactions": 4,
            "total_income": 1100.00,
            "total_expenses": 300.00,
            "balance": 800.00,
        },
        {
            "currency": "USD",
            "total_transactions": 2,
            "total_income": 500.00,
            "total_expenses": 50.00,
            "balance": 450.00,
        },
    ]


def test_monthly_summary_groups_by_year_month_and_currency(summary_frame):
    assert monthly_summary(summary_frame).to_dict("records") == [
        {
            "month": pd.Period("2025-09"),
            "currency": "EUR",
            "total_transactions": 1,
            "total_income": 100.00,
            "total_expenses": 0.00,
            "balance": 100.00,
        },
        {
            "month": pd.Period("2026-09"),
            "currency": "EUR",
            "total_transactions": 2,
            "total_income": 1000.00,
            "total_expenses": 100.00,
            "balance": 900.00,
        },
        {
            "month": pd.Period("2026-09"),
            "currency": "USD",
            "total_transactions": 1,
            "total_income": 500.00,
            "total_expenses": 0.00,
            "balance": 500.00,
        },
        {
            "month": pd.Period("2026-10"),
            "currency": "EUR",
            "total_transactions": 1,
            "total_income": 0.00,
            "total_expenses": 200.00,
            "balance": -200.00,
        },
        {
            "month": pd.Period("2026-10"),
            "currency": "USD",
            "total_transactions": 1,
            "total_income": 0.00,
            "total_expenses": 50.00,
            "balance": -50.00,
        },
    ]


@pytest.mark.parametrize("summarize", [overview, monthly_summary])
def test_summary_functions_preserve_input(summary_frame, summarize):
    original = summary_frame.copy(deep=True)

    result = summarize(summary_frame)
    result.loc[:, "total_income"] = 999.00

    assert_frame_equal(summary_frame, original)


@pytest.mark.parametrize(
    ("summarize", "group_columns"),
    [(overview, ["currency"]), (monthly_summary, ["month", "currency"])],
)
def test_summary_functions_return_empty_tables(summary_frame, summarize, group_columns):
    result = summarize(summary_frame.iloc[:0])

    assert result.empty
    assert list(result.columns) == [
        *group_columns,
        "total_transactions",
        "total_income",
        "total_expenses",
        "balance",
    ]
