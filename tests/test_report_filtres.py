"""Attributs de filtrage du rapport : ce que le JS du gabarit doit lire dans le HTML.

Le repli par carte et le filtre de rubrique se décident côté navigateur ; le test verrouille la
part du moteur, exposer la thématique, la rubrique et la priorité de ce qui se filtre.
"""

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session

from press_digest.config import Settings
from press_digest.db.models import OpportuniteCom, Thematique
from press_digest.db.seed import seed_from_profile
from press_digest.report.render import render_periode_html

# Fabriques du test des rubriques : même base, mêmes sujets
from test_report_rubriques import PERIODE, _ids_de_base, _sujet, payload_de


@pytest.fixture
def base(in_memory_engine: Engine, app_settings: Settings) -> Engine:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    return in_memory_engine


def _edition(base: Engine, app_settings: Settings) -> str:
    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    return html


def _une_de_chaque_rubrique(session: Session) -> dict[str, int]:
    """Un sujet par rubrique, plus une opportunité de communication rattachée à l'actualité."""
    theme_id, source_id = _ids_de_base(session)

    def _sujet_de(rubrique: str, titre: str) -> int:
        sujet = _sujet(session, theme_id, source_id, titre, rubrique)
        assert sujet.id is not None
        return sujet.id

    ids = {
        "actu": _sujet_de("actu", "Vote a l assemblee"),
        "etude": _sujet_de("etude", "Enquete INSEE"),
        "veille": _sujet_de("veille_ecosysteme", "Communique UNAF"),
    }
    session.add(
        OpportuniteCom(
            sujet_id=ids["actu"],
            format_recommande="post_linkedin",
            angle_editorial="Angle de test.",
            message_principal="Message de test.",
            degre_urgence="Cette semaine",
        )
    )
    session.commit()
    return ids


def _libelle(session: Session) -> str:
    theme_id, _ = _ids_de_base(session)
    theme = session.get(Thematique, theme_id)
    assert theme is not None
    return theme.libelle


def test_chaque_carte_de_sujet_porte_sa_theme_et_sa_rubrique(
    base: Engine,
    app_settings: Settings,
) -> None:
    with Session(base) as session:
        ids = _une_de_chaque_rubrique(session)
        libelle = _libelle(session)

    html = _edition(base, app_settings)
    payload = payload_de(html)
    subjects = {subject["id"]: subject for subject in payload["subjects"]}

    for key, section in (("actu", "theme"), ("etude", "etudes"), ("veille", "veille")):
        subject = subjects[ids[key]]
        assert subject["theme"] == libelle
        if section == "theme":
            assert subject["section_id"].startswith("theme-")
        else:
            assert subject["section_id"] == section
    assert "card.dataset.theme = subject.theme;" in html
    assert "card.dataset.section = section;" in html


def test_une_opportunite_herite_de_la_theme_de_son_sujet(
    base: Engine,
    app_settings: Settings,
) -> None:
    with Session(base) as session:
        ids = _une_de_chaque_rubrique(session)
        libelle = _libelle(session)

    html = _edition(base, app_settings)
    payload = payload_de(html)
    opportunity = next(
        entry for entry in payload["opportunities"] if entry["subject_id"] == ids["actu"]
    )

    assert opportunity["theme"] == libelle


def test_la_une_aligne_ses_entrees_sur_celles_du_theme(
    base: Engine,
    app_settings: Settings,
) -> None:
    with Session(base) as session:
        ids = _une_de_chaque_rubrique(session)
        libelle = _libelle(session)

    html = _edition(base, app_settings)
    payload = payload_de(html)
    entry = next(entry for entry in payload["front_page"] if entry["subject_id"] == ids["actu"])

    assert entry["theme"] == libelle
    assert "item.dataset.theme = entry.theme;" in html
    assert 'item.dataset.section = "une";' in html
    assert "item.dataset.prio = subject.priority;" in html
    assert "el.dataset.prio === state.prio" in html
    assert "prioAllows(li) && scopeAllows(li)" in html


def test_l_acces_rapide_filtre_au_lieu_de_naviguer(
    base: Engine,
    app_settings: Settings,
) -> None:
    with Session(base) as session:
        _une_de_chaque_rubrique(session)
        libelle = _libelle(session)

    texte = _edition(base, app_settings)

    assert f'data-filter-theme="{libelle}"' in texte
    for section in ("etudes", "veille"):
        assert f'data-filter-section="{section}"' in texte
    # Plus de lien d'ancre dans la barre d'accès rapide : elle filtre, elle ne déplace plus la page
    assert 'href="#theme-' not in texte
    assert 'href="#opportunites"' not in texte


def test_chaque_bloc_se_declare_au_filtre(
    base: Engine,
    app_settings: Settings,
) -> None:
    with Session(base) as session:
        _une_de_chaque_rubrique(session)

    texte = _edition(base, app_settings)

    for bloc in ("une", "theme", "rubrique"):
        assert f'data-block="{bloc}"' in texte


def test_le_script_declare_le_compteur_depuis_le_debut(
    base: Engine,
    app_settings: Settings,
) -> None:
    # Un `filterCount` jamais déclaré levait une ReferenceError au premier clic sur une pastille P1
    texte = _edition(base, app_settings)

    assert 'const filterCount = document.getElementById("filter-count")' in texte
    assert 'data-filter-prio="all"' in texte
    # Le repli par carte se joue sur ces deux classes, sinon « Vue compacte » reste tout ou rien
    assert ".sujet-card:not(.is-open) .sujet-detail" in texte
    assert ".sujet-card.is-closed .sujet-detail" in texte
