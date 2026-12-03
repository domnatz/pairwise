from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from pairwise.core.models import AuditEvent, Membership, Run
from pairwise.features.auth import Actor, Identity
from pairwise.reconciliation.engine import CONFIG, VERSION

Source = Literal["bank", "internal"]


def find_run(db: Session, user: Identity, run_id: UUID, lock: bool = False) -> tuple[Run, Actor]:
    statement = (
        select(Run, Membership.role)
        .join(Membership, Membership.workspace_id == Run.workspace_id)
        .where(Run.id == run_id, Membership.user_id == user.id)
    )
    if lock:
        statement = statement.with_for_update(of=Run)
    result = db.execute(statement).one_or_none()
    if not result:
        raise HTTPException(404, "Reconciliation run not found.")
    run, role = result
    return run, Actor(user.id, run.workspace_id, role)


def audit(
    db: Session,
    run: Run,
    action: str,
    *,
    actor: UUID | None = None,
    entity: UUID | None = None,
    reason: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    db.add(
        AuditEvent(
            workspace_id=run.workspace_id,
            run_id=run.id,
            actor_id=actor,
            action=action,
            entity_id=entity,
            before=before,
            after=after,
            reason=reason,
            algorithm=run.algorithm,
            timestamp=datetime.now(UTC),
        )
    )


def new_run(db: Session, actor: Actor, **values) -> Run:
    run = Run(
        workspace_id=actor.workspace_id,
        created_by=actor.user_id,
        algorithm=VERSION,
        config=CONFIG.copy(),
        **values,
    )
    db.add(run)
    db.flush()
    audit(
        db,
        run,
        "run_created",
        actor=actor.user_id,
        entity=run.id,
        after={"status": "draft", "currency": run.currency, "config": run.config},
    )
    return run
