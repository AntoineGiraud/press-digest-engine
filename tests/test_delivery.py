import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings
from press_digest.db.models import (
    STATUT_ERREUR,
    STATUT_NON_CLASSE,
    RawArticle,
    RevuePresse,
    RevueSujet,
    Source,
    Sujet,
    Thematique,
)
from press_digest.db.seed import seed_from_profile
from press_digest.report.render import archive_revue_html, render_revue_html
from press_digest.report.summary import coverage_summary

WINDOW_START = datetime(2026, 12, 11, 6, 45, tzinfo=UTC)
WINDOW_END = datetime(2026, 12, 12, 6, 45, tzinfo=UTC)
EDITION_DATE = date(2026, 12, 12)


def flat(html: str) -> str:
    """HTML sans blancs multiples : le template rend des sauts de ligne dans le texte."""
    return re.sub(r"\s+", " ", html)


def _make_revue(
    session: Session,
    *,
    window: tuple[datetime, datetime] | None,
    in_window: int = 2,
    outside: int = 3,
) -> int:
    """Un sujet rattaché à la revue, `in_window` articles dans la fenêtre, `outside` avant."""
    theme = session.exec(select(Thematique)).first()
    source = session.exec(select(Source)).first()
    assert theme is not None and source is not None
    assert theme.id is not None and source.id is not None

    sujet = Sujet(
        thematique_id=theme.id,
        titre_synthese="Sujet de test",
        resume="Résumé de test.",
        priorite=1,
    )
    revue = RevuePresse(
        date_edition=EDITION_DATE,
        type_edition="quotidienne",
        coverage_from=window[0] if window else None,
        coverage_to=window[1] if window else None,
    )
    session.add_all([sujet, revue])
    session.flush()
    assert revue.id is not None and sujet.id is not None

    middle = window[0] + (window[1] - window[0]) / 2 if window else datetime.now(UTC)
    for i in range(in_window):
        session.add(
            RawArticle(
                source_id=source.id,
                sujet_id=sujet.id,
                url=f"https://example.org/dedans-{i}",
                titre=f"Article dedans {i}",
                date_publication=middle,
                date_collecte=middle,
                statut_traitement="filtre" if i == 0 else "brut",
            )
        )
    old = datetime.now(UTC) - timedelta(days=30)
    for i in range(outside):
        session.add(
            RawArticle(
                source_id=source.id,
                url=f"https://example.org/dehors-{i}",
                titre=f"Article dehors {i}",
                date_publication=old,
                date_collecte=old,
                statut_traitement="filtre",
            )
        )
    session.add(RevueSujet(revue_id=revue.id, sujet_id=sujet.id))
    session.commit()
    return revue.id


def test_la_periode_couverte_n_est_dite_qu_en_ligne_de_synthese(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        revue_id = _make_revue(session, window=(WINDOW_START, WINDOW_END))

    _, html = render_revue_html(
        revue_id=revue_id, target_engine=in_memory_engine, app_settings=app_settings
    )
    text = flat(html)

    assert "Synthèse 24 h (du 11 au 12 déc. 2026) :" in text
    assert "Édition du 12 déc. 2026" in text
    # Plus rien ne répète la plage : ni ligne « Couvre … », ni détail repliable
    assert "Couvre" not in text
    assert "Détails de collecte" not in text
    assert "11/12/2026" not in text


def test_stats_bornees_sur_la_periode_couverte(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        revue_id = _make_revue(session, window=(WINDOW_START, WINDOW_END), in_window=2, outside=3)

    _, html = render_revue_html(
        revue_id=revue_id, target_engine=in_memory_engine, app_settings=app_settings
    )
    text = flat(html)

    assert "Synthèse 24 h (du 11 au 12 déc. 2026) :" in text
    assert "2 articles scannés" in text
    assert "1 retenus" in text
    # Les 3 articles collectés hors fenêtre restent hors décompte
    assert "5 articles scannés" not in text


def test_repli_sur_toute_la_base_sans_periode(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        revue_id = _make_revue(session, window=None, in_window=2, outside=3)

    _, html = render_revue_html(
        revue_id=revue_id, target_engine=in_memory_engine, app_settings=app_settings
    )
    text = flat(html)

    assert "Synthèse (depuis l'origine de la veille) :" in text
    assert "5 articles scannés" in text
    assert "Couvre du" not in text


def test_coverage_resume_pour_la_sortie_cli(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        revue_id = _make_revue(session, window=(WINDOW_START, WINDOW_END))

    assert (
        coverage_summary(revue_id, target_engine=in_memory_engine, app_settings=app_settings)
        == "couvre du 11 au 12 déc. 2026 — fenêtre 24 h"
    )


def test_archive_ecrit_dans_le_profil_actif(
    in_memory_engine: Engine, app_settings: Settings, tmp_path: Path
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        revue_id = _make_revue(session, window=(WINDOW_START, WINDOW_END))

    profile = Settings(_env_file=None, profile_dir=tmp_path, database_url="sqlite://")
    path = archive_revue_html(
        revue_id, "<html></html>", target_engine=in_memory_engine, app_settings=profile
    )

    assert path == tmp_path / "data" / "revues-presse" / "2026-12-12_quotidienne.html"
    assert path.read_text(encoding="utf-8") == "<html></html>"


def _statuts_darticles(session: Session, **par_url: str) -> None:
    for url, statut in par_url.items():
        article = session.exec(select(RawArticle).where(RawArticle.url == url)).first()
        assert article is not None
        article.statut_traitement = statut
        session.add(article)
    session.commit()


def test_le_rapport_signale_les_articles_non_analyses(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    """Un lot perdu ne doit pas rester invisible derriere un « Couvre du … au … » rassurant."""
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        revue_id = _make_revue(session, window=(WINDOW_START, WINDOW_END), in_window=3)
        _statuts_darticles(
            session,
            **{
                "https://example.org/dedans-0": STATUT_ERREUR,
                "https://example.org/dedans-1": STATUT_NON_CLASSE,
            },
        )

    _, html = render_revue_html(
        revue_id=revue_id, target_engine=in_memory_engine, app_settings=app_settings
    )
    text = flat(html)

    assert "2 article(s) de la période n'ont pas été analysés" in text
    assert "press-digest analyze --rejouer-erreurs" in text
    assert "press-digest analyze --rejouer-non-classes" in text
    # L'alerte ne tombe jamais dans un repli : seuls les <details> des listes d'articles plient
    assert "Détails de collecte" not in text


def test_aucune_alerte_quand_tout_a_ete_analyse(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    with Session(in_memory_engine) as session:
        revue_id = _make_revue(session, window=(WINDOW_START, WINDOW_END), in_window=1)

    _, html = render_revue_html(
        revue_id=revue_id, target_engine=in_memory_engine, app_settings=app_settings
    )

    assert "n'ont pas été analysés" not in flat(html)
