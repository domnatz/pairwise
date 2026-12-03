from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from pairwise.core.settings import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
session_factory = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with session_factory() as db:
        yield db
