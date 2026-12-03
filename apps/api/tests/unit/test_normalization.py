from datetime import date
from decimal import Decimal

import pytest

from pairwise.features.reports import safe_cell
from pairwise.reconciliation.normalization import Mapping, money, normalize_row


@pytest.mark.parametrize(
    ("value", "format_", "expected"),
    [
        ("1,234.50", "dot", "1234.50"),
        ("1.234,50", "comma", "1234.50"),
        ("-0.10", "dot", "-0.10"),
        (50.1, "dot", "50.10"),
    ],
)
def test_decimal_formats(value, format_, expected):
    assert money(value, format_, "Amount") == Decimal(expected)


@pytest.mark.parametrize("value", ("1.005", "1,02.20", "Infinity", "", "=1+1"))
def test_rejects_invalid_amounts(value):
    with pytest.raises(ValueError):
        money(value, "dot", "Amount")


def test_debit_and_credit_map_to_cash_flow():
    mapping = Mapping(
        date_column="date",
        date_format="%d/%m/%Y",
        number_format="dot",
        debit_column="debit",
        credit_column="credit",
        reference_column="reference",
        debit_direction="inflow",
        positive_direction="inflow",
    )
    raw = {"date": "20/11/2026", "debit": "", "credit": "13.54", "reference": " INV-01 "}
    row = normalize_row(2, raw, mapping, "PHP", date(2026, 11, 1), None)
    assert row.transaction_date == date(2026, 11, 20)
    assert row.amount == Decimal("13.54")
    assert row.direction == "outflow"
    assert row.normalized_reference == "inv01"
    assert row.raw == raw
    assert row.exclusion is None
    assert normalize_row(2, {**raw, "debit": "1.00"}, mapping, "PHP", None, None).exclusion


def test_export_protects_text_and_preserves_decimal():
    assert safe_cell("  =2+2") == "'  =2+2"
    assert safe_cell("-reference") == "'-reference"
    assert safe_cell(Decimal("-0.10")) == "-0.10"
