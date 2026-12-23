"""Variante navigateur autonome : payload, archives et sécurité du JSON embarqué."""

import json
import re
from datetime import UTC, datetime

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings
from press_digest.db.models import OpportuniteCom, RawArticle, RevuePresse, Source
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


def test_le_payload_signale_les_echos_et_groupe_les_sources_precedentes(
    base: Engine, app_settings: Settings
) -> None:
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        echo = _sujet(session, theme_id, source_id, "Sujet écho", "actu")
        nouveau = _sujet(session, theme_id, source_id, "Sujet neuf", "actu")
        assert echo.id is not None and nouveau.id is not None
        source = session.get(Source, source_id)
        assert source is not None
        source_name = source.nom
        archive = Source(
            nom="Archive",
            categorie="presse",
            methode_collecte="rss",
            url_flux="https://archive.example.org/flux",
        )
        session.add(archive)
        session.commit()
        assert archive.id is not None
        for source_id_precedent, url, titre, quand in (
            (
                source_id,
                "https://e.org/echo-ancien-1",
                "Ancien 1",
                datetime(2026, 11, 1, tzinfo=UTC),
            ),
            (
                archive.id,
                "https://e.org/echo-ancien-2",
                "Ancien 2",
                datetime(2026, 11, 2, tzinfo=UTC),
            ),
            (
                source_id,
                "https://e.org/echo-ancien-3",
                "Ancien 3",
                datetime(2026, 10, 1, tzinfo=UTC),
            ),
        ):
            session.add(
                RawArticle(
                    source_id=source_id_precedent,
                    sujet_id=echo.id,
                    url=url,
                    titre=titre,
                    date_publication=quand,
                    date_collecte=quand,
                    statut_traitement="filtre",
                )
            )
        session.commit()
        config = app_settings.load_profile_config()
        contexte = contexte_periode(session, config, PERIODE)
        payload = payload_navigateur(contexte)
        config.edition.a_la_une_max = 1
        contexte_une = contexte_periode(session, config, PERIODE)
        payload_une = payload_navigateur(contexte_une)

    subjects = {item["id"]: item for item in payload["subjects"]}
    assert [entry["subject_id"] for entry in payload["front_page"]] == [nouveau.id, echo.id]
    assert [entry["subject_id"] for entry in payload_une["front_page"]] == [nouveau.id]
    assert subjects[echo.id]["is_echo"] is True
    previous_by_name = {
        source["name"]: source["articles"] for source in subjects[echo.id]["previous_sources"]
    }
    assert set(previous_by_name) == {source_name, archive.nom}
    assert [article["titre"] for article in previous_by_name[source_name]] == [
        "Ancien 1",
        "Ancien 3",
    ]
    assert previous_by_name[archive.nom][0]["date"] == "02/11"
    assert subjects[nouveau.id]["is_echo"] is False
    assert subjects[nouveau.id]["previous_sources"] == []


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
    assert '<body class="compact-mode"' in navigateur_html
    assert "Tout déplier" in navigateur_html
    assert 'id="opportunites"' not in navigateur_html
    assert "opportunities-list" not in navigateur_html
    assert "const oppsBySubject = new Map()" in navigateur_html
    assert ".une-item.is-echo a" in navigateur_html
    assert 'une-item${subject.is_echo ? " is-echo" : ""}' in navigateur_html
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


def test_le_navigateur_expose_les_macros_et_les_filtres_nouveaute(
    base: Engine, app_settings: Settings
) -> None:
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        _sujet(session, theme_id, source_id, "Sujet avec macros", "actu")

    _, email_html, html = render_periode_documents(
        PERIODE, target_engine=base, app_settings=app_settings
    )

    assert 'data-filter-echo="true"' in html
    assert 'data-filter-opportunities="true"' in html
    assert html.count('aria-pressed="false"') == 2
    assert "hideEchoes: false" in html
    assert "opportunitiesOnly: false" in html
    assert "function noveltyAllows(el)" in html
    assert "noveltyAllows(card)" in html
    assert "noveltyAllows(li)" in html
    assert "card.dataset.echo = String(subject.is_echo);" in html
    assert "card.dataset.opportunities = String(opps.length > 0);" in html
    assert "item.dataset.echo = String(subject.is_echo);" in html
    assert "item.dataset.opportunities = String(opps.length > 0);" in html
    assert "subject.sources.reduce" in html
    assert 'class="section-count"' in html
    assert "sectionSummaries.forEach" in html
    assert html.count("cleanTitle(subject.title)") == 2
    assert r'title.replace(/^P[1-4]\s*[—–-]\s*/i, "")' in html
    assert "data-filter-echo" not in email_html
    assert "data-filter-opportunities" not in email_html


def test_le_payload_conserve_le_titre_source_avant_nettoyage_au_rendu(
    base: Engine, app_settings: Settings
) -> None:
    titre = "P3 — Brixhub : actualité"
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        _sujet(session, theme_id, source_id, titre, "actu")
        contexte = contexte_periode(session, app_settings.load_profile_config(), PERIODE)
        payload = payload_navigateur(contexte)

    assert payload["subjects"][0]["title"] == titre
    _, _, html = render_periode_documents(PERIODE, target_engine=base, app_settings=app_settings)
    assert "cleanTitle(subject.title)" in html


def test_la_une_affiche_le_nombre_d_articles_ou_la_source_unique(
    base: Engine, app_settings: Settings
) -> None:
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        multiple = _sujet(session, theme_id, source_id, "Sujet multiple", "actu", priorite=1)
        unique = _sujet(session, theme_id, source_id, "Sujet unique", "actu", priorite=2)
        assert multiple.id is not None and unique.id is not None
        multiple_id = multiple.id
        unique_id = unique.id
        source = session.get(Source, source_id)
        assert source is not None
        source_name = source.nom
        for index in range(2):
            session.add(
                RawArticle(
                    source_id=source_id,
                    sujet_id=multiple_id,
                    url=f"https://e.org/multiple-{index}",
                    titre=f"Article multiple {index}",
                    date_publication=datetime(2026, 12, 3, 12, tzinfo=UTC),
                    date_collecte=datetime(2026, 12, 3, 12, tzinfo=UTC),
                    statut_traitement="filtre",
                )
            )
        session.commit()
        contexte = contexte_periode(session, app_settings.load_profile_config(), PERIODE)
        payload = payload_navigateur(contexte)

    entries = {entry["subject_id"]: entry for entry in payload["front_page"]}
    assert entries[multiple_id]["article_count"] == 3
    assert entries[unique_id]["article_count"] == 1

    _, email_html, navigateur_html = render_periode_documents(
        PERIODE, target_engine=base, app_settings=app_settings
    )
    email_flat = re.sub(r"\s+", " ", email_html)
    assert "— 3 articles, 03/12" in email_flat
    assert f"— {source_name}, 03/12" in email_flat
    assert "entry.article_count > 1" in navigateur_html
    assert "const sourceLabel" in navigateur_html


def test_opportunites_sont_selectionnees_et_libellees(base: Engine, app_settings: Settings) -> None:
    with Session(base) as session:
        theme_id, source_id = _ids_de_base(session)
        sujet = _sujet(session, theme_id, source_id, "Sujet opportunités", "actu")
        assert sujet.id is not None
        entries = [
            ("communique", "Angle fond", "Fond", "exclure fond"),
            ("communique", "Même angle", "Immédiat", "ancien doublon"),
            ("format_inconnu", "Angle semaine", "Cette semaine", "semaine"),
            ("communique", " même   angle ", "Immédiat", "récent"),
            ("post_reseaux", "Autre fond", "Fond", "exclure autre fond"),
            ("post_reseaux", "Autre urgent", "Immédiat", "urgent"),
        ]
        for format_name, angle, urgency, message in entries:
            session.add(
                OpportuniteCom(
                    sujet_id=sujet.id,
                    format_recommande=format_name,
                    angle_editorial=angle,
                    message_principal=message,
                    degre_urgence=urgency,
                )
            )
        session.commit()
        contexte = contexte_periode(session, app_settings.load_profile_config(), PERIODE)
        payload = payload_navigateur(contexte)

    opportunities = payload["opportunities"]
    assert [entry["message"] for entry in opportunities] == ["urgent", "récent", "semaine"]
    assert [entry["format_label"] for entry in opportunities] == [
        "Publication réseaux sociaux",
        "Communiqué de presse",
        "Format inconnu",
    ]

    _, email_html, navigateur_html = render_periode_documents(
        PERIODE, target_engine=base, app_settings=app_settings
    )
    assert email_html.count('class="opp-card"') == 3
    assert "Publication réseaux sociaux" in email_html
    assert "Communiqué de presse" in email_html
    assert "Format inconnu" in email_html
    assert "entry.format_label" in navigateur_html
