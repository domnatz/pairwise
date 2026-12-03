from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql import ColumnElement

from pairwise.core.models import Candidate, ImportBatch, Match, Record, Run
from pairwise.features.auth import DB, Identity
from pairwise.features.common import audit, find_run
from pairwise.features.contracts import (
    CandidateView,
    Decision,
    RecordDetail,
    RecordPage,
    RecordState,
    RecordView,
    RunView,
)

router = APIRouter(prefix="/v1/runs", tags=["review"])
PAGE_SIZE = 25


def completed(run: Run) -> None:
    if run.status != "completed":
        raise HTTPException(409, "Review is available after processing finishes.")


def record_for(db: Session, run: Run, id_: UUID) -> Record:
    record = db.scalar(select(Record).where(Record.run_id == run.id, Record.id == id_))
    if not record:
        raise HTTPException(404, "Record not found in this run.")
    return record


def pair_filter(id_: UUID):
    return or_(Match.bank_id == id_, Match.internal_id == id_)


def options(db: Session, row: Record) -> list[tuple[Candidate, Record]]:
    if row.status in {"matched", "excluded"}:
        return []
    here, there = (
        (Candidate.bank_id, Candidate.internal_id)
        if row.source == "bank"
        else (Candidate.internal_id, Candidate.bank_id)
    )
    query = (
        select(Candidate, Record)
        .join(Record, Record.id == there)
        .where(
            here == row.id,
            Candidate.run_id == row.run_id,
            ~Candidate.rejected,
            Record.status.not_in(["matched", "excluded"]),
        )
    )
    out: list[tuple[Candidate, Record]] = []
    for kind in ("fuzzy", "amount_mismatch"):
        out.extend(
            (candidate, other)
            for candidate, other in db.execute(
                query.where(Candidate.kind == kind)
                .order_by(Candidate.score.desc(), Record.row_number)
                .limit(3)
            )
        )
    return out


@router.get("/{run_id}/records", response_model=RecordPage)
def records(
    run_id: UUID,
    db: DB,
    user: Identity,
    source: Literal["bank", "internal", "all"] = "bank",
    search: str = "",
    status: RecordState | None = None,
    exception: str | None = None,
    method: Literal["exact", "fuzzy", "manual"] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
    sort: Literal["date", "amount", "score"] = "date",
    descending: bool = False,
    eligible_for: UUID | None = None,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
) -> RecordPage:
    run, _ = find_run(db, user, run_id)
    completed(run)
    filters = [Record.run_id == run.id]
    if source != "all":
        filters.append(Record.source == source)
    if status:
        filters.append(Record.status == status)
    if exception:
        filters.extend((Record.flags.contains([exception]), Record.status != "matched"))
    if search.strip():
        filters.append(
            or_(
                Record.reference.icontains(search.strip(), autoescape=True),
                Record.description.icontains(search.strip(), autoescape=True),
            )
        )
    if from_date is not None:
        filters.append(Record.transaction_date >= from_date)
    if to_date is not None:
        filters.append(Record.transaction_date <= to_date)
    if min_amount is not None:
        filters.append(Record.amount >= min_amount)
    if max_amount is not None:
        filters.append(Record.amount <= max_amount)
    if eligible_for:
        origin = record_for(db, run, eligible_for)
        if origin.status in {"matched", "excluded"} or origin.source == source:
            return RecordPage(items=[], total=0)
        filters += [
            Record.source != origin.source,
            Record.amount == origin.amount,
            Record.direction == origin.direction,
            Record.currency == origin.currency,
            Record.status.not_in(["matched", "excluded"]),
        ]
    counterpart = aliased(Record)
    candidate_other: ColumnElement[bool]
    if source == "all":
        candidate_row = or_(Candidate.bank_id == Record.id, Candidate.internal_id == Record.id)
        candidate_other = counterpart.id.in_((Candidate.bank_id, Candidate.internal_id)) & (
            counterpart.id != Record.id
        )
        match_row = or_(Match.bank_id == Record.id, Match.internal_id == Record.id)
    else:
        own, other = (
            (Candidate.bank_id, Candidate.internal_id)
            if source == "bank"
            else (Candidate.internal_id, Candidate.bank_id)
        )
        candidate_row = own == Record.id
        candidate_other = counterpart.id == other
        match_row = (Match.bank_id if source == "bank" else Match.internal_id) == Record.id
    score = (
        select(func.max(Candidate.score))
        .join(counterpart, candidate_other)
        .where(
            Candidate.run_id == run.id,
            candidate_row,
            Candidate.kind == "fuzzy",
            ~Candidate.rejected,
            counterpart.status.not_in(["matched", "excluded"]),
            Record.status.not_in(["matched", "excluded"]),
        )
        .correlate(Record)
        .scalar_subquery()
    )
    match_method = (
        select(Match.method)
        .where(
            Match.run_id == run.id,
            Match.active,
            match_row,
        )
        .correlate(Record)
        .scalar_subquery()
    )
    if method:
        filters.append(match_method == method)
    total = db.scalar(select(func.count()).select_from(Record).where(*filters)) or 0
    order = {"date": Record.transaction_date, "amount": Record.amount, "score": score}[sort]
    ordering = order.desc() if descending or sort == "score" else order.asc()
    result = db.execute(
        select(Record, score, match_method)
        .where(*filters)
        .order_by(ordering.nulls_last(), Record.row_number, Record.id)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    )
    return RecordPage(
        total=total,
        items=[
            RecordView.model_validate(row).model_copy(update={"best_score": best, "method": kind})
            for row, best, kind in result
        ],
    )


def candidate_views(db: Session, row: Record) -> list[CandidateView]:
    return [
        CandidateView(
            id=candidate.id,
            score=candidate.score,
            components=candidate.components,
            reasons=candidate.reasons,
            kind="fuzzy" if candidate.kind == "fuzzy" else "amount_mismatch",
            counterpart=RecordView.model_validate(other),
        )
        for candidate, other in options(db, row)
    ]


@router.get("/{run_id}/candidates", response_model=list[CandidateView])
def candidates(run_id: UUID, record_id: UUID, db: DB, user: Identity) -> list[CandidateView]:
    run, _ = find_run(db, user, run_id)
    completed(run)
    return candidate_views(db, record_for(db, run, record_id))


@router.get("/{run_id}/records/{record_id}", response_model=RecordDetail)
def record_detail(run_id: UUID, record_id: UUID, db: DB, user: Identity) -> RecordDetail:
    run, _ = find_run(db, user, run_id)
    completed(run)
    row = record_for(db, run, record_id)
    batch = db.get(ImportBatch, row.import_id)
    assert batch
    match = db.scalar(
        select(Match).where(Match.run_id == run.id, Match.active, pair_filter(row.id))
    )
    counterpart = None
    method = None
    if match:
        other = match.internal_id if row.source == "bank" else match.bank_id
        counterpart = RecordView.model_validate(record_for(db, run, other))
        method = match.method
    return RecordDetail(
        record=RecordView.model_validate(row).model_copy(update={"method": method}),
        raw=row.raw,
        normalized_reference=row.normalized_reference,
        normalized_description=row.normalized_description,
        filename=batch.filename,
        candidates=candidate_views(db, row),
        match_id=match.id if match else None,
        counterpart=counterpart,
        decision_reason=match.reason if match else None,
        decided_at=match.decided_at if match else None,
    )


def compatible(bank: Record, internal: Record) -> bool:
    return (
        bank.source == "bank"
        and internal.source == "internal"
        and bank.status not in {"matched", "excluded"}
        and internal.status not in {"matched", "excluded"}
        and bank.amount is not None
        and bank.amount == internal.amount
        and bank.direction == internal.direction
        and bank.currency == internal.currency
    )


def neighbors(db: Session, ids: set[UUID], run_id: UUID) -> set[UUID]:
    pairs = db.execute(
        select(Candidate.bank_id, Candidate.internal_id).where(
            Candidate.run_id == run_id,
            Candidate.kind == "fuzzy",
            or_(Candidate.bank_id.in_(ids), Candidate.internal_id.in_(ids)),
        )
    )
    return ids | {id_ for pair in pairs for id_ in pair}


def update_open_records(db: Session, run: Run, ids: set[UUID]) -> None:
    db.flush()
    rows = db.scalars(
        select(Record).where(
            Record.run_id == run.id,
            Record.id.in_(ids),
            Record.status.not_in(["matched", "excluded"]),
        )
    ).all()
    if not rows:
        return
    available_ids = [row.id for row in rows]
    bank, internal = aliased(Record), aliased(Record)
    candidates = db.execute(
        select(Candidate.bank_id, Candidate.internal_id)
        .join(bank, bank.id == Candidate.bank_id)
        .join(internal, internal.id == Candidate.internal_id)
        .where(
            Candidate.run_id == run.id,
            Candidate.kind == "fuzzy",
            ~Candidate.rejected,
            or_(Candidate.bank_id.in_(available_ids), Candidate.internal_id.in_(available_ids)),
            bank.status.not_in(["matched", "excluded"]),
            internal.status.not_in(["matched", "excluded"]),
        )
    )
    pending = {id_ for pair in candidates for id_ in pair}
    for row in rows:
        flags = set(row.flags) - {"missing_counterpart"}
        if row.id not in pending:
            flags.discard("ambiguous_candidate")
        row.status = "needs_review" if flags or row.id in pending else "unmatched"
        if row.status == "unmatched":
            flags.add("missing_counterpart")
        row.flags = sorted(flags)


@router.post("/{run_id}/decisions", response_model=RunView)
def decide(run_id: UUID, data: Decision, db: DB, user: Identity) -> RunView:
    run, actor = find_run(db, user, run_id, lock=True)
    completed(run)
    if run.version != data.version:
        raise HTTPException(409, "This run changed. Review the refreshed record before deciding.")
    row = record_for(db, run, data.record_id)
    initial = {"record_status": row.status}
    affected = {row.id}
    if data.action == "undo":
        existing = db.scalar(
            select(Match).where(
                Match.id == data.target_id,
                Match.run_id == run.id,
                Match.active,
                pair_filter(row.id),
            )
        )
        if not existing:
            raise HTTPException(409, "This match is no longer active.")
        bank, internal = (
            record_for(db, run, existing.bank_id),
            record_for(db, run, existing.internal_id),
        )
        existing.active = False
        bank.status = internal.status = "unmatched"
        entity = existing.id
    else:
        suggested = None
        if data.action != "link":
            suggested = db.scalar(
                select(Candidate).where(
                    Candidate.run_id == run.id,
                    Candidate.id == data.target_id,
                    Candidate.kind == "fuzzy",
                    ~Candidate.rejected,
                    or_(Candidate.bank_id == row.id, Candidate.internal_id == row.id),
                )
            )
            if not suggested:
                raise HTTPException(409, "This suggestion is no longer available.")
            bank, internal = (
                record_for(db, run, suggested.bank_id),
                record_for(db, run, suggested.internal_id),
            )
        else:
            other = record_for(db, run, data.target_id)
            bank, internal = (row, other) if row.source == "bank" else (other, row)
        if not compatible(bank, internal):
            raise HTTPException(
                409, "The records must be available with equal amounts, currency, and direction."
            )
        if data.action == "reject" and suggested is not None:
            suggested.rejected = True
            entity = suggested.id
        else:
            entity = uuid4()
            db.add(
                Match(
                    id=entity,
                    run_id=run.id,
                    bank_id=bank.id,
                    internal_id=internal.id,
                    method="fuzzy" if suggested else "manual",
                    actor_id=actor.user_id,
                    reason=data.reason or None,
                )
            )
            bank.status = internal.status = "matched"
    affected.update((bank.id, internal.id))
    update_open_records(db, run, neighbors(db, affected, run.id))
    run.version += 1
    audit(
        db,
        run,
        data.action,
        actor=actor.user_id,
        entity=entity,
        reason=data.reason or None,
        before=initial,
        after={
            "record_status": row.status,
            "bank_id": str(bank.id),
            "internal_id": str(internal.id),
            "version": run.version,
        },
    )
    db.commit()
    return RunView.model_validate(run)
