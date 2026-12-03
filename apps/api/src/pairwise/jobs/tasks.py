import logging
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from celery import Celery
from kombu.exceptions import OperationalError
from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import OperationalError as DatabaseUnavailable
from sqlalchemy.orm import Session

from pairwise.core.db import session_factory
from pairwise.core.models import Candidate, ImportBatch, LoginSession, Match, Record, Run
from pairwise.core.settings import settings
from pairwise.features.common import audit
from pairwise.features.storage import discard
from pairwise.reconciliation.engine import VERSION, Entry, reconcile
from pairwise.reconciliation.run_lifecycle import advance_run

logger = logging.getLogger(__name__)
app = Celery("pairwise", broker=settings.redis_url)
app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_publish_retry=False,
    broker_connection_timeout=3,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "recover-queued-runs": {"task": "pairwise.recover", "schedule": 45.0},
        "expire-raw-files": {"task": "pairwise.expire", "schedule": 3600.0},
    },
)
ATTEMPTS = 3


def publish(run_id: UUID) -> None:
    try:
        process.delay(str(run_id))
    except OperationalError:
        logger.warning("Could not publish queued run %s; recovery will retry", run_id)


def claim(run_id: UUID) -> int | None:
    with session_factory.begin() as db:
        run = db.scalar(select(Run).where(Run.id == run_id).with_for_update(skip_locked=True))
        if not run or run.status != "queued":
            return None
        advance_run(run, "claim")
        run.attempts += 1
        audit(
            db,
            run,
            "run_started",
            entity=run.id,
            before={"status": "queued"},
            after={"status": "running", "attempt": run.attempts},
        )
        return run.attempts


def entry(row: Record) -> Entry:
    assert row.transaction_date is not None and row.amount is not None and row.direction is not None
    return Entry(
        row.id,
        row.row_number,
        row.transaction_date,
        row.amount,
        row.direction,
        row.currency,
        row.normalized_reference,
        row.normalized_description,
    )


def complete(run_id: UUID, attempt: int) -> None:
    with session_factory.begin() as db:
        run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
        if not run or run.status != "running" or run.attempts != attempt:
            return
        apply_matching(db, run)


def apply_matching(db: Session, run: Run) -> None:
    rows = db.scalars(
        select(Record)
        .where(Record.run_id == run.id, Record.status != "excluded")
        .order_by(Record.source, Record.row_number)
    ).all()
    if run.algorithm != VERSION:
        raise ValueError("Unsupported algorithm version")
    outcome = reconcile(
        [entry(r) for r in rows if r.source == "bank"],
        [entry(r) for r in rows if r.source == "internal"],
        run.tolerance,
        config=run.config,
    )
    exact_ids: set[UUID] = set()
    for bank_id, internal_id in outcome.exact:
        exact_ids.update((bank_id, internal_id))
        match = Match(
            id=uuid4(),
            run_id=run.id,
            bank_id=bank_id,
            internal_id=internal_id,
            method="exact",
            reason="Unique reference and equal amount",
        )
        db.add(match)
        audit(
            db,
            run,
            "exact_match",
            entity=match.id,
            before={"status": "unmatched"},
            after={
                "bank_id": str(bank_id),
                "internal_id": str(internal_id),
                "status": "matched",
                "method": "exact",
            },
            reason=match.reason,
        )
    suggestions = []
    review_ids: set[UUID] = set()
    for candidate in outcome.suggestions:
        if candidate.kind == "fuzzy":
            review_ids.update((candidate.bank, candidate.internal))
        suggestions.append(
            dict(
                run_id=run.id,
                bank_id=candidate.bank,
                internal_id=candidate.internal,
                score=candidate.score,
                components=candidate.components,
                reasons=candidate.reasons,
                kind=candidate.kind,
            )
        )
        if len(suggestions) == 1000:
            db.execute(insert(Candidate), suggestions)
            suggestions.clear()
    if suggestions:
        db.execute(insert(Candidate), suggestions)
    for row in rows:
        flags = outcome.flags.get(row.id, set())
        if row.id in exact_ids:
            row.status = "matched"
        elif row.id in review_ids or flags:
            row.status = "needs_review"
        else:
            row.status = "unmatched"
            flags.add("missing_counterpart")
        row.flags = sorted(flags)
    advance_run(run, "complete")
    run.version += 1
    run.completed_at = datetime.now(UTC)
    audit(
        db,
        run,
        "run_completed",
        entity=run.id,
        before={"status": "running"},
        after={
            "status": "completed",
            "exact_matches": len(outcome.exact),
            "suggestions": len(outcome.suggestions),
            "eligible": len(rows),
        },
    )
    logger.info("Reconciled run %s with %d eligible records", run.id, len(rows))


def fail(run_id: UUID, attempt: int, transient: bool) -> bool:
    with session_factory.begin() as db:
        run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
        if not run or run.status != "running" or run.attempts != attempt:
            return False
        retry = transient and attempt < ATTEMPTS
        advance_run(run, "requeue" if retry else "fail")
        run.error = None if retry else "Processing stopped. Retry using the confirmed sources."
        audit(
            db,
            run,
            "run_interrupted" if retry else "run_failed",
            entity=run.id,
            before={"status": "running"},
            after={"status": run.status, "attempt": attempt},
        )
        return retry


@app.task(bind=True, name="pairwise.process", max_retries=2)
def process(self, raw_run_id: str) -> None:
    run_id = UUID(raw_run_id)
    try:
        attempt = claim(run_id)
    except DatabaseUnavailable as exc:
        raise self.retry(exc=exc, countdown=15) from exc
    if attempt is None:
        return
    try:
        complete(run_id, attempt)
    except Exception as exc:
        logger.error("Run %s failed on attempt %d (%s)", run_id, attempt, type(exc).__name__)
        if fail(run_id, attempt, isinstance(exc, DatabaseUnavailable)):
            raise self.retry(countdown=10 * 2 ** (attempt - 1)) from exc


@app.task(name="pairwise.recover")
def recover() -> None:
    cutoff = datetime.now(UTC) - timedelta(minutes=3)
    with session_factory.begin() as db:
        stale = db.scalars(
            select(Run)
            .where(Run.status == "running", Run.updated_at < cutoff)
            .with_for_update(skip_locked=True)
        ).all()
        for run in stale:
            advance_run(run, "requeue" if run.attempts < ATTEMPTS else "fail")
            if run.status == "failed":
                run.error = "The worker stopped responding. Retry using the confirmed sources."
            audit(
                db,
                run,
                "run_recovered",
                entity=run.id,
                before={"status": "running"},
                after={"status": run.status},
            )
        db.flush()
        queued = db.scalars(select(Run.id).where(Run.status == "queued").limit(200)).all()
    for run_id in queued:
        publish(run_id)


@app.task(name="pairwise.expire")
def expire() -> None:
    cutoff = datetime.now(UTC) - timedelta(days=settings.retention_days)
    with session_factory.begin() as db:
        rows = db.execute(
            select(ImportBatch, Run)
            .join(Run, Run.id == ImportBatch.run_id)
            .where(
                ImportBatch.storage_key.is_not(None),
                ImportBatch.created_at < cutoff,
                Run.status.in_(["draft", "completed", "failed"]),
            )
            .limit(500)
            .with_for_update(of=Run, skip_locked=True)
        ).all()
        for batch, run in rows:
            if not discard(batch.storage_key):
                continue
            batch.storage_key = None
            audit(db, run, "raw_file_expired", entity=batch.id, after={"source": batch.source})
        db.execute(delete(LoginSession).where(LoginSession.expires_at < func.now()))
    from pairwise.features.demo import expire_guest_workspaces

    expire_guest_workspaces()
    remove_orphans()


def remove_orphans() -> None:
    # An in-flight upload gets a key before the import transaction commits.
    cutoff = (datetime.now(UTC) - timedelta(hours=2)).timestamp()
    if not settings.storage.is_dir():
        return
    old = []
    for path in settings.storage.iterdir():
        if not re.fullmatch(r"[0-9a-f]{32}\.(csv|xlsx)", path.name):
            continue
        try:
            if path.stat().st_mtime < cutoff:
                old.append(path.name)
        except FileNotFoundError:
            continue
    with session_factory() as db:
        for start in range(0, len(old), 500):
            keys = old[start : start + 500]
            active = set(
                db.scalars(
                    select(ImportBatch.storage_key).where(
                        ImportBatch.storage_key.in_(keys),
                    )
                )
            )
            for key in set(keys) - active:
                discard(key)
