"pandas analysis of the validated transaction CSV."

import re
from pathlib import Path

import pandas as pd

from budget_manager.storage import DEFAULT_TRANSACTIONS_PATH, load_dataset

COLUMNS = ["id", "date", "kind", "category", "amount", "currency"]


def load_transactions_frame(
    file_path: str | Path = DEFAULT_TRANSACTIONS_PATH,
) -> pd.DataFrame:
    """Load the CSV through the validating loader and return it as a DataFrame.

    Raises FileNotFoundError if the file is missing and EmptyDatasetError if it
    holds no transactions.
    """
    transactions = load_dataset(Path(file_path).expanduser().resolve())
    frame = pd.DataFrame(
        [
            {
                "id": t.id,
                "date": t.date,
                "kind": t.kind,
                "category": t.category,
                "amount": t.amount,
                "currency": t.currency,
            }
            for t in transactions
        ],
        columns=COLUMNS,
    )
    frame["date"] = pd.to_datetime(frame["date"])
    # Decimal -> float for pandas arithmetic; round results when displaying money.
    frame["amount"] = frame["amount"].astype("float64")
    return frame


def _summarize_transactions(frame: pd.DataFrame, groups: list[str]) -> pd.DataFrame:
    """Count IDs and sum each kind once for the requested grouping columns."""
    amounts = frame.assign(
        income_amount=frame["amount"].where(frame["kind"] == "income", 0.0),
        expense_amount=frame["amount"].where(frame["kind"] == "expense", 0.0),
    )
    totals = amounts.groupby(groups, as_index=False).agg(
        total_transactions=("id", "count"),
        total_income=("income_amount", "sum"),
        total_expenses=("expense_amount", "sum"),
    )
    totals[["total_income", "total_expenses"]] = totals[
        ["total_income", "total_expenses"]
    ].round(2)
    totals["balance"] = (totals["total_income"] - totals["total_expenses"]).round(2)
    return totals


def overview(frame: pd.DataFrame) -> pd.DataFrame:
    """Return transaction count, income, expenses, and balance per currency.
    """
    return _summarize_transactions(frame, ["currency"])


def monthly_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Return transaction count, income, expenses, and balance per month/currency.

    Dates must have a pandas datetime dtype, as provided by the loader. Results
    are sorted by year-month then currency. Months without transactions are
    omitted. The temporary month column is added to a copy of the input frame.
    """
    monthly = frame.assign(month=frame["date"].dt.to_period("M"))
    return _summarize_transactions(monthly, ["month", "currency"])


def expense_ranking(frame: pd.DataFrame) -> pd.DataFrame:
    """Return spending by category, highest first within each currency.
    """
    expenses = frame.loc[frame["kind"] == "expense"]
    ranking = expenses.groupby(["currency", "category"], as_index=False).agg(
        total_expenses=("amount", "sum")
    )
    ranking["total_expenses"] = ranking["total_expenses"].round(2)
    return ranking.sort_values(
        ["currency", "total_expenses", "category"], ascending=[True, False, True]
    ).reset_index(drop=True)


def category_percentages(frame: pd.DataFrame) -> pd.DataFrame:
    """Return each expense category's share of expenses in the same currency."""

    currencies = frame[["currency"]].drop_duplicates().sort_values("currency")
    shares = currencies.merge(expense_ranking(frame), on="currency", how="left")
    shares["category"] = shares["category"].fillna("N/A")
    shares["total_expenses"] = shares["total_expenses"].fillna(0.0)
    shares["currency_total_expenses"] = (
        shares.groupby("currency")["total_expenses"].transform("sum").round(2)
    )

    # Replace zero denominators with missing values before dividing.
    denominator = shares["currency_total_expenses"].where(
        shares["currency_total_expenses"] != 0
    )
    shares["percentage"] = (
        (shares["total_expenses"] / denominator * 100)
        .round(2)
        .astype(object)
        .fillna("N/A")
    )
    return shares.reset_index(drop=True)


def filter_transactions(
    frame: pd.DataFrame,
    year_month: str | None = None,
    category: str | None = None,
) -> pd.DataFrame:
    """Return rows matching YYYY-MM and/or category, preserving their order."""
    selected = pd.Series(True, index=frame.index)
    if year_month is not None:
        if not isinstance(year_month, str) or not re.fullmatch(
            r"[0-9]{4}-(0[1-9]|1[0-2])", year_month
        ):
            raise ValueError("year_month must use YYYY-MM format, e.g. '2026-09'.")
        selected &= frame["date"].dt.to_period("M") == pd.Period(year_month, freq="M")
    if category is not None:
        selected &= frame["category"] == category
    return frame.loc[selected].copy()
