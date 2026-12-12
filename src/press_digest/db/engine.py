from collections.abc import Iterator

from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from press_digest.config import settings


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or settings.database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


engine = build_engine()


def init_db(target_engine: Engine | None = None) -> None:
    # Import des modèles pour les enregistrer dans SQLModel.metadata
    from press_digest.db import models  # noqa: F401

    SQLModel.metadata.create_all(target_engine or engine)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
