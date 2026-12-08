"""Non-interactive command-line entry point."""

import argparse
import csv
import logging
import re
import sys
from decimal import Decimal
from pathlib import Path

from budget_manager import analysis
from budget_manager.models import Transaction
from budget_manager.services import (
    add_transaction,
    calculate_totals,
    list_transactions,
    next_transaction_id,
)
from budget_manager.storage import (
    DEFAULT_TRANSACTIONS_PATH,
    load_dataset,
    load_transactions,
    save_transactions,
)
from budget_manager.validation import (
    ALLOWED_CATEGORIES,
    ALLOWED_CURRENCIES,
    ALLOWED_KINDS,
    TRANSACTION_FIELDS,
    ValidationError,
    validate_amount,
    validate_date,
    validate_id,
)

logger = logging.getLogger(__name__)


def _argument_type(validator):
    def parse(value):
        try:
            return validator(value)
        except ValidationError as error:
            raise argparse.ArgumentTypeError(str(error)) from error

    return parse


ANALYSIS_COMMANDS = {
    "overview": "Show count, income, expenses, and balance per currency",
    "monthly": "Show the monthly summary per currency",
    "ranking": "Rank expense categories by total spent",
    "percentages": "Show each category's share of expenses",
    "filter": "Show transactions for a month and/or category",
}

# File written by `budget export` for each analysis command.
EXPORT_FILES = {
    "overview": "overview.csv",
    "monthly": "monthly_summary.csv",
    "ranking": "category_ranking.csv",
    "percentages": "category_percentages.csv",
    "filter": "filtered_transactions.csv",
}
DEFAULT_EXPORT_DIR = Path("exports")


def _year_month(value):
    """argparse type for YYYY-MM month filters."""
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value):
        raise argparse.ArgumentTypeError("use YYYY-MM format, e.g. 2026-09.")
    return value


def _common_options(parser, *, root=False):
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_TRANSACTIONS_PATH if root else argparse.SUPPRESS,
        help=(
            f"Transaction CSV (default: {DEFAULT_TRANSACTIONS_PATH.as_posix()} "
            "in the current directory)"
        ),
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        default=False if root else argparse.SUPPRESS,
        help="Write diagnostic logging to stderr",
    )


def _build_parser():
    parser = argparse.ArgumentParser(description="Personal budget manager")
    _common_options(parser, root=True)
    commands = parser.add_subparsers(dest="command")

    add = commands.add_parser("add", help="Add and save a transaction")
    _common_options(add)
    add.add_argument("amount", type=_argument_type(validate_amount))
    add.add_argument("--date", required=True, type=_argument_type(validate_date))
    add.add_argument("--kind", required=True, choices=sorted(ALLOWED_KINDS))
    add.add_argument("--category", required=True, choices=sorted(ALLOWED_CATEGORIES))
    add.add_argument("--currency", default="EUR", choices=sorted(ALLOWED_CURRENCIES))
    add.add_argument(
        "--id", type=_argument_type(validate_id), help="Default: next T-number"
    )

    listing = commands.add_parser("list", help="List transactions as CSV")
    _common_options(listing)
    listing.add_argument("--category", choices=sorted(ALLOWED_CATEGORIES))
    listing.add_argument("--kind", choices=sorted(ALLOWED_KINDS))

    summary = commands.add_parser("summary", help="Show income, expenses, and balance")
    _common_options(summary)

    for name, help_text in ANALYSIS_COMMANDS.items():
        report = commands.add_parser(name, help=help_text)
        _common_options(report)
        report.add_argument(
            "--output",
            type=Path,
            help="Also export the result to this CSV file",
        )
        if name == "filter":
            report.add_argument(
                "--month", type=_year_month, help="Year and month, e.g. 2026-09"
            )
            report.add_argument("--category", choices=sorted(ALLOWED_CATEGORIES))

    export = commands.add_parser(
        "export", help="Export all analysis reports as CSV files"
    )
    _common_options(export)
    export.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_EXPORT_DIR,
        help=f"Folder for the CSV reports (default: {DEFAULT_EXPORT_DIR.as_posix()})",
    )
    export.add_argument(
        "--month",
        type=_year_month,
        help="Also export transactions from this month (YYYY-MM)",
    )
    export.add_argument(
        "--category",
        choices=sorted(ALLOWED_CATEGORIES),
        help="Also export transactions in this category",
    )

    validate = commands.add_parser(
        "validate", help="Validate a CSV without changing it"
    )
    validate.add_argument("file", type=Path, help="CSV to validate")
    validate.add_argument(
        "--verbose",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Write diagnostic logging to stderr",
    )
    return parser


def _format_amount(amount: Decimal) -> str:
    """Show at least two decimal places without discarding smaller fractions."""
    whole, _, fraction = format(amount, "f").partition(".")
    return f"{whole}.{fraction.ljust(2, '0')}"


def _print_transactions(transactions):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(TRANSACTION_FIELDS)
    for transaction in transactions:
        writer.writerow(
            [
                transaction.id,
                transaction.date.isoformat(),
                transaction.kind,
                transaction.category,
                _format_amount(transaction.amount),
                transaction.currency,
            ]
        )


def _add(args, file_path):
    try:
        transactions = load_transactions(file_path)
    except FileNotFoundError:
        transactions = []
    transaction = Transaction(
        id=args.id if args.id is not None else next_transaction_id(transactions),
        date=args.date,
        kind=args.kind,
        category=args.category,
        amount=args.amount,
        currency=args.currency,
    )
    save_transactions(file_path, add_transaction(transactions, transaction))
    logger.debug("Saved %d transactions", len(transactions) + 1)
    print(f"Added transaction {transaction.id}.")


def _build_report(command, frame, month=None, category=None):
    """Return the DataFrame produced by one analysis command."""
    if command == "overview":
        return analysis.overview(frame)
    if command == "monthly":
        return analysis.monthly_summary(frame)
    if command == "ranking":
        return analysis.expense_ranking(frame)
    if command == "percentages":
        return analysis.category_percentages(frame)
    result = analysis.filter_transactions(frame, month, category)
    result["date"] = result["date"].dt.strftime("%Y-%m-%d")
    return result


def _check_not_transaction_file(output_path, file_path):
    if output_path == file_path:
        raise ValidationError(
            f"refusing to overwrite the transaction file {file_path}; "
            "choose another output path."
        )


def _write_report(result, output_path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_path, index=False, float_format="%.2f")
    print(f"Exported {len(result)} rows to {output_path}")


def _run_analysis(args, file_path):
    """Run one pandas report, print it, and optionally export it as CSV."""
    output_path = None
    if args.output is not None:
        output_path = args.output.expanduser().resolve()
        _check_not_transaction_file(output_path, file_path)
    frame = analysis.load_transactions_frame(file_path)
    month = getattr(args, "month", None)
    category = getattr(args, "category", None)
    result = _build_report(args.command, frame, month, category)

    if result.empty:
        print("No matching transactions.")
    else:
        print(result.to_string(index=False, float_format="{:.2f}".format))

    if output_path is not None:
        _write_report(result, output_path)


def _export_reports(args, file_path):
    """Write every report as a CSV file inside the output directory."""
    output_dir = args.output_dir.expanduser().resolve()
    reports = dict(EXPORT_FILES)
    if args.month is None and args.category is None:
        del reports["filter"]
    targets = {command: output_dir / name for command, name in reports.items()}
    # Check every target before writing anything, so a clash never leaves a
    # half-finished export behind.
    for output_path in targets.values():
        _check_not_transaction_file(output_path, file_path)

    frame = analysis.load_transactions_frame(file_path)
    for command, output_path in targets.items():
        result = _build_report(command, frame, args.month, args.category)
        _write_report(result, output_path)


def main(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return
    logging.basicConfig(format="%(levelname)s: %(message)s")
    logger.setLevel(logging.DEBUG if args.verbose else logging.WARNING)
    try:
        file_path = args.file.expanduser().resolve()
        logger.debug("Using transaction file: %s", file_path)
        if args.command == "add":
            _add(args, file_path)
            return
        if args.command in ANALYSIS_COMMANDS:
            _run_analysis(args, file_path)
            return
        if args.command == "export":
            _export_reports(args, file_path)
            return
        transactions = load_dataset(file_path)
        if args.command == "validate":
            print(f"Validated {len(transactions)} transactions.")
        elif args.command == "list":
            _print_transactions(
                list_transactions(transactions, args.category, args.kind)
            )
        else:
            totals = calculate_totals(transactions)
            balance = totals["income"] - totals["expenses"]
            print(f"Income: {_format_amount(totals['income'])} EUR")
            print(f"Expenses: {_format_amount(totals['expenses'])} EUR")
            print(f"Balance: {_format_amount(balance)} EUR")
    except ValidationError as error:
        parser.error(str(error))
    except (OSError, UnicodeError) as error:
        logger.debug("Command failed", exc_info=True)
        parser.exit(1, f"Error: {error}\n")
