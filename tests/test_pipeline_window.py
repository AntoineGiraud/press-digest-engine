from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.ai.pipeline import run_analysis
from press_digest.ai.schemas import DigestOutput, SujetOutput
from press_digest.config import Settings
from press_digest.db.models import RawArticle, RevuePresse, Source
from press_digest.db.seed import seed_from_profile


def _passe(debut_heures: float, fin_minutes: float) -> tuple[datetime, datetime]:
    """Fenetre ancrees sur `now` : `fin` reste dans le futur pour rester deterministe."""
    fin = datetime.now(UTC) + timedelta(minutes=fin_minutes)
    return fin - timedelta(hours=debut_heures), fin


def _digest(raw_id: int) -> DigestOutput:
    return DigestOutput(
        sujets=[
            SujetOutput(
                raw_article_ids=[raw_id],
                thematique_code="pol_fam",
                titre_synthese="Sujet détecté",
                resume="Résumé.",
                impact_cible="Effet test.",
                priorite=1,
                justification_priorite="Publication institutionnelle.",
            )
        ],
        articles_ignores_ids=[],
    )


def _add_article(
    session: Session, source_id: int, marker: str, collecte: datetime | None = None
) -> None:
    session.add(
        RawArticle(
            source_id=source_id,
            url=f"https://example.org/{marker}",
            titre=f"Article {marker}",
            date_publication=datetime.now(UTC),
            date_collecte=collecte or datetime.now(UTC),
        )
    )
    session.commit()


@pytest.fixture
def seeded(in_memory_engine: Engine, app_settings: Settings) -> int:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        source = session.exec(select(Source)).first()
        assert source is not None and source.id is not None
        _add_article(session, source.id, "premier")
        return source.id


def test_la_fenetre_de_collecte_est_enregistree_sur_la_revue(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch, seeded: int
) -> None:
    monkeypatch.setattr(
        "press_digest.ai.pipeline._call_llm",
        lambda *args, **kwargs: _digest(1),
    )

    fenetre = _passe(24, 5)
    bilan = run_analysis(
        target_engine=in_memory_engine,
        app_settings=app_settings,
        window_start=fenetre[0],
        window_end=fenetre[1],
    )
    revue_id = bilan.revue_id
    assert revue_id is not None
    assert bilan.lots_ok == 1 and bilan.non_analyses == 0

    with Session(in_memory_engine) as session:
        revue = session.get(RevuePresse, revue_id)
        assert revue is not None
        assert revue.coverage_from == fenetre[0]
        assert revue.coverage_to == fenetre[1]


def test_une_seconde_passe_elargit_la_periode_sans_la_reecrire(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch, seeded: int
) -> None:
    monkeypatch.setattr(
        "press_digest.ai.pipeline._call_llm",
        lambda *args, **kwargs: _digest(2),
    )
    premiere = _passe(24, 5)
    run_analysis(
        target_engine=in_memory_engine,
        app_settings=app_settings,
        window_start=premiere[0],
        window_end=premiere[1],
    )
    with Session(in_memory_engine) as session:
        _add_article(session, seeded, "second")

    seconde = _passe(72, 10)
    run_analysis(
        target_engine=in_memory_engine,
        app_settings=app_settings,
        window_start=seconde[0],
        window_end=seconde[1],
    )

    with Session(in_memory_engine) as session:
        revues = session.exec(select(RevuePresse)).all()
        assert len(revues) == 1
        revue = revues[0]
        assert revue.coverage_from == seconde[0]
        assert revue.coverage_to == seconde[1]


def test_a_defaut_la_fenetre_est_celle_des_articles_retenus(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch, seeded: int
) -> None:
    """Sans fenêtre de collecte, l'édition annonce la période des articles qu'elle analyse."""
    monkeypatch.setattr(
        "press_digest.ai.pipeline._call_llm",
        lambda *args, **kwargs: _digest(1),
    )
    rattrape = datetime.now(UTC) - timedelta(days=5)
    with Session(in_memory_engine) as session:
        _add_article(session, seeded, "rattrape", collecte=rattrape)

    bilan = run_analysis(target_engine=in_memory_engine, app_settings=app_settings)
    revue_id = bilan.revue_id
    assert revue_id is not None

    with Session(in_memory_engine) as session:
        revue = session.get(RevuePresse, revue_id)
        assert revue is not None
        # Pas la règle 24 h du profil : les 5 jours attendus dans la base doivent se voir
        assert revue.coverage_from == rattrape
        assert revue.coverage_to and revue.coverage_to >= datetime.now(UTC) - timedelta(minutes=1)
