from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from pairwise.core.db import session_factory
from pairwise.core.models import User, Workspace
from pairwise.core.settings import settings
from pairwise.features.demo import expire_guest_workspaces
from pairwise.main import app


def test_passwordless_demo_is_gated_and_isolated(monkeypatch):
    monkeypatch.setattr(settings, "demo", False)
    emails = []
    workspaces = []
    with (
        TestClient(app, base_url="https://pairwise.test") as first,
        TestClient(app, base_url="https://pairwise.test") as second,
    ):
        assert first.post("/v1/session/demo").status_code == 404
        assert first.get("/v1/session").status_code == 401
        monkeypatch.setattr(settings, "demo", True)

        try:
            for client in (first, second):
                response = client.post("/v1/session/demo")
                assert response.status_code == 200, response.text
                assert "httponly" in response.headers["set-cookie"].lower()
                profile = response.json()
                emails.append(profile["email"])
                workspace = profile["workspaces"][0]
                workspaces.append(UUID(workspace["id"]))
                assert profile["demo"] is True
                assert workspace["name"] == "Northstar Finance"
                assert client.post("/v1/session/demo").json() == profile
            assert workspaces[0] != workspaces[1]
            assert first.get(f"/v1/runs?workspace={workspaces[1]}").status_code == 404
            run_path = []
            for client, workspace in zip((first, second), workspaces, strict=True):
                result = client.get(f"/v1/runs?workspace={workspace}").json()
                assert result["total"] == 1
                run = result["items"][0]["run"]
                assert run["status"] == "completed"
                path = f"/v1/runs/{run['id']}"
                run_path.append(path)
                assert client.get(path).json()["summary"]["bank"]["matched"] == 28
            assert first.get(run_path[1]).status_code == 404
            assert first.delete(run_path[0]).status_code == 204
            assert second.get(run_path[1]).status_code == 200

            monkeypatch.setattr(settings, "demo", False)
            assert second.get("/v1/session").status_code == 401
            monkeypatch.setattr(settings, "demo", True)
        finally:
            with session_factory.begin() as db:
                db.execute(
                    update(User)
                    .where(User.email.in_(emails))
                    .values(guest_expires_at=datetime.now(UTC) - timedelta(minutes=1))
                )
            expire_guest_workspaces()
        assert first.get("/v1/session").status_code == 401
        with session_factory() as db:
            assert not db.scalars(select(Workspace.id).where(Workspace.id.in_(workspaces))).all()
