from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pairwise.core.models import AuditEvent, ExecutionKey, ImportBatch, Record, Run
from pairwise.features.auth import DB, Actor, Identity, workspace_access
from pairwise.features.common import audit, find_run, new_run
from pairwise.features.contracts import (
    ExecuteRun,
    RunDetail,
    RunInput,
    RunListItem,
    RunPage,
    RunView,
    Summary,
)
from pairwise.features.storage import discard, import_view
from pairwise.reconciliation.run_lifecycle import IN_PROGRESS, RunState, advance_run, next_run_state

router = APIRouter(prefix="/v1/runs", tags=["runs"])
WorkspaceAccess = Annotated[Actor, Depends(workspace_access)]


def summarize(db: Session, run: Run) -> Summary:
    result = Summary()
    values = db.execute(
        select(
            Record.source, Record.direction, Record.status, func.count(), func.sum(Record.amount)
        )
        .where(Record.run_id == run.id)
        .group_by(Record.source, Record.direction, Record.status)
    )
    for source, direction, status, count, amount in values:
        totals = result.bank if source == "bank" else result.internal
        setattr(totals, status, getattr(totals, status) + count)
        if status != "excluded":
            totals.eligible += count
            if direction == "inflow":
                totals.inflow += amount
                if status != "matched":
                    totals.unresolved_inflow += amount
            elif direction == "outflow":
                totals.outflow += amount
                if status != "matched":
                    totals.unresolved_outflow += amount
    if run.status != "completed":
        return result
    flag = func.jsonb_array_elements_text(Record.flags).column_valued("flag", joins_implicitly=True)
    result.exceptions = dict(
        db.execute(
            select(flag, func.count())
            .select_from(Record)
            .where(Record.run_id == run.id, Record.status != "matched")
            .group_by(flag)
        )
        .tuples()
        .all()
    )
    if result.bank.eligible:
        result.coverage = result.bank.matched / result.bank.eligible
    return result


@router.post("", status_code=201, response_model=RunView)
def create(data: RunInput, db: DB, user: Identity) -> RunView:
    actor = workspace_access(db, user, data.workspace_id)
    actor.require_owner()
    run = new_run(db, actor, **data.model_dump(exclude={"workspace_id"}))
    db.commit()
    return RunView.model_validate(run)


@router.get("", response_model=RunPage)
def list_runs(
    actor: WorkspaceAccess,
    db: DB,
    search: str = "",
    status: RunState | None = None,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
) -> RunPage:
    filters = [Run.workspace_id == actor.workspace_id]
    if search.strip():
        filters.append(Run.name.icontains(search.strip(), autoescape=True))
    if status:
        filters.append(Run.status == status)
    total = db.scalar(select(func.count()).select_from(Run).where(*filters)) or 0
    runs = db.scalars(
        select(Run)
        .where(*filters)
        .order_by(Run.created_at.desc(), Run.id)
        .offset((page - 1) * 15)
        .limit(15)
    ).all()
    metrics = db.execute(
        select(
            Record.run_id,
            func.count().filter(Record.status != "excluded"),
            func.count().filter(Record.status == "matched"),
            func.count().filter(Record.status == "needs_review"),
        )
        .where(Record.run_id.in_([run.id for run in runs]), Record.source == "bank")
        .group_by(Record.run_id)
    )
    by_run = {run_id: (eligible, matched, review) for run_id, eligible, matched, review in metrics}
    items = []
    for run in runs:
        eligible, matched, review = by_run.get(run.id, (0, 0, 0))
        finished = run.status == "completed"
        items.append(
            RunListItem(
                run=RunView.model_validate(run),
                coverage=matched / eligible if eligible and finished else None,
                needs_review=review if finished else 0,
            )
        )
    return RunPage(items=items, total=total)


@router.get("/{run_id}", response_model=RunDetail)
def details(run_id: UUID, db: DB, user: Identity) -> RunDetail:
    run, _ = find_run(db, user, run_id)
    batches = db.scalars(
        select(ImportBatch).where(ImportBatch.run_id == run.id).order_by(ImportBatch.source)
    ).all()
    return RunDetail(
        run=RunView.model_validate(run),
        summary=summarize(db, run),
        imports=[import_view(batch) for batch in batches],
    )


@router.post("/{run_id}/execute", status_code=202, response_model=RunView)
def execute(run_id: UUID, payload: ExecuteRun, db: DB, user: Identity) -> RunView:
    from pairwise.jobs.tasks import publish

    run, actor = find_run(db, user, run_id, lock=True)
    actor.require_owner()
    if db.get(ExecutionKey, (run.id, payload.idempotency_key)):
        return RunView.model_validate(run)
    if next_run_state(run.status, "submit") is None:
        return RunView.model_validate(run)
    confirmed = db.scalar(
        select(func.count())
        .select_from(ImportBatch)
        .where(
            ImportBatch.run_id == run.id,
            ImportBatch.confirmed,
        )
    )
    if confirmed != 2:
        raise HTTPException(409, "Confirm both sources before starting a run.")
    excluded = db.scalar(
        select(func.count())
        .select_from(Record)
        .where(
            Record.run_id == run.id,
            Record.status == "excluded",
        )
    )
    if excluded and not payload.acknowledge_exclusions and run.status == "draft":
        raise HTTPException(422, "Acknowledge the excluded rows before starting the run.")
    previous = run.status
    advance_run(run, "submit")
    run.error = None
    run.attempts = 0
    db.add(ExecutionKey(run_id=run.id, key=payload.idempotency_key))
    audit(
        db,
        run,
        "run_queued",
        actor=actor.user_id,
        entity=run.id,
        before={"status": previous},
        after={"status": run.status, "excluded": excluded},
    )
    db.commit()
    publish(run.id)
    return RunView.model_validate(run)


@router.delete("/{run_id}", status_code=204)
def delete_run(run_id: UUID, db: DB, user: Identity) -> None:
    run, actor = find_run(db, user, run_id, lock=True)
    actor.require_owner()
    if run.status in IN_PROGRESS:
        raise HTTPException(409, "Wait for processing to finish before deleting the run.")
    keys = db.scalars(select(ImportBatch.storage_key).where(ImportBatch.run_id == run.id)).all()
    db.add(
        AuditEvent(
            workspace_id=run.workspace_id,
            actor_id=actor.user_id,
            action="run_deleted",
            entity_id=run.id,
        )
    )
    db.delete(run)
    db.commit()
    for key in keys:
        discard(key)
