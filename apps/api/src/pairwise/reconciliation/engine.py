from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from rapidfuzz.fuzz import token_sort_ratio

VERSION = "1.0.0"
CONFIG: dict[str, str | int] = {
    "amount_weight": "0.50",
    "date_weight": "0.20",
    "text_weight": "0.30",
    "threshold": "0.75",
    "ambiguity_delta": "0.035",
    "candidate_limit": 3,
    "search_limit": 250,
    "reference_weight": "0.15",
}
Mode = Literal["exact", "fuzzy", "hybrid"]


@dataclass(frozen=True)
class Entry:
    id: UUID
    row: int
    day: date
    amount: Decimal
    direction: str
    currency: str
    reference: str
    description: str


@dataclass(frozen=True)
class Suggestion:
    bank: UUID
    internal: UUID
    score: Decimal
    components: dict[str, str | int]
    reasons: list[str]
    kind: str = "fuzzy"


@dataclass
class Outcome:
    exact: list[tuple[UUID, UUID]] = field(default_factory=list)
    suggestions: list[Suggestion] = field(default_factory=list)
    flags: dict[UUID, set[str]] = field(default_factory=lambda: defaultdict(set))


def window(
    index: dict, key: tuple, entry: Entry, tolerance: int, search_limit: int
) -> tuple[list[Entry], int]:
    group = index.get(key, [])
    day = entry.day.toordinal()
    order = lambda row: row.day.toordinal()  # noqa: E731
    first = bisect_left(group, day - tolerance, key=order)
    last = bisect_right(group, day + tolerance, key=order)
    return group[first : min(last, first + search_limit)], last - first


def similarity(
    bank: Entry, internal: Entry, tolerance: int, config: dict[str, str | int]
) -> Suggestion:
    distance = abs((bank.day - internal.day).days)
    date_score = Decimal(tolerance + 1 - distance) / (tolerance + 1)
    text = Decimal(str(token_sort_ratio(bank.description, internal.description))) / 100
    if not bank.description or not internal.description:
        text = Decimal(0)
    ref = Decimal(str(token_sort_ratio(bank.reference, internal.reference))) / 100
    if not bank.reference or not internal.reference:
        ref = Decimal(0)
        combined = text
    else:
        weight = Decimal(str(config["reference_weight"]))
        combined = (1 - weight) * text + weight * ref
    score = (
        Decimal(str(config["amount_weight"]))
        + Decimal(str(config["date_weight"])) * date_score
        + Decimal(str(config["text_weight"])) * combined
    ).quantize(Decimal(".0001"))
    reasons = [
        "Same amount, currency, and direction",
        f"Posting dates differ by {distance} calendar day(s)",
    ]
    if bank.reference and internal.reference:
        reasons.append(
            "References agree" if bank.reference == internal.reference else "References differ"
        )
    if not bank.description or not internal.description:
        reasons.append("Description unavailable on at least one source")
    return Suggestion(
        bank.id,
        internal.id,
        score,
        {
            "amount": "1.0000",
            "date": f"{date_score:.4f}",
            "text": f"{text:.4f}",
            "reference": f"{ref:.4f}",
            "date_days": distance,
        },
        reasons,
    )


def reconcile(
    banks: list[Entry],
    internals: list[Entry],
    tolerance: int,
    mode: Mode = "hybrid",
    *,
    config: dict[str, str | int] | None = None,
) -> Outcome:
    config = CONFIG if config is None else config
    search_limit = int(config["search_limit"])
    result = Outcome()
    reserved: set[UUID] = set()
    amount_index: dict[tuple, list[Entry]] = defaultdict(list)
    ref_index: dict[tuple, list[Entry]] = defaultdict(list)
    bank_ref = Counter(row.reference for row in banks if row.reference)
    internal_ref = Counter(row.reference for row in internals if row.reference)
    for rows in (banks, internals):
        duplicates = Counter(
            (r.currency, r.direction, r.amount, r.day, r.reference, r.description) for r in rows
        )
        counts = bank_ref if rows is banks else internal_ref
        for row in rows:
            fingerprint = (
                row.currency,
                row.direction,
                row.amount,
                row.day,
                row.reference,
                row.description,
            )
            if duplicates[fingerprint] > 1 or (row.reference and counts[row.reference] > 1):
                result.flags[row.id].add("suspected_duplicate")
    for row in sorted(internals, key=lambda item: (item.day, item.row)):
        amount_index[row.currency, row.direction, row.amount].append(row)
        if row.reference:
            ref_index[row.currency, row.direction, row.reference].append(row)

    if mode != "fuzzy":
        for bank in banks:
            if bank_ref[bank.reference] != 1 or internal_ref[bank.reference] != 1:
                continue
            matches, _ = window(
                ref_index,
                (bank.currency, bank.direction, bank.reference),
                bank,
                tolerance,
                search_limit,
            )
            if matches and matches[0].amount == bank.amount:
                other = matches[0]
                result.exact.append((bank.id, other.id))
                reserved.update((bank.id, other.id))

    threshold = Decimal(str(config["threshold"]))
    delta = Decimal(str(config["ambiguity_delta"]))
    limit = int(config["candidate_limit"])
    for bank in banks:
        if bank.id in reserved:
            continue
        equal, count = window(
            amount_index,
            (bank.currency, bank.direction, bank.amount),
            bank,
            tolerance,
            search_limit,
        )
        if count > search_limit:
            result.flags[bank.id].add("ambiguous_candidate")
        if mode != "exact":
            candidates = [
                similarity(bank, other, tolerance, config)
                for other in equal
                if other.id not in reserved
            ]
            ranked = sorted(
                (item for item in candidates if item.score >= threshold),
                key=lambda item: item.score,
                reverse=True,
            )
            result.suggestions.extend(ranked[:limit])
            if len(ranked) > 1 and ranked[0].score - ranked[1].score <= delta:
                result.flags[bank.id].add("ambiguous_candidate")
                for candidate in ranked[:limit]:
                    result.flags[candidate.internal].add("ambiguous_candidate")

        if not bank.reference:
            continue
        references, _ = window(
            ref_index,
            (bank.currency, bank.direction, bank.reference),
            bank,
            tolerance,
            search_limit,
        )
        different = [
            other
            for other in references
            if other.id not in reserved and other.amount != bank.amount
        ]
        if different:
            result.flags[bank.id].add("amount_mismatch")
        for other in different[:limit]:
            result.flags[other.id].add("amount_mismatch")
            distance = abs((bank.day - other.day).days)
            difference = bank.amount - other.amount
            result.suggestions.append(
                Suggestion(
                    bank.id,
                    other.id,
                    Decimal("0"),
                    {"amount_difference": f"{difference:.2f}", "date_days": distance},
                    ["Same reference with unequal amounts"],
                    "amount_mismatch",
                )
            )

    by_internal: dict[UUID, int] = Counter(
        candidate.internal for candidate in result.suggestions if candidate.kind == "fuzzy"
    )
    for candidate in result.suggestions:
        if candidate.kind == "fuzzy" and by_internal[candidate.internal] > 1:
            result.flags[candidate.internal].add("ambiguous_candidate")
            result.flags[candidate.bank].add("ambiguous_candidate")
    return result
