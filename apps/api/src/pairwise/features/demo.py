import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import StringIO
from uuid import uuid4

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from pairwise.core.db import session_factory
from pairwise.core.models import AuditEvent, ImportBatch, Membership, Record, Run, User, Workspace
from pairwise.core.settings import DEMO_WORKSPACE, settings
from pairwise.features.auth import Actor, dummy_hash
from pairwise.features.common import Source, audit, new_run
from pairwise.features.imports import record_values
from pairwise.features.storage import discard
from pairwise.jobs.tasks import apply_matching
from pairwise.reconciliation.fixtures import demo_sources
from pairwise.reconciliation.normalization import Mapping, normalize_row
from pairwise.reconciliation.run_lifecycle import IN_PROGRESS, advance_run

HEADERS = ("Date", "Reference", "Description", "Amount", "Currency")
SOURCES: tuple[Source, Source] = ("bank", "internal")
DEMO_RUN = "November reconciliation"
DEMO_MAPPING = Mapping(
    date_column="Date",
    date_format="%Y-%m-%d",
    number_format="dot",
    positive_direction="inflow",
    debit_direction="outflow",
    amount_column="Amount",
    reference_column="Reference",
    description_column="Description",
    currency_column="Currency",
)


def provision_guest(db: Session) -> User:
    guest_id = uuid4()
    user = User(
        id=guest_id,
        email=f"guest-{guest_id.hex}@demo.pairwise.example",
        password_hash=dummy_hash,
        guest_expires_at=datetime.now(UTC) + timedelta(hours=settings.session_hours),
    )
    workspace = Workspace(id=uuid4(), name=f"{DEMO_WORKSPACE} {guest_id.hex}")
    db.add_all((user, workspace))
    db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=user.id, role="owner"))
    actor = Actor(user.id, workspace.id, "owner")
    run = new_run(db, actor, name=DEMO_RUN, currency="PHP", tolerance=3)
    for source, rows in zip(SOURCES, demo_sources(), strict=True):
        file = StringIO()
        writer = csv.writer(file)
        writer.writerow(HEADERS)
        writer.writerows(rows)
        content = file.getvalue().encode()
        batch = ImportBatch(
            id=uuid4(),
            run_id=run.id,
            source=source,
            filename=f"november-{source}.csv",
            size=len(content),
            sha256=sha256(content).hexdigest(),
            sheets=[],
            mapping=DEMO_MAPPING.model_dump(),
            confirmed=True,
        )
        db.add(batch)
        db.flush()
        normalized = [
            normalize_row(
                number,
                dict(zip(HEADERS, values, strict=True)),
                DEMO_MAPPING,
                run.currency,
                run.from_date,
                run.to_date,
            )
            for number, values in enumerate(rows, start=2)
        ]
        db.execute(insert(Record), [record_values(row, batch, run) for row in normalized])
        invalid = sum(row.exclusion is not None for row in normalized)
        audit(
            db,
            run,
            "source_confirmed",
            entity=batch.id,
            after={
                "source": source,
                "eligible": len(rows) - invalid,
                "invalid": invalid,
            },
        )
    advance_run(run, "start_demo")
    audit(db, run, "run_started", entity=run.id, after={"status": "running"})
    apply_matching(db, run)
    return user


def expire_guest_workspaces() -> None:
    keys: list[str | None] = []
    with session_factory.begin() as db:
        expired = db.execute(
            select(User.id, Membership.workspace_id)
            .join(Membership, Membership.user_id == User.id)
            .where(User.guest_expires_at <= datetime.now(UTC), Membership.role == "owner")
            .order_by(User.guest_expires_at)
            .limit(250)
            .with_for_update(of=User, skip_locked=True)
        ).all()
        for user_id, workspace_id in expired:
            runs = db.execute(
                select(Run.id, Run.status).where(Run.workspace_id == workspace_id).with_for_update()
            ).all()
            if any(status in IN_PROGRESS for _, status in runs):
                continue
            keys.extend(
                db.scalars(
                    select(ImportBatch.storage_key).where(
                        ImportBatch.run_id.in_([run_id for run_id, _ in runs]),
                        ImportBatch.storage_key.is_not(None),
                    )
                )
            )
            db.execute(delete(Run).where(Run.workspace_id == workspace_id))
            db.execute(delete(AuditEvent).where(AuditEvent.workspace_id == workspace_id))
            db.execute(delete(Membership).where(Membership.workspace_id == workspace_id))
            db.execute(delete(Workspace).where(Workspace.id == workspace_id))
            db.execute(delete(User).where(User.id == user_id))
    for key in keys:
        discard(key)
