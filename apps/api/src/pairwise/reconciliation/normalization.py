import csv
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal
from zipfile import ZipFile

from openpyxl import load_workbook
from pydantic import BaseModel, Field, model_validator

MAX_COLUMNS = 128
MAX_EXPANDED_BYTES = 150 * 1024 * 1024
MAX_CELL_LENGTH = 10_000


class Mapping(BaseModel):
    sheet: str | None = None
    date_column: str
    date_format: Literal["%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d-%m-%Y"]
    number_format: Literal["dot", "comma"]
    amount_column: str | None = None
    debit_column: str | None = None
    credit_column: str | None = None
    reference_column: str | None = None
    description_column: str | None = None
    currency_column: str | None = None
    direction_column: str | None = None
    positive_direction: Literal["inflow", "outflow"]
    debit_direction: Literal["inflow", "outflow"]

    @model_validator(mode="after")
    def required_columns(self) -> "Mapping":
        signed = self.amount_column is not None
        split = self.debit_column is not None and self.credit_column is not None
        if signed == (self.debit_column is not None or self.credit_column is not None) or (
            not signed and not split
        ):
            raise ValueError("Map a signed amount or both debit and credit columns.")
        if split and self.debit_column == self.credit_column:
            raise ValueError("Debit and credit must use different columns.")
        if not (self.reference_column or self.description_column):
            raise ValueError("Map a reference or description column.")
        return self

    def columns(self) -> set[str]:
        return {
            value
            for key, value in self.model_dump().items()
            if key.endswith("_column") and value is not None
        }


class ValidateImport(BaseModel):
    mapping: Mapping
    page: int = Field(default=1, ge=1, le=10_000)


@dataclass
class Normalized:
    row_number: int
    raw: dict[str, Any]
    transaction_date: date | None
    amount: Decimal | None
    direction: str | None
    reference: str
    description: str
    normalized_reference: str
    normalized_description: str
    exclusion: str | None = None
    filtered: bool = False


def opposite(direction: str) -> str:
    return "outflow" if direction == "inflow" else "inflow"


def string(value: Any) -> str:
    return "" if value is None else str(value).strip()


def money(value: Any, number_format: str, field: str) -> Decimal:
    raw = string(value)
    group, decimal = (",", ".") if number_format == "dot" else (".", ",")
    pattern = (
        rf"[+-]?(?:[0-9]+|[0-9]{{1,3}}(?:{re.escape(group)}[0-9]{{3}})+)"
        rf"(?:{re.escape(decimal)}[0-9]{{1,2}})?"
    )
    if not isinstance(value, (int, float, Decimal)) and not re.fullmatch(pattern, raw):
        raise ValueError(f"{field}: use the selected number format and at most two decimals.")
    try:
        parsed = Decimal(
            raw
            if isinstance(value, (int, float, Decimal))
            else raw.replace(group, "").replace(decimal, ".")
        )
    except InvalidOperation as exc:
        raise ValueError(f"{field}: invalid amount.") from exc
    if not parsed.is_finite() or abs(parsed) >= Decimal("100000000000000000"):
        raise ValueError(f"{field}: amount is outside the supported range.")
    exponent = parsed.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError(f"{field}: at most two decimals are supported.")
    return parsed.quantize(Decimal(".01"))


def parse_day(value: Any, format_string: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(string(value), format_string).date()
    except ValueError as exc:
        raise ValueError("Date: use the selected date format.") from exc


def normalize_row(
    row_number: int,
    raw: dict[str, Any],
    mapping: Mapping,
    currency: str,
    start: date | None,
    end: date | None,
) -> Normalized:
    def get(column: str | None) -> Any:
        return raw.get(column) if column is not None else None

    reference = string(get(mapping.reference_column))
    description = string(get(mapping.description_column))
    row = Normalized(
        row_number,
        raw,
        None,
        None,
        None,
        reference,
        description,
        re.sub(r"[\W_]+", "", reference.casefold()),
        " ".join(description.casefold().split()),
    )
    try:
        row.transaction_date = parse_day(get(mapping.date_column), mapping.date_format)
        if mapping.currency_column and string(get(mapping.currency_column)).upper() != currency:
            raise ValueError(f"Currency: expected {currency}.")
        if mapping.amount_column:
            amount = money(get(mapping.amount_column), mapping.number_format, "Amount")
            direction = (
                mapping.positive_direction if amount >= 0 else opposite(mapping.positive_direction)
            )
        else:
            debit = money(get(mapping.debit_column) or 0, mapping.number_format, "Debit")
            credit = money(get(mapping.credit_column) or 0, mapping.number_format, "Credit")
            if debit < 0 or credit < 0 or bool(debit) == bool(credit):
                raise ValueError("Debit/credit: supply exactly one positive amount.")
            amount = debit or credit
            direction = mapping.debit_direction if debit else opposite(mapping.debit_direction)
        if mapping.direction_column:
            explicit = string(get(mapping.direction_column)).casefold()
            if explicit not in {"inflow", "outflow"}:
                raise ValueError("Direction: use inflow or outflow.")
            if (not mapping.amount_column or amount < 0) and explicit != direction:
                raise ValueError("Direction: conflicts with the mapped amount.")
            direction = explicit
        if not reference and not description:
            raise ValueError("Reference or description: supply at least one value.")
        row.amount, row.direction = abs(amount), direction
        if (start and row.transaction_date < start) or (end and row.transaction_date > end):
            row.exclusion = "Outside the run date range."
            row.filtered = True
    except ValueError as exc:
        row.exclusion = str(exc)
    return row


def inspect_sheets(path: Path) -> list[str]:
    with ZipFile(path) as container:
        entries = container.infolist()
        if len(entries) > 2048 or sum(item.file_size for item in entries) > MAX_EXPANDED_BYTES:
            raise ValueError("Spreadsheet exceeds the expanded file limit.")
    book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        return book.sheetnames
    finally:
        book.close()


@contextmanager
def source_rows(path: Path, sheet: str | None) -> Iterator[Iterator[tuple[Any, ...]]]:
    if path.suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield (tuple(row) for row in csv.reader(stream, strict=True))
    else:
        book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            selected = sheet or book.sheetnames[0]
            if selected not in book.sheetnames:
                raise ValueError("Select a worksheet from this file.")
            worksheet = book[selected]
            if worksheet.max_column and worksheet.max_column > MAX_COLUMNS:
                raise ValueError(f"The source exceeds {MAX_COLUMNS} columns.")
            # Worksheet dimensions are advisory and can omit physically present rows.
            worksheet.reset_dimensions()
            yield (tuple(cell.value for cell in row) for row in worksheet.iter_rows())
        finally:
            book.close()


def headers_from(rows: Iterator[tuple[Any, ...]]) -> list[str]:
    headers = [string(value) for value in next(rows, ())]
    if not headers or len(headers) > MAX_COLUMNS:
        raise ValueError(f"Supply a header row with 1 to {MAX_COLUMNS} columns.")
    if any(not heading or len(heading) > 180 for heading in headers):
        raise ValueError("Column headings must be non-empty and at most 180 characters.")
    if len(set(headers)) != len(headers):
        raise ValueError("Column headings must be unique.")
    return headers


def raw_rows(
    rows: Iterator[tuple[Any, ...]], headers: list[str], limit: int
) -> Iterator[tuple[int, dict[str, Any]]]:
    for number, values in enumerate(rows, 2):
        if number > limit + 1:
            raise ValueError(f"The source exceeds the {limit:,}-row limit.")
        if not any(string(value) for value in values):
            continue
        if any(string(value) for value in values[len(headers) :]):
            raise ValueError(f"Row {number} contains values beyond the header columns.")
        if any(len(string(value)) > MAX_CELL_LENGTH for value in values):
            raise ValueError(
                f"Row {number} contains a cell longer than {MAX_CELL_LENGTH:,} characters."
            )
        yield (
            number,
            {header: values[i] if i < len(values) else None for i, header in enumerate(headers)},
        )


def serialize_raw(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value if value is None or isinstance(value, (str, bool, int)) else str(value)
        for key, value in raw.items()
    }
