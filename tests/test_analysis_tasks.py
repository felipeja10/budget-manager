"""Expected results for expense ranking, percentages, and filtered views."""

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from budget_manager.analysis import (
    category_percentages,
    expense_ranking,
    filter_transactions,
)


@pytest.fixture
def analysis_frame():
    frame = pd.DataFrame(
        [
            ("T001", "2026-09-01", "income", "salary", 2000.00, "EUR"),
            ("T002", "2026-09-30", "expense", "food", 30.00, "EUR"),
            ("T003", "2026-10-01", "expense", "food", 20.00, "EUR"),
            ("T004", "2026-10-02", "expense", "transport", 150.00, "EUR"),
            ("T005", "2026-10-03", "expense", "food", 80.00, "USD"),
            ("T006", "2026-10-04", "expense", "transport", 20.00, "USD"),
            ("T007", "2026-10-05", "income", "salary", 1000.00, "GBP"),
            ("T008", "2025-09-30", "income", "gift", 10.00, "EUR"),
        ],
        columns=["id", "date", "kind", "category", "amount", "currency"],
    )
    frame["date"] = pd.to_datetime(frame["date"])
    # Repeated index labels are valid, for example after concatenating frames.
    frame.index = [0, 0, 1, 1, 2, 2, 3, 3]
    return frame


def test_expense_ranking_keeps_currencies_separate(analysis_frame):
    assert expense_ranking(analysis_frame).to_dict("records") == [
        {"currency": "EUR", "category": "transport", "total_expenses": 150.00},
        {"currency": "EUR", "category": "food", "total_expenses": 50.00},
        {"currency": "USD", "category": "food", "total_expenses": 80.00},
        {"currency": "USD", "category": "transport", "total_expenses": 20.00},
    ]


def test_percentages_state_denominator_and_handle_zero_expenses(analysis_frame):
    assert category_percentages(analysis_frame).to_dict("records") == [
        {
            "currency": "EUR",
            "category": "transport",
            "total_expenses": 150.00,
            "currency_total_expenses": 200.00,
            "percentage": 75.00,
        },
        {
            "currency": "EUR",
            "category": "food",
            "total_expenses": 50.00,
            "currency_total_expenses": 200.00,
            "percentage": 25.00,
        },
        {
            "currency": "GBP",
            "category": "N/A",
            "total_expenses": 0.00,
            "currency_total_expenses": 0.00,
            "percentage": "N/A",
        },
        {
            "currency": "USD",
            "category": "food",
            "total_expenses": 80.00,
            "currency_total_expenses": 100.00,
            "percentage": 80.00,
        },
        {
            "currency": "USD",
            "category": "transport",
            "total_expenses": 20.00,
            "currency_total_expenses": 100.00,
            "percentage": 20.00,
        },
    ]


@pytest.mark.parametrize(
    ("filters", "expected_ids"),
    [
        ({}, ["T001", "T002", "T003", "T004", "T005", "T006", "T007", "T008"]),
        ({"year_month": "2026-09"}, ["T001", "T002"]),
        ({"category": "food"}, ["T002", "T003", "T005"]),
        ({"year_month": "2026-10", "category": "food"}, ["T003", "T005"]),
        ({"year_month": "2027-01"}, []),
        ({"category": "unknown"}, []),
    ],
)
def test_filters_match_month_and_or_category(analysis_frame, filters, expected_ids):
    assert filter_transactions(analysis_frame, **filters)["id"].tolist() == expected_ids


@pytest.mark.parametrize("year_month", ["2026", "2026-9", "2026-13", "2026-00", 202609])
def test_invalid_month_filter_is_rejected(analysis_frame, year_month):
    with pytest.raises(ValueError, match="year_month must use YYYY-MM"):
        filter_transactions(analysis_frame, year_month=year_month)


def test_filter_before_percentage_changes_the_denominator(analysis_frame):
    selected = filter_transactions(analysis_frame, year_month="2026-09")

    assert category_percentages(selected).to_dict("records") == [
        {
            "currency": "EUR",
            "category": "food",
            "total_expenses": 30.00,
            "currency_total_expenses": 30.00,
            "percentage": 100.00,
        },
    ]


def test_analysis_does_not_change_source_frame(analysis_frame):
    original = analysis_frame.copy(deep=True)

    expense_ranking(analysis_frame)
    category_percentages(analysis_frame)
    filtered = filter_transactions(analysis_frame, category="food")
    filtered.loc[:, "amount"] = 999.00

    assert_frame_equal(analysis_frame, original)


def test_empty_results_keep_their_columns(analysis_frame):
    empty = filter_transactions(analysis_frame, year_month="2027-01")
    ranking = expense_ranking(empty)
    shares = category_percentages(empty)

    assert ranking.empty
    assert list(ranking.columns) == ["currency", "category", "total_expenses"]
    assert shares.empty
    assert list(shares.columns) == [
        "currency",
        "category",
        "total_expenses",
        "currency_total_expenses",
        "percentage",
    ]


def test_expense_ranking_orders_ties_and_rounds_money(analysis_frame):
    frame = analysis_frame.iloc[:3].copy()
    frame.loc[:, "kind"] = "expense"
    frame.loc[:, "category"] = ["food", "food", "transport"]
    frame.loc[:, "amount"] = [0.10, 0.20, 0.30]

    assert expense_ranking(frame).to_dict("records") == [
        {"currency": "EUR", "category": "food", "total_expenses": 0.30},
        {"currency": "EUR", "category": "transport", "total_expenses": 0.30},
    ]
