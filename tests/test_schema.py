from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.db.engine import ensure_missing_columns
from press_digest.db.models import RevuePresse

# `chemin_pdf` y figure encore : la colonne existait avant, et `ensure_missing_columns` ne retire
# jamais rien — ce test est la seule preuve écrite de ce comportement.
SCHEMA_HISTORIQUE = """
CREATE TABLE revues_presse (
    id INTEGER PRIMARY KEY,
    date_edition DATE NOT NULL,
    type_edition VARCHAR NOT NULL,
    contenu_html VARCHAR NOT NULL,
    chemin_pdf VARCHAR,
    envoyee_le DATETIME
)
"""


@pytest.fixture
def base_historique() -> Iterator[Engine]:
    """BDD figée au schéma d'avant l'ajout de la période couverte."""
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False})
    with eng.begin() as conn:
        conn.execute(text(SCHEMA_HISTORIQUE))
    yield eng
    eng.dispose()


def test_les_colonnes_ajoutees_sont_creees_sur_une_bdd_existante(base_historique: Engine) -> None:
    ajoutees = ensure_missing_columns(base_historique)

    assert sorted(ajoutees) == ["revues_presse.coverage_from", "revues_presse.coverage_to"]

    with Session(base_historique) as session:
        session.add(RevuePresse(date_edition=date(2026, 12, 12)))
        session.commit()
        revue = session.exec(select(RevuePresse)).first()
        assert revue is not None
        assert revue.coverage_from is None


def test_l_ajout_de_colonnes_est_idempotent(base_historique: Engine) -> None:
    ensure_missing_columns(base_historique)

    assert ensure_missing_columns(base_historique) == []
