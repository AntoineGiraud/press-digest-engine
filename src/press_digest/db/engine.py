from collections.abc import Iterator

import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from press_digest.config import settings


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or settings.database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


engine = build_engine()


def ensure_missing_columns(target_engine: Engine | None = None) -> list[str]:
    """Ajoute les colonnes apparues dans les modèles : `create_all()` ne fait jamais d'ALTER.

    Uniquement des colonnes nullable : une colonne NOT NULL sans valeur par défaut exige Alembic.
    """
    eng = target_engine or engine
    inspector = sa.inspect(eng)
    added: list[str] = []
    with eng.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            known = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in known or not column.nullable:
                    continue
                sql_type = column.type.compile(eng.dialect)
                conn.execute(
                    text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {sql_type}')
                )
                added.append(f"{table.name}.{column.name}")
    return added


def drop_unwritten_columns(target_engine: Engine | None = None) -> list[str]:
    """Retire les colonnes parties du modèle qui bloquent toute écriture en base.

    `create_all()` ne retire rien : une colonne `NOT NULL` sans défaut survit à sa suppression du
    modèle et fait échouer chaque INSERT (`sujets.est_sauvegarde`,
    `revue_sujets.est_prioritaire_jour`). Les colonnes devenues nullable restent en base, leurs
    données ne sont pas supprimées.
    """
    eng = target_engine or engine
    inspector = sa.inspect(eng)
    dropped: list[str] = []
    with eng.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            colonnes = {column["name"]: column for column in inspector.get_columns(table.name)}
            orphelines = set(colonnes) - {column.name for column in table.columns}
            for name in sorted(orphelines):
                colonne = colonnes[name]
                if colonne["nullable"] or colonne["default"] is not None:
                    continue
                conn.execute(text(f'ALTER TABLE "{table.name}" DROP COLUMN "{name}"'))
                dropped.append(f"{table.name}.{name}")
    return dropped


def init_db(target_engine: Engine | None = None) -> None:
    # Import des modèles pour les enregistrer dans SQLModel.metadata
    from press_digest.db import models  # noqa: F401

    eng = target_engine or engine
    SQLModel.metadata.create_all(eng)
    drop_unwritten_columns(eng)
    ensure_missing_columns(eng)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
