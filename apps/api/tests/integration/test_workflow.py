from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import delete, func, select, update

from pairwise.cli import add_user
from pairwise.core.db import session_factory
from pairwise.core.models import AuditEvent, LoginSession, Match, Membership, Run, User, Workspace
from pairwise.jobs import tasks
from pairwise.main import app

PASSWORD = "synthetic-review-password"
MAPPING = dict(
    date_column="Date",
    date_format="%Y-%m-%d",
    number_format="dot",
    amount_column="Amount",
    reference_column="Reference",
    description_column="Description",
    positive_direction="inflow",
    debit_direction="outflow",
    currency_column="Currency",
)


def authenticate(client, user):
    response = client.post("/v1/session", json={"email": user.email, "password": PASSWORD})
    assert response.status_code == 200, response.text


@pytest.fixture
def accounts():
    suffix = uuid4().hex[:12]
    owner, workspace = add_user(f"owner-{suffix}@example.test", f"Test {suffix}", "owner", PASSWORD)
    reviewer, _ = add_user(f"reviewer-{suffix}@example.test", workspace.name, "reviewer", PASSWORD)
    stranger, another = add_user(
        f"other-{suffix}@example.test", f"Other {suffix}", "owner", PASSWORD
    )
    with TestClient(app, base_url="https://pairwise.test") as client:
        authenticate(client, owner)
        try:
            yield client, workspace, reviewer, stranger
        finally:
            ids = [workspace.id, another.id]
            with session_factory.begin() as db:
                run_ids = db.scalars(select(Run.id).where(Run.workspace_id.in_(ids))).all()
                db.execute(update(Run).where(Run.id.in_(run_ids)).values(status="failed"))
            for run_id in run_ids:
                client.delete(f"/v1/runs/{run_id}")
            with session_factory.begin() as db:
                db.execute(delete(Run).where(Run.workspace_id.in_(ids)))
                db.execute(delete(AuditEvent).where(AuditEvent.workspace_id.in_(ids)))
                db.execute(delete(Membership).where(Membership.workspace_id.in_(ids)))
                db.execute(delete(Workspace).where(Workspace.id.in_(ids)))
                users = [owner.id, reviewer.id, stranger.id]
                db.execute(delete(LoginSession).where(LoginSession.user_id.in_(users)))
                db.execute(delete(User).where(User.id.in_(users)))


def test_import_isolation_job_recovery_and_conflicting_decisions(accounts, monkeypatch):
    owner, workspace, reviewer, stranger = accounts
    queued = []
    monkeypatch.setattr(tasks, "publish", queued.append)
    created = owner.post(
        "/v1/runs", json={"workspace_id": str(workspace.id), "name": "Test run", "currency": "PHP"}
    )
    assert created.status_code == 201
    run_id = created.json()["id"]
    base = f"/v1/runs/{run_id}"
    with TestClient(app, base_url="https://pairwise.test") as another:
        assert another.get(base).status_code == 401
        authenticate(another, stranger)
        assert another.get(base).status_code == 404
        assert another.get(f"/v1/runs?workspace={workspace.id}").status_code == 404

    workbook = Workbook()
    workbook.active.title = "Read me"
    workbook.active.append(["Select the Payments sheet"])
    workbook.active.append(["File exported for the fixture"])
    payments = workbook.create_sheet("Payments")
    payments.append(["Date", "Reference", "Description", "Amount", "Currency"])
    payments.append(["2026-11-20", "exact 1", "Payment", 10.10, "PHP"])
    payments.append(["2026-11-21", "I-1", "Merchant settlement", 40.50, "PHP"])
    stream = BytesIO()
    workbook.save(stream)
    bank = (
        b"Date,Reference,Description,Amount,Currency\n"
        b"2026-11-20,EXACT-1,=literal reference,10.10,PHP\n"
        b"2026-11-22,B-1,Merchant settlement,40.50,PHP\n"
        b"2026-11-31,INVALID,Bad date,20.00,PHP\n"
    )
    for source, name, content in (
        ("bank", "bank.csv", bank),
        ("internal", "payments.xlsx", stream.getvalue()),
    ):
        uploaded = owner.post(base + "/imports/" + source, files={"file": (name, content)})
        assert uploaded.status_code == 200, uploaded.text
        batch = uploaded.json()
        repeated = owner.post(base + "/imports/" + source, files={"file": (name, content)})
        assert repeated.json()["duplicate"] is True
        assert repeated.json()["id"] == batch["id"]
        sheet = "Payments" if source == "internal" else None
        path = "/v1/imports/" + batch["id"]
        validated = owner.put(path + "/mapping", json={"mapping": {**MAPPING, "sheet": sheet}})
        assert validated.status_code == 200, validated.text
        assert validated.json()["valid"] == 2
        assert validated.json()["totals"]["inflow"] == "50.60"
        if source == "bank":
            assert validated.json()["invalid"] == 1
            assert owner.post(path + "/confirm", json={}).status_code == 422
        for _ in range(2):
            assert owner.post(path + "/confirm", json={"exclude_invalid": True}).status_code == 200

    token = str(uuid4())
    assert owner.post(base + "/execute", json={"idempotency_key": token}).status_code == 422
    payload = {"idempotency_key": token, "acknowledge_exclusions": True}
    assert owner.post(base + "/execute", json=payload).status_code == 202
    assert owner.post(base + "/execute", json=payload).status_code == 202
    assert len(queued) == 1
    assert owner.post(base + "/imports/bank", files={"file": ("bank.csv", bank)}).status_code == 409

    original = tasks.complete

    def broken(*args):
        raise RuntimeError("worker stopped")

    monkeypatch.setattr(tasks, "complete", broken)
    tasks.process.run(run_id)
    assert owner.get(base).json()["run"]["status"] == "failed"
    monkeypatch.setattr(tasks, "complete", original)
    assert owner.post(base + "/execute", json={"idempotency_key": str(uuid4())}).status_code == 202
    tasks.process.run(run_id)
    tasks.process.run(run_id)
    summary = owner.get(base).json()
    assert summary["summary"]["bank"]["matched"] == 1
    assert summary["summary"]["bank"]["inflow"] == "50.60"
    assert summary["summary"]["bank"]["unresolved_inflow"] == "40.50"
    assert summary["summary"]["bank"]["excluded"] == 1
    record = owner.get(base + "/records?search=B-1").json()["items"][0]
    choice = owner.get(base + "/records/" + record["id"]).json()["candidates"][0]
    decision = {
        "action": "approve",
        "target_id": choice["id"],
        "record_id": record["id"],
        "version": summary["run"]["version"],
        "reason": "Verified",
    }
    with TestClient(app, base_url="https://pairwise.test") as reviewer_client:
        authenticate(reviewer_client, reviewer)
        assert reviewer_client.delete(base).status_code == 403
        assert reviewer_client.post(base + "/execute", json=payload).status_code == 403
        with ThreadPoolExecutor(2) as pool:
            results = list(
                pool.map(
                    lambda client: client.post(base + "/decisions", json=decision),
                    (owner, reviewer_client),
                )
            )
        assert sorted(response.status_code for response in results) == [200, 409]
    match = owner.get(base + "/records/" + record["id"]).json()
    latest = owner.get(base).json()["run"]["version"]
    undone = owner.post(
        base + "/decisions",
        json={
            **decision,
            "action": "undo",
            "version": latest,
            "target_id": match["match_id"],
            "reason": "Reopen",
        },
    )
    assert undone.status_code == 200, undone.text
    with session_factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Match)
                .where(Match.run_id == queued[0], Match.active)
            )
            == 1
        )
    csv_report = owner.get(base + "/export?format=csv")
    assert csv_report.status_code == 200 and "'=literal reference" in csv_report.text
    assert "40.50" in csv_report.text
    result = owner.get(base + "/export?format=xlsx")
    book = load_workbook(BytesIO(result.content), read_only=True)
    try:
        assert book.sheetnames == ["Results", "Audit"]
        assert any("40.50" in row for row in book["Results"].values)
    finally:
        book.close()
    today = datetime.now(UTC).date().isoformat()
    audit = owner.get(
        base + "/audit",
        params={
            "action": "undo",
            "actor": "@example.test",
            "from_date": today,
            "to_date": today,
        },
    )
    assert audit.status_code == 200, audit.text
    assert audit.json()["total"] == 1

    detail = owner.get(base + "/records/" + record["id"]).json()
    reject = owner.post(
        base + "/decisions",
        json={
            **decision,
            "action": "reject",
            "version": undone.json()["version"],
            "reason": "Reference requires a manual check",
        },
    )
    assert reject.status_code == 200, reject.text
    eligible = owner.get(
        base + "/records",
        params={
            "eligible_for": record["id"],
            "source": "internal",
            "search": "I-1",
        },
    ).json()["items"]
    assert [item["id"] for item in eligible] == [detail["candidates"][0]["counterpart"]["id"]]
    linked = owner.post(
        base + "/decisions",
        json={
            **decision,
            "action": "link",
            "target_id": eligible[0]["id"],
            "version": reject.json()["version"],
            "reason": "Confirmed against internal records",
        },
    )
    assert linked.status_code == 200, linked.text
    linked_detail = owner.get(base + "/records/" + record["id"]).json()
    assert linked_detail["record"]["method"] == "manual"
    assert linked_detail["counterpart"]["id"] == eligible[0]["id"]
    assert owner.delete(base).status_code == 204
    assert owner.get(base).status_code == 404
