from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, select

from press_digest.db.engine import drop_unwritten_columns, ensure_missing_columns
from press_digest.db.models import RevuePresse, Sujet

# `chemin_pdf` y figure encore : la colonne existait avant, nullable, et le schéma ne retire que
# ce qui bloque les écritures. `contenu_html` est NOT NULL et partie du modèle : c'est le cas que
# `drop_unwritten_columns` doit régler, sinon plus aucun INSERT de revue ne passe.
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

# Colonnes supprimées du modèle mais restées NOT NULL sans défaut : aucun INSERT ne passe plus.
# `methodologie` et `reserves` en sont absentes : c'est ce qu'ajoute `ensure_missing_columns`.
SCHEMA_HISTORIQUE_SUJETS = """
CREATE TABLE sujets (
    id INTEGER PRIMARY KEY,
    thematique_id INTEGER NOT NULL,
    titre_synthese VARCHAR NOT NULL,
    resume VARCHAR NOT NULL,
    chiffres_cles VARCHAR NOT NULL,
    impact_cible VARCHAR NOT NULL,
    priorite INTEGER NOT NULL,
    justification_priorite VARCHAR NOT NULL,
    type_rubrique VARCHAR NOT NULL,
    est_sauvegarde BOOLEAN NOT NULL,
    first_seen_at DATETIME NOT NULL,
    last_updated_at DATETIME NOT NULL
)
"""


@pytest.fixture
def base_historique() -> Iterator[Engine]:
    """BDD figée au schéma d'avant la période couverte et la retraite de `est_sauvegarde`."""
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False})
    with eng.begin() as conn:
        conn.execute(text(SCHEMA_HISTORIQUE))
        conn.execute(text(SCHEMA_HISTORIQUE_SUJETS))
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


def test_les_colonnes_ajoutees_sont_creees_sur_une_bdd_existante(base_historique: Engine) -> None:
    # `init_db` fait les deux mouvements : la colonne NOT NULL orpheline bloque l'INSERT d'une revue
    drop_unwritten_columns(base_historique)

    ajoutees = ensure_missing_columns(base_historique)

    assert sorted(ajoutees) == [
        "revues_presse.chemin_fichier",
        "revues_presse.coverage_from",
        "revues_presse.coverage_to",
        "revues_presse.date_fin",
        "sujets.methodologie",
        "sujets.reserves",
    ]

    with Session(base_historique) as session:
        session.add(RevuePresse(date_edition=date(2026, 12, 12)))
        session.commit()
        revue = session.exec(select(RevuePresse)).first()
        assert revue is not None
        assert revue.coverage_from is None
        assert revue.chemin_fichier is None
        # Une ligne d'avant `date_fin` se lit comme la journée qu'elle a toujours été
        assert revue.date_fin is None


def test_l_ajout_de_colonnes_est_idempotent(base_historique: Engine) -> None:
    ensure_missing_columns(base_historique)

    assert ensure_missing_columns(base_historique) == []


def test_une_colonne_not_null_absente_du_modele_est_retiree(base_historique: Engine) -> None:
    assert drop_unwritten_columns(base_historique) == [
        "revues_presse.contenu_html",
        "sujets.est_sauvegarde",
    ]

    # `init_db` fait les deux mouvements : la base historique reçoit aussi les colonnes neuves
    ensure_missing_columns(base_historique)

    with Session(base_historique) as session:
        session.add(
            Sujet(
                thematique_id=1,
                titre_synthese="t",
                resume="r",
                priorite=2,
                first_seen_at=datetime.now(UTC),
                last_updated_at=datetime.now(UTC),
            )
        )
        session.commit()
        sujet = session.exec(select(Sujet)).first()
        assert sujet is not None
        assert sujet.priorite == 2


def test_une_colonne_nullable_sans_usage_est_conservee(base_historique: Engine) -> None:
    drop_unwritten_columns(base_historique)

    colonnes = {c["name"] for c in inspect(base_historique).get_columns("revues_presse")}
    assert "chemin_pdf" in colonnes
    assert "contenu_html" not in colonnes


def test_la_retraite_des_colonnes_est_idempotente(base_historique: Engine) -> None:
    drop_unwritten_columns(base_historique)

    assert drop_unwritten_columns(base_historique) == []
