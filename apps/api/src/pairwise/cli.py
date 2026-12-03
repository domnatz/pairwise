import argparse
from getpass import getpass

from sqlalchemy import select

from pairwise.core.db import session_factory
from pairwise.core.models import Membership, User, Workspace
from pairwise.core.settings import LEGACY_DEMO_EMAIL
from pairwise.features.auth import hasher


def add_user(email: str, workspace_name: str, role: str, password: str) -> tuple[User, Workspace]:
    with session_factory.begin() as db:
        workspace = db.scalar(select(Workspace).where(Workspace.name == workspace_name))
        user = db.scalar(select(User).where(User.email == email))
        if not workspace:
            if role != "owner":
                raise ValueError("Create the workspace owner before adding a reviewer.")
            workspace = Workspace(name=workspace_name)
            db.add(workspace)
            db.flush()
        if not user:
            user = User(email=email, password_hash=hasher.hash(password))
            db.add(user)
            db.flush()
        member = db.get(Membership, (workspace.id, user.id))
        if not member:
            if role == "owner" and db.scalar(
                select(Membership.user_id).where(
                    Membership.workspace_id == workspace.id, Membership.role == "owner"
                )
            ):
                raise ValueError("The workspace already has an owner.")
            db.add(Membership(workspace_id=workspace.id, user_id=user.id, role=role))
        elif member.role != role:
            raise ValueError("The account already has a different role in this workspace.")
        return user, workspace


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision Pairwise workspace accounts.")
    actions = parser.add_subparsers(dest="action", required=True)
    user = actions.add_parser("user")
    user.add_argument("--email", required=True)
    user.add_argument("--workspace", required=True)
    user.add_argument("--role", choices=("owner", "reviewer"), required=True)
    args = parser.parse_args()
    try:
        password = getpass("Password: ")
        if len(password) < 12 or len(password) > 256:
            raise ValueError("Enter a password between 12 and 256 characters.")
        if password != getpass("Repeat password: "):
            raise ValueError("Passwords did not match.")
        email = args.email.strip().casefold()
        workspace = args.workspace.strip()
        if not workspace or len(workspace) > 100 or "@" not in email or len(email) > 254:
            raise ValueError("Enter a valid email and a workspace name of up to 100 characters.")
        if email == LEGACY_DEMO_EMAIL or email.endswith("@demo.pairwise.example"):
            raise ValueError("The demo account is reserved for the synthetic workspace.")
        add_user(email, workspace, args.role, password)
    except ValueError as exc:
        parser.exit(status=1, message=f"{exc}\n")


if __name__ == "__main__":
    main()
