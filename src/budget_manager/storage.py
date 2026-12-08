"""Validated CSV reads and atomic saves."""

import csv
import os
from collections.abc import Iterable
from pathlib import Path
from tempfile import NamedTemporaryFile

from budget_manager.models import Transaction
from budget_manager.services import validate_transactions
from budget_manager.validation import (
    TRANSACTION_FIELDS,
    ValidationError,
    validate_header,
)

# Single source of truth for the default store, relative to the working directory.
DEFAULT_TRANSACTIONS_PATH = Path("data/transactions.csv")


def load_transactions(file_path: str | Path) -> list[Transaction]:
    """Read the whole file successfully or raise without returning partial data."""
    transactions = []
    seen_ids = set()
    with Path(file_path).open(newline="", encoding="utf-8-sig") as source:
        reader = csv.reader(source, strict=True)
        try:
            header = validate_header(next(reader, None))
            for values in reader:
                try:
                    if len(values) != len(header):
                        raise ValidationError("expected exactly six CSV fields.")
                    transaction = Transaction.from_record(dict(zip(header, values)))
                    if transaction.id in seen_ids:
                        raise ValidationError(
                            "duplicate id found; every id must be unique."
                        )
                except ValidationError as error:
                    raise ValidationError(f"row {reader.line_num}: {error}") from error
                seen_ids.add(transaction.id)
                transactions.append(transaction)
        except csv.Error as error:
            raise ValidationError(
                f"row {reader.line_num}: malformed CSV: {error}"
            ) from error
    return transactions


class EmptyDatasetError(ValidationError):
    """The transaction file exists but holds no transactions."""


def load_dataset(file_path: str | Path) -> list[Transaction]:
    """Load transactions for reading or analysis.

    Unlike ``load_transactions`` (which ``add`` uses to start a new file), this
    requires the file to exist and to contain at least one transaction.
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"transaction file not found: {path}")
    if path.stat().st_size == 0:
        raise EmptyDatasetError(f"transaction file is empty: {path}")
    transactions = load_transactions(path)
    if not transactions:
        raise EmptyDatasetError(
            f"no transactions found in {path}; the file only has a header."
        )
    return transactions


def save_transactions(
    file_path: str | Path, transactions: Iterable[Transaction]
) -> None:
    """Replace a CSV only after validating and fully writing its new contents."""
    records = validate_transactions(transactions)
    destination = Path(file_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        # The same directory keeps os.replace on the same filesystem.
        with NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as output:
            temporary = Path(output.name)
            writer = csv.writer(output)
            writer.writerow(TRANSACTION_FIELDS)
            for transaction in records:
                writer.writerow(
                    [
                        transaction.id,
                        transaction.date.isoformat(),
                        transaction.kind,
                        transaction.category,
                        str(transaction.amount),
                        transaction.currency,
                    ]
                )
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
