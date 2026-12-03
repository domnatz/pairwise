from datetime import date
from decimal import Decimal
from uuid import UUID

from pairwise.reconciliation.engine import Entry, reconcile


def entry(
    id_: int,
    reference: str,
    amount: str = "50.10",
    direction: str = "inflow",
    day: int = 12,
    description: str = "card settlement",
) -> Entry:
    return Entry(
        UUID(int=id_),
        id_,
        date(2026, 11, day),
        Decimal(amount),
        direction,
        "PHP",
        reference,
        description,
    )


def test_exact_requires_unique_references_and_financial_compatibility():
    banks = [
        entry(1, "invoice1"),
        entry(2, "duplicated"),
        entry(3, "duplicated"),
        entry(4, "amountdifference"),
        entry(5, "opposite"),
        entry(6, "delayed"),
    ]
    internal = [
        entry(11, "invoice1"),
        entry(12, "duplicated"),
        entry(14, "amountdifference", "50.11"),
        entry(15, "opposite", direction="outflow"),
        entry(16, "delayed", day=18),
    ]
    result = reconcile(banks, internal, 3)
    assert result.exact == [(UUID(int=1), UUID(int=11))]
    assert "suspected_duplicate" in result.flags[UUID(int=2)]
    assert "amount_mismatch" in result.flags[UUID(int=4)]
    assert all(s.internal not in {UUID(int=15), UUID(int=16)} for s in result.suggestions)


def test_tied_fuzzy_candidates_are_explainable_and_not_approved():
    bank = entry(1, "", description="supplier payment")
    others = [entry(i, "", description="supplier payment") for i in range(2, 7)]
    result = reconcile([bank], others, 3)
    assert not result.exact
    assert [s.internal for s in result.suggestions] == [UUID(int=i) for i in (2, 3, 4)]
    assert result.suggestions[0].components["amount"] == "1.0000"
    assert result.suggestions[0].score == Decimal("1")
    assert "ambiguous_candidate" in result.flags[bank.id]


def test_snapshot_can_change_threshold_without_replacing_defaults():
    from pairwise.reconciliation.engine import CONFIG

    bank = entry(1, "", description="supplier payment")
    other = entry(2, "", description="vendor deposit")
    assert reconcile([bank], [other], 3).suggestions
    assert not reconcile([bank], [other], 3, config={**CONFIG, "threshold": "0.99"}).suggestions


def test_missing_text_cannot_meet_initial_threshold_without_exact_reference():
    assert not reconcile(
        [entry(1, "", description="")], [entry(2, "", description="")], 3
    ).suggestions
