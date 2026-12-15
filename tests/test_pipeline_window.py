import re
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


def _titre_article(prompt: str) -> str:
    match = re.search(r"Titre : Article (\S+)", prompt)
    assert match is not None
    return match.group(1)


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
    session: Session,
    source_id: int,
    marker: str,
    collecte: datetime | None = None,
    publie: datetime | None = None,
) -> None:
    session.add(
        RawArticle(
            source_id=source_id,
            url=f"https://example.org/{marker}",
            titre=f"Article {marker}",
            date_publication=publie or datetime.now(UTC),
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


def test_le_prompt_donne_le_media_le_lien_et_le_texte_long(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch, seeded: int
) -> None:
    """Sans média ni lien dans le prompt, le modèle ne peut pas citer la source primaire."""
    vus: list[str] = []
    monkeypatch.setattr(
        "press_digest.ai.pipeline._call_llm",
        lambda *args, **kwargs: (vus.append(args[2]), _digest(1))[1],
    )
    with Session(in_memory_engine) as session:
        source = session.exec(select(Source)).first()
        assert source is not None
        long = RawArticle(
            source_id=seeded,
            url="https://example.org/long",
            titre="Etude longue",
            extrait_public="x" * 3000,
            date_publication=datetime.now(UTC),
        )
        session.add(long)
        session.commit()
        nom_source = source.nom

    run_analysis(target_engine=in_memory_engine, app_settings=app_settings)

    prompt = vus[0]
    assert nom_source in prompt
    assert "https://example.org/long" in prompt
    assert "x" * 3000 in prompt  # plus tronqué à 800 signes


def test_les_lots_suivent_la_chronologie_des_parutions(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch, seeded: int
) -> None:
    """Des reprises d'un même événement doivent se retrouver dans le même appel au modèle."""
    vus: list[str] = []
    monkeypatch.setattr(
        "press_digest.ai.pipeline._call_llm",
        lambda *args, **kwargs: (vus.append(args[2]), _digest(1))[1],
    )
    with Session(in_memory_engine) as session:
        for n in (3, 2, 1):
            _add_article(session, seeded, f"j{n}", publie=datetime.now(UTC) - timedelta(days=n))

    run_analysis(target_engine=in_memory_engine, app_settings=app_settings, batch_size=1)

    # Un lot par article : les prompts suivent les parutions, de la plus fraîche à la plus ancienne
    assert [_titre_article(p) for p in vus] == ["premier", "j1", "j2", "j3"]


def test_un_rattrapage_ancien_ne_se_glisse_pas_dans_une_edition_de_24h(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch, seeded: int
) -> None:
    """§ 4.B du cahier : un article paru avant la fenêtre n'est pas une actualité du jour."""
    vus: list[str] = []
    monkeypatch.setattr(
        "press_digest.ai.pipeline._call_llm",
        lambda *args, **kwargs: (vus.append(args[2]), _digest(1))[1],
    )
    with Session(in_memory_engine) as session:
        _add_article(
            session,
            seeded,
            "avant-hier",
            publie=datetime.now(UTC) - timedelta(days=2),
        )

    fenetre = _passe(24, 5)
    bilan = run_analysis(
        target_engine=in_memory_engine,
        app_settings=app_settings,
        window_start=fenetre[0],
        window_end=fenetre[1],
    )

    assert bilan.hors_fenetre == 1
    assert "avant-hier" not in vus[0]
    with Session(in_memory_engine) as session:
        vieux = session.exec(select(RawArticle)).all()
        assert [a.statut_traitement for a in vieux if a.url.endswith("avant-hier")] == ["brut"]


def test_un_plafond_garde_les_parutions_les_plus_recentes(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch, seeded: int
) -> None:
    """`--max-articles` est un plafond de volume : il doit couper les vieilles parutions."""
    vus: list[int] = []
    monkeypatch.setattr("press_digest.ai.pipeline._call_llm", lambda *a, **k: _digest(vus[0]))

    with Session(in_memory_engine) as session:
        # L'article du fixture `seeded` est daté d'aujourd'hui : on le recule pour que seul
        # `recent` reste la parution la plus fraîche.
        a_reculer = session.exec(select(RawArticle)).first()
        assert a_reculer is not None
        a_reculer.date_publication = datetime.now(UTC) - timedelta(days=2)
        session.add(a_reculer)
        _add_article(session, seeded, "vieux", publie=datetime.now(UTC) - timedelta(days=3))
        recent = RawArticle(
            source_id=seeded,
            url="https://example.org/recent",
            titre="Article recent",
            date_publication=datetime.now(UTC),
            date_collecte=datetime.now(UTC),
        )
        session.add(recent)
        session.commit()
        assert recent.id is not None
        vus.append(recent.id)  # le plafond ne doit sélectionner que celui-ci

    run_analysis(target_engine=in_memory_engine, app_settings=app_settings, max_articles=1)

    with Session(in_memory_engine) as session:
        par_url = {a.url: a.statut_traitement for a in session.exec(select(RawArticle)).all()}
    assert par_url["https://example.org/recent"] == "filtre"
    assert par_url["https://example.org/vieux"] == "brut"
    assert par_url["https://example.org/premier"] == "brut"
