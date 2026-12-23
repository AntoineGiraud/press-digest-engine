"""Variante navigateur autonome : payload, archives et sécurité du JSON embarqué."""

import json
import re

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings
from press_digest.db.models import OpportuniteCom, RawArticle, RevuePresse
from press_digest.db.seed import seed_from_profile
from press_digest.report.context import contexte_periode, payload_navigateur
from press_digest.report.render import (
    chemin_de_l_archive,
    chemin_de_l_archive_navigateur,
    render_periode_documents,
)
from test_report_rubriques import PERIODE, _ids_de_base, _sujet


@pytest.fixture
def base(in_memory_engine: Engine, app_settings: Settings) -> Engine:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    return in_memory_engine


def test_le_payload_normalise_les_sujets_et_les_references(
    base: Engine, app_settings: Settings
) -> None:
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        sujet = _sujet(session, theme_id, source_id, "Sujet normalisé", "actu")
        assert sujet.id is not None
        session.add(
            OpportuniteCom(
                sujet_id=sujet.id,
                format_recommande="post_linkedin",
                angle_editorial="Angle",
                message_principal="Message",
                degre_urgence="Fond",
            )
        )
        session.commit()
        contexte = contexte_periode(session, app_settings.load_profile_config(), PERIODE)
        payload = payload_navigateur(contexte)

    assert len(payload["subjects"]) == 1
    subject = payload["subjects"][0]
    assert subject["title"] == "Sujet normalisé"
    assert subject["section_id"].startswith("theme-")
    assert payload["front_page"][0]["subject_id"] == sujet.id
    assert payload["opportunities"][0]["subject_id"] == sujet.id
    assert "sujet_titre" not in payload["opportunities"][0]
    json.dumps(payload)


def test_les_deux_archives_sont_separees(base: Engine, app_settings: Settings) -> None:
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        _sujet(session, theme_id, source_id, "Sujet des archives", "actu")

    _, email_html, navigateur_html = render_periode_documents(
        PERIODE, target_engine=base, app_settings=app_settings
    )
    email_path = chemin_de_l_archive(PERIODE, app_settings=app_settings)
    navigateur_path = chemin_de_l_archive_navigateur(PERIODE, app_settings=app_settings)

    assert email_path.read_text(encoding="utf-8") == email_html
    assert navigateur_path.read_text(encoding="utf-8") == navigateur_html
    assert email_path != navigateur_path
    assert 'class="sujet-card"' in email_html
    assert 'id="sujet-' not in navigateur_html
    assert 'id="digest-data"' in navigateur_html
    assert "data-copy-text" not in navigateur_html
    assert "const searchText = new Map" in navigateur_html
    assert "card.hidden = !show" in navigateur_html
    assert "<script src=" not in navigateur_html
    assert "<link " not in navigateur_html

    with Session(base) as session:
        revue = session.exec(select(RevuePresse)).one()
    assert revue.chemin_fichier == email_path.relative_to(app_settings.profile_dir).as_posix()


def test_le_json_embarque_echappe_et_conserve_les_donnees(
    base: Engine, app_settings: Settings
) -> None:
    titre = '</script><script>alert("x")</script> "guillemets" é'
    url = "https://example.org/article?a=1&b=2"
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        sujet = _sujet(session, theme_id, source_id, titre, "actu")
        article = session.exec(select(RawArticle).where(RawArticle.sujet_id == sujet.id)).one()
        article.url = url
        session.add(article)
        session.commit()
        sujet_id = sujet.id

    _, _, html = render_periode_documents(PERIODE, target_engine=base, app_settings=app_settings)
    match = re.search(
        r'<script type="application/json" id="digest-data">(.*?)</script>', html, re.S
    )
    assert match is not None
    encoded = match.group(1)
    assert "</script>" not in encoded
    assert "\\u003c" in encoded.lower()
    payload = json.loads(encoded)
    subject = next(item for item in payload["subjects"] if item["id"] == sujet_id)
    assert subject["title"] == titre
    assert subject["sources"][0]["articles"][0]["url"] == url
