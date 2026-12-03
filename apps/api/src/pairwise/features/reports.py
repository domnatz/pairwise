import csv
import io
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, time
from decimal import Decimal
from tempfile import SpooledTemporaryFile
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, aliased

from pairwise.core.models import AuditEvent, Candidate, ImportBatch, Match, Record, Run, User
from pairwise.features.auth import DB, Identity
from pairwise.features.common import Source, find_run
from pairwise.features.contracts import AuditPage, AuditView, RecordState
from pairwise.features.review import completed

router = APIRouter(prefix="/v1/runs", tags=["reports"])
PAGE_SIZE = 25
RESULTS_HEADER = (
    "record_id",
    "source",
    "file",
    "source_row",
    "date",
    "currency",
    "direction",
    "amount",
    "reference",
    "description",
    "status",
    "exceptions",
    "counterpart_id",
    "amount_difference",
    "method",
    "decided_by",
    "decided_at",
    "reason",
    "exclusion",
)
AUDIT_HEADER = (
    "timestamp",
    "actor",
    "action",
    "entity_id",
    "reason",
    "algorithm",
    "before",
    "after",
)


def actor_name():
    return case((User.guest_expires_at.is_not(None), "Guest reviewer"), else_=User.email)


def event_statement(run: Run):
    return (
        select(AuditEvent, func.coalesce(actor_name(), "System"))
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .where(AuditEvent.run_id == run.id)
    )


@router.get("/{run_id}/audit", response_model=AuditPage)
def audit_history(
    run_id: UUID,
    db: DB,
    user: Identity,
    action: str | None = None,
    actor: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
) -> AuditPage:
    run, _ = find_run(db, user, run_id)
    stmt = event_statement(run)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if actor:
        stmt = stmt.where(func.coalesce(actor_name(), "System").icontains(actor, autoescape=True))
    if from_date:
        stmt = stmt.where(AuditEvent.timestamp >= datetime.combine(from_date, time.min, tzinfo=UTC))
    if to_date:
        stmt = stmt.where(AuditEvent.timestamp <= datetime.combine(to_date, time.max, tzinfo=UTC))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(AuditEvent.timestamp, AuditEvent.id)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    )
    return AuditPage(
        total=total,
        items=[
            AuditView(
                id=event.id,
                timestamp=event.timestamp,
                actor=email,
                action=event.action,
                entity_id=event.entity_id,
                before=event.before,
                after=event.after,
                reason=event.reason,
                algorithm=event.algorithm,
            )
            for event, email in rows
        ],
    )


def safe_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value, "f")
    raw = str(value)
    if raw.lstrip().startswith(("=", "+", "-", "@")) or raw.startswith(("\t", "\r", "\n")):
        return "'" + raw
    return raw


def results_rows(
    db: Session, run: Run, source: Source | None, status: RecordState | None
) -> Iterator[tuple]:
    other_record = aliased(Record)
    mismatch = (
        select(Candidate.components["amount_difference"].as_string())
        .join(
            other_record,
            other_record.id
            == case(
                (Candidate.bank_id == Record.id, Candidate.internal_id),
                else_=Candidate.bank_id,
            ),
        )
        .where(
            Candidate.run_id == run.id,
            Candidate.kind == "amount_mismatch",
            or_(Candidate.bank_id == Record.id, Candidate.internal_id == Record.id),
            Record.status != "matched",
            other_record.status != "matched",
        )
        .order_by(other_record.row_number)
        .limit(1)
        .correlate(Record)
        .scalar_subquery()
    )
    stmt = (
        select(Record, ImportBatch.filename, Match, actor_name(), mismatch)
        .join(ImportBatch, ImportBatch.id == Record.import_id)
        .outerjoin(
            Match,
            Match.active
            & (Match.run_id == run.id)
            & or_(Match.bank_id == Record.id, Match.internal_id == Record.id),
        )
        .outerjoin(User, User.id == Match.actor_id)
        .where(Record.run_id == run.id)
        .order_by(Record.source, Record.row_number)
    )
    if source:
        stmt = stmt.where(Record.source == source)
    if status:
        stmt = stmt.where(Record.status == status)
    yield RESULTS_HEADER
    for row, filename, match, actor, amount_difference in db.execute(
        stmt.execution_options(yield_per=500)
    ):
        other = (match.internal_id if row.source == "bank" else match.bank_id) if match else None
        yield (
            row.id,
            row.source,
            filename,
            row.row_number,
            row.transaction_date,
            row.currency,
            row.direction,
            row.amount,
            row.reference,
            row.description,
            row.status,
            ", ".join(row.flags),
            other,
            Decimal(amount_difference) if amount_difference is not None else None,
            match.method if match else None,
            (actor or "System") if match else None,
            match.decided_at if match else None,
            match.reason if match else None,
            row.exclusion,
        )


def audit_rows(db: Session, run: Run) -> Iterator[tuple]:
    yield AUDIT_HEADER
    stmt = event_statement(run).order_by(AuditEvent.timestamp, AuditEvent.id)
    for event, actor in db.execute(stmt.execution_options(yield_per=500)):
        yield (
            event.timestamp,
            actor,
            event.action,
            event.entity_id,
            event.reason,
            event.algorithm,
            json.dumps(event.before) if event.before is not None else "",
            json.dumps(event.after) if event.after is not None else "",
        )


@router.get("/{run_id}/export")
def export(
    run_id: UUID,
    db: DB,
    user: Identity,
    format: Literal["csv", "xlsx"] = "csv",
    dataset: Literal["results", "audit"] = "results",
    source: Source | None = None,
    status: RecordState | None = None,
) -> StreamingResponse:
    run, _ = find_run(db, user, run_id)
    completed(run)
    if dataset == "audit" and (source or status):
        raise HTTPException(422, "Source and status filters apply to result exports.")
    output = SpooledTemporaryFile(max_size=2 * 1024 * 1024)
    try:
        rows = (
            results_rows(db, run, source, status) if dataset == "results" else audit_rows(db, run)
        )
        if format == "xlsx":
            book = Workbook(write_only=True)
            for cell_row in (rows,) if dataset == "audit" else (rows, audit_rows(db, run)):
                sheet = book.create_sheet(
                    "Results" if cell_row is rows and dataset == "results" else "Audit"
                )
                for row in cell_row:
                    sheet.append([safe_cell(value) for value in row])
            book.save(output)
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            stream = io.TextIOWrapper(output, encoding="utf-8-sig", newline="", write_through=True)
            try:
                csv.writer(stream).writerows([safe_cell(value) for value in row] for row in rows)
            finally:
                stream.detach()
            media = "text/csv; charset=utf-8"
        output.seek(0)
    except BaseException:
        output.close()
        raise

    def chunks() -> Iterator[bytes]:
        with output:
            while chunk := output.read(64 * 1024):
                yield chunk

    return StreamingResponse(
        chunks(),
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="pairwise-{dataset}-{run.id}.{format}"',
            "Cache-Control": "no-store",
        },
    )
