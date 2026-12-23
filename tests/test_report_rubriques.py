"""Les rubriques imposées par le cahier des charges : à la une, études, veille associative.

Une étude ou une prise de position associative quitte sa rubrique thématique : elle ne doit pas
se raconter deux fois dans l'édition.
"""

import json
import re
from datetime import UTC, date, datetime

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings
from press_digest.db.models import RawArticle, Source, Sujet, Thematique
from press_digest.db.seed import seed_from_profile
from press_digest.period import Periode
from press_digest.report.render import render_periode_html

PERIODE = Periode.entre_dates(date(2026, 12, 1), date(2026, 12, 7), "Europe/Paris")
DEDANS = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def flat(html: str) -> str:
    return re.sub(r"\s+", " ", html)


def payload_de(html: str) -> dict:
    """Extrait le payload JSON embarqué dans le HTML navigateur."""
    match = re.search(
        r'<script type="application/json" id="digest-data">(.*?)</script>', html, re.S
    )
    assert match is not None
    return json.loads(match.group(1))


@pytest.fixture
def base(in_memory_engine: Engine, app_settings: Settings) -> Engine:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    return in_memory_engine


def _sujet(
    session: Session,
    theme_id: int,
    source_id: int,
    titre: str,
    rubrique: str,
    priorite: int = 1,
) -> Sujet:
    """Un sujet porté par un article de la période, sinon le récap ne le retient pas."""
    sujet = Sujet(
        thematique_id=theme_id,
        titre_synthese=titre,
        resume=f"Résumé {titre}.",
        priorite=priorite,
        type_rubrique=rubrique,
        justification_priorite="Publication institutionnelle.",
    )
    session.add(sujet)
    session.commit()
    assert sujet.id is not None
    session.add(
        RawArticle(
            source_id=source_id,
            sujet_id=sujet.id,
            url=f"https://e.org/{sujet.id}",
            titre=f"Article {titre}",
            date_publication=DEDANS,
            date_collecte=DEDANS,
            statut_traitement="filtre",
        )
    )
    session.commit()
    return sujet


def _ids_de_base(session: Session) -> tuple[int, int]:
    theme = session.exec(select(Thematique)).first()
    source = session.exec(select(Source)).first()
    assert theme is not None and source is not None
    assert theme.id is not None and source.id is not None
    return theme.id, source.id


def test_etudes_et_veille_quittent_leurs_rubriques_thematiques(
    base: Engine, app_settings: Settings
) -> None:
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        etude = _sujet(session, theme_id, source_id, "Enquete INSEE", "etude").id
        associatif = _sujet(session, theme_id, source_id, "Communique UNAF", "veille_ecosysteme").id
        actu = _sujet(session, theme_id, source_id, "Vote a l assemblee", "actu").id

    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    payload = payload_de(html)
    subjects = {subject["id"]: subject for subject in payload["subjects"]}

    assert subjects[etude]["section_id"] == "etudes"
    assert subjects[associatif]["section_id"] == "veille"
    assert subjects[actu]["section_id"].startswith("theme-")
    # Un sujet, une fiche : chaque identifiant n'appartient qu'à une section.
    for sujet_id in (etude, associatif, actu):
        assert sum(sujet_id in section["subject_ids"] for section in payload["sections"]) == 1


def test_les_deux_rubriques_se_disent_meme_vides(base: Engine, app_settings: Settings) -> None:
    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    texte = flat(html)

    assert "Aucune étude nouvelle publiée sur la période." in texte
    assert "Aucune prise de position associative nouvelle sur la période." in texte


def test_la_une_liste_les_infos_prioritaires_sans_depasser_le_plafond(
    base: Engine, app_settings: Settings
) -> None:
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        for n in range(1, 7):
            _sujet(session, theme_id, source_id, f"Sujet P1 {n}", "actu", priorite=1)
        fond = _sujet(session, theme_id, source_id, "Sujet P3", "actu", priorite=3).id

    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    payload = payload_de(html)

    plafond = app_settings.load_profile_config().edition.a_la_une_max
    front_page_ids = [entry["subject_id"] for entry in payload["front_page"]]
    assert len(front_page_ids) == plafond
    assert fond not in front_page_ids
    assert fond in {subject["id"] for subject in payload["subjects"]}
