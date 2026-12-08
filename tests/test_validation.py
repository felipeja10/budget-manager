import csv
from dataclasses import FrozenInstanceError
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from budget_manager.models import Transaction
from budget_manager.storage import load_dataset, load_transactions
from budget_manager.validation import (
    ValidationError,
    validate_amount,
    validate_category,
    validate_currency,
    validate_date,
    validate_header,
    validate_kind,
)

EXPECTED_LABELS = ["id", "date", "kind", "category", "amount", "currency"]
TRANSACTION_DATA = Path(__file__).resolve().parents[1] / "data" / "transactions.csv"


@pytest.mark.parametrize(
    "labels",
    [
        EXPECTED_LABELS,
        ["currency", "amount", "category", "kind", "date", "id"],
    ],
)
def test_header_with_exactly_six_expected_labels(labels):
    assert len(labels) == 6
    assert validate_header(labels) == labels


@pytest.mark.parametrize(
    "labels",
    [
        [*EXPECTED_LABELS, "extra"],
        [*EXPECTED_LABELS, "notes", "tags"],
        [*EXPECTED_LABELS, "currency"],
    ],
)
def test_header_with_more_than_six_labels(labels):
    assert len(labels) > 6
    with pytest.raises(ValidationError, match="more than 6 columns were found"):
        validate_header(labels)


@pytest.mark.parametrize(
    "labels",
    [
        EXPECTED_LABELS[:5],
        ["id", "date"],
        [],
        None,
    ],
)
def test_header_with_less_than_six_labels(labels):
    with pytest.raises(ValidationError, match="less than 6 columns were found"):
        validate_header(labels)


@pytest.mark.parametrize(
    "labels",
    [
        ["id", "date", "kind", "category", "amount", "amount"],
        ["id", "date", "kind", "category", "amount", "price"],
    ],
)
def test_header_with_six_labels_but_wrong_names(labels):
    with pytest.raises(ValidationError, match="each field exactly once"):
        validate_header(labels)


def test_valid_record_becomes_typed_transaction(valid_record):
    transaction = Transaction.from_record(valid_record)
    assert transaction.date == date(2026, 9, 4)
    assert transaction.amount == Decimal("18.50")
    assert transaction.currency == "EUR"


def test_valid_leap_day():
    assert validate_date("2024-02-29") == date(2024, 2, 29)


@pytest.mark.parametrize(
    "value",
    [
        "2026-02-30",
        "2025-02-29",
        "2026-13-01",
        "2026-00-01",
        "2026-09-00",
        "0000-01-01",
        "2026-9-04",
        "20260904",
        "2026-W36-5",
        "04/09/2026",
        "2026-09-04T12:00:00",
        "",
        None,
        datetime(2026, 9, 4, 12),
    ],
)
def test_invalid_dates(value):
    with pytest.raises(ValidationError, match="date"):
        validate_date(value)


@pytest.mark.parametrize("value", ["0.01", "18.50", Decimal("12.34"), 2])
def test_positive_amounts(value):
    assert validate_amount(value) == Decimal(value)


@pytest.mark.parametrize(
    "value",
    [
        "0",
        "0.00",
        "-0",
        "-10",
        "-0.01",
        "NaN",
        "sNaN",
        "Infinity",
        "-Infinity",
        "abc",
        "",
        "18,50",
        None,
        True,
        False,
        18.5,
        Decimal("NaN"),
        Decimal(-1),
    ],
)
def test_invalid_amounts(value):
    with pytest.raises(ValidationError, match="amount"):
        validate_amount(value)


@pytest.mark.parametrize("value", ["income", "expense"])
def test_valid_kinds(value):
    assert validate_kind(value) == value


@pytest.mark.parametrize("value", ["shopping", "Income", "", None])
def test_invalid_kinds(value):
    with pytest.raises(ValidationError, match="kind"):
        validate_kind(value)


@pytest.mark.parametrize("value", ["housing", "other", "rent", "refund", "food"])
def test_categories_from_notes_and_sample(value):
    assert validate_category(value) == value


@pytest.mark.parametrize("value", ["unknown", "Food", "", None])
def test_invalid_categories(value):
    with pytest.raises(ValidationError, match="category"):
        validate_category(value)


@pytest.mark.parametrize("value", ["USD", "GBP", "eur", "EURO", "", None])
def test_invalid_currencies(value):
    with pytest.raises(ValidationError, match="currency"):
        validate_currency(value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", " "),
        ("date", "2026-02-30"),
        ("amount", Decimal(-1)),
        ("kind", "invalid"),
        ("category", "invalid"),
        ("currency", "USD"),
    ],
)
def test_direct_construction_also_rejects_invalid_fields(valid_record, field, value):
    valid_record[field] = value
    with pytest.raises(ValidationError, match=field):
        Transaction(**valid_record)


def test_missing_record_field(valid_record):
    del valid_record["amount"]
    with pytest.raises(ValidationError, match="missing fields: amount"):
        Transaction.from_record(valid_record)


def test_unexpected_record_field(valid_record):
    valid_record["extra"] = "value"
    with pytest.raises(ValidationError, match="unexpected fields: extra"):
        Transaction.from_record(valid_record)


# --- Invalid data: each rule rejects bad values and names the transaction ---


def write_rows(path, rows):
    """Write a CSV with the standard header and the given row dicts."""
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=EXPECTED_LABELS)
        writer.writeheader()
        writer.writerows(rows)


def test_unique_ids_are_accepted(tmp_path, valid_record):
    path = tmp_path / "transactions.csv"
    write_rows(path, [valid_record, {**valid_record, "id": "T002"}])
    assert [t.id for t in load_transactions(path)] == ["T001", "T002"]


def test_duplicate_id_raises_error_without_naming_the_id(tmp_path, valid_record):
    path = tmp_path / "transactions.csv"
    write_rows(path, [valid_record, {**valid_record, "amount": "5.00"}])
    with pytest.raises(ValidationError, match="duplicate id found") as error:
        load_transactions(path)
    assert "T001" not in str(error.value)


@pytest.mark.parametrize(
    "value", ["2026/09/04", "04-09-2026", "2026-9-4", "20260904", "2026-02-30"]
)
def test_date_must_match_yyyy_mm_dd(valid_record, value):
    with pytest.raises(ValidationError, match=r"^transaction T001: date"):
        Transaction.from_record({**valid_record, "date": value})


@pytest.mark.parametrize("value", ["income", "expense"])
def test_kind_accepts_only_income_and_expense(valid_record, value):
    assert Transaction.from_record({**valid_record, "kind": value}).kind == value


@pytest.mark.parametrize("value", ["transfer", "Expense", "INCOME", ""])
def test_invalid_kind_names_transaction(valid_record, value):
    with pytest.raises(ValidationError, match=r"^transaction T001: kind"):
        Transaction.from_record({**valid_record, "kind": value})


@pytest.mark.parametrize(
    ("value", "expected"),
    [("18", Decimal(18)), ("18.5", Decimal("18.5")), ("0.01", Decimal("0.01"))],
)
def test_amount_with_up_to_two_decimals(valid_record, value, expected):
    assert Transaction.from_record({**valid_record, "amount": value}).amount == expected


@pytest.mark.parametrize("value", ["0", "0.00", "-0", "-0.01", "-20.00"])
def test_amount_must_be_positive_and_names_transaction(valid_record, value):
    with pytest.raises(
        ValidationError, match=r"^transaction T001: amount must be .* greater than 0"
    ):
        Transaction.from_record({**valid_record, "amount": value})


@pytest.mark.parametrize("value", ["18.505", "0.001", "18.500", "1.23456"])
def test_amount_with_more_than_two_decimals_names_transaction(valid_record, value):
    with pytest.raises(
        ValidationError,
        match=r"^transaction T001: amount .* no more than 2 decimal places",
    ):
        Transaction.from_record({**valid_record, "amount": value})


@pytest.mark.parametrize("value", ["USD", "eur", "€", ""])
def test_currency_must_be_eur_and_names_transaction(valid_record, value):
    with pytest.raises(ValidationError, match=r"^transaction T001: currency"):
        Transaction.from_record({**valid_record, "currency": value})


def test_loader_reports_row_and_transaction(tmp_path, valid_record):
    path = tmp_path / "transactions.csv"
    write_rows(path, [valid_record, {**valid_record, "id": "T002", "amount": "1.999"}])
    with pytest.raises(ValidationError, match=r"^row 3: transaction T002: amount"):
        load_transactions(path)


def test_transaction_data_file_is_valid():
    """Every row of data/transactions.csv passes validation.

    load_dataset raises ValidationError (naming the bad row) if any row is
    invalid, the header is wrong, an id is repeated, or the file is empty.
    """
    transactions = load_dataset(TRANSACTION_DATA)
    assert transactions
    assert len({t.id for t in transactions}) == len(transactions)


def test_validated_transaction_cannot_be_mutated(valid_record):
    transaction = Transaction.from_record(valid_record)
    with pytest.raises(FrozenInstanceError):
        transaction.amount = Decimal(-1)
