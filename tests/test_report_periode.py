"""Le récap de période : ce qui est arrivé entre deux dates, recomposé sans LLM et sans écriture."""

import re
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select
from typer.testing import CliRunner

from press_digest.cli import app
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
from press_digest.period import Periode
from press_digest.report.dates import fr_intervalle, nom_fichier_periode
from press_digest.report.render import (
    archive_periode_html,
    render_periode_html,
    render_revue_html,
)
from press_digest.report.summary import periode_summary

# 7 jours calendaires du fuseau de l'édition, bornes incluses
PERIODE = Periode.entre_dates(date(2026, 12, 1), date(2026, 12, 7), "Europe/Paris")
DEDANS = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
DEHORS = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def flat(html: str) -> str:
    return re.sub(r"\s+", " ", html)


@pytest.fixture
def base(in_memory_engine: Engine, app_settings: Settings) -> Engine:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    return in_memory_engine


def _identifiants(session: Session) -> tuple[int, int]:
    theme = session.exec(select(Thematique)).first()
    source = session.exec(select(Source)).first()
    assert theme is not None and source is not None
    assert theme.id is not None and source.id is not None
    return theme.id, source.id


def _sujet(session: Session, theme_id: int, titre: str, priorite: int = 1) -> Sujet:
    sujet = Sujet(
        thematique_id=theme_id, titre_synthese=titre, resume=f"Résumé {titre}.", priorite=priorite
    )
    session.add(sujet)
    session.commit()
    assert sujet.id is not None
    return sujet


def _article(
    session: Session,
    source_id: int,
    url: str,
    quand: datetime,
    *,
    sujet: Sujet | None = None,
    statut: str = "filtre",
) -> None:
    session.add(
        RawArticle(
            source_id=source_id,
            sujet_id=sujet.id if sujet else None,
            url=url,
            titre=f"Article {url.rsplit('/', 1)[-1]}",
            date_publication=quand,
            date_collecte=quand,
            statut_traitement=statut,
        )
    )
    session.commit()


def test_cartes_listent_seulement_les_articles_arrives_dans_la_plage(
    base: Engine, app_settings: Settings
) -> None:
    """Un sujet suivi depuis un mois ne doit pas ressortir ses articles d'avant."""
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        sujet = _sujet(session, theme_id, "Sujet suivi")
        for i in range(2):
            _article(session, source_id, f"https://e.org/dedans-{i}", DEDANS, sujet=sujet)
        for i in range(3):
            _article(session, source_id, f"https://e.org/dehors-{i}", DEHORS, sujet=sujet)

    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    texte = flat(html)

    assert "Article dedans-0" in texte and "Article dedans-1" in texte
    assert "Article dehors-" not in texte


def test_suit_un_sujet_jamais_publie_mais_porte_par_un_article_de_la_plage(
    base: Engine, app_settings: Settings
) -> None:
    """Le récap part des articles arrivés, pas des liens déjà publiés dans une édition."""
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        jamais_publie = _sujet(session, theme_id, "Sujet sans revue")
        _article(session, source_id, "https://e.org/nouveau", DEDANS, sujet=jamais_publie)
        hors_sol = _sujet(session, theme_id, "Sujet hors plage")
        _article(session, source_id, "https://e.org/ancien", DEHORS, sujet=hors_sol)
        revue = RevuePresse(date_edition=date(2026, 12, 3))
        session.add(revue)
        session.flush()
        assert revue.id is not None
        assert hors_sol.id is not None
        session.add(RevueSujet(revue_id=revue.id, sujet_id=hors_sol.id))
        session.commit()

    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    texte = flat(html)

    assert "Sujet sans revue" in texte
    assert "Sujet hors plage" not in texte


def test_len_tete_annonce_la_plage_en_jours(base: Engine, app_settings: Settings) -> None:
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        _article(
            session, source_id, "https://e.org/a", DEDANS, sujet=_sujet(session, theme_id, "Sujet")
        )

    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    texte = flat(html)

    assert "du 1er au 7 déc. 2026 → 7 j" in texte
    assert "1 / 1 articles retenus" in texte
    # Dans le corps, la plage n'est dite qu'une fois (le <title> la porte pour l'onglet)
    assert flat(html.split("</head>")[1]).count("1er au 7 déc. 2026") == 1
    assert "Édition du" not in texte
    assert "Détails de collecte" not in texte


def test_compteurs_sur_la_periode_selectionnee(base: Engine, app_settings: Settings) -> None:
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        sujet = _sujet(session, theme_id, "Sujet")
        for i in range(2):
            _article(session, source_id, f"https://e.org/dedans-{i}", DEDANS, sujet=sujet)
        for i in range(4):
            _article(session, source_id, f"https://e.org/dehors-{i}", DEHORS)

    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    texte = flat(html)

    assert "2 / 2 articles retenus" in texte
    assert "/ 6 articles retenus" not in texte


def test_le_recap_n_ecrit_rien_en_base_et_s_archive_sous_sa_plage(
    base: Engine, app_settings: Settings, tmp_path: Path
) -> None:
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        _article(
            session, source_id, "https://e.org/a", DEDANS, sujet=_sujet(session, theme_id, "Sujet")
        )
        session.add(RevuePresse(date_edition=date(2026, 12, 3), contenu_html="intact"))
        session.commit()

    bilan, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)

    profile = Settings(_env_file=None, profile_dir=tmp_path, database_url="sqlite://")
    path = archive_periode_html(PERIODE, html, app_settings=profile)
    assert path == tmp_path / "data" / "revues-presse" / "recap_2026-12-01_au_2026-12-07.html"
    assert path.read_text(encoding="utf-8") == html

    with Session(base) as session:
        assert [r.contenu_html for r in session.exec(select(RevuePresse)).all()] == ["intact"]
    assert bilan.nb_articles == 1
    assert bilan.nb_sujets == 1


def test_le_recap_signale_les_articles_non_analyses(base: Engine, app_settings: Settings) -> None:
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        _article(
            session, source_id, "https://e.org/a", DEDANS, sujet=_sujet(session, theme_id, "Sujet")
        )
        _article(session, source_id, "https://e.org/b", DEDANS, statut=STATUT_ERREUR)
        _article(session, source_id, "https://e.org/c", DEDANS, statut=STATUT_NON_CLASSE)
        # hors plage : il ne doit pas alourdir l'avertissement
        _article(session, source_id, "https://e.org/d", DEHORS, statut=STATUT_ERREUR)

    _, html = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)

    assert "2 article(s) de la période n'ont pas été analysés" in flat(html)


def test_les_sujets_sortent_par_priorite_en_période_comme_en_édition(
    base: Engine, app_settings: Settings
) -> None:
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        revue = RevuePresse(date_edition=date(2026, 12, 3))
        session.add(revue)
        session.flush()
        assert revue.id is not None
        for titre, priorite in (("Sujet P3", 3), ("Sujet P1", 1), ("Sujet P2", 2)):
            sujet = _sujet(session, theme_id, titre, priorite)
            _article(session, source_id, f"https://e.org/{priorite}", DEDANS, sujet=sujet)
            assert sujet.id is not None
            session.add(RevueSujet(revue_id=revue.id, sujet_id=sujet.id))
        session.commit()
        revue_id = revue.id

    _, recap = render_periode_html(PERIODE, target_engine=base, app_settings=app_settings)
    _, edition = render_revue_html(revue_id=revue_id, target_engine=base, app_settings=app_settings)

    for html in (recap, edition):
        texte = flat(html)
        assert texte.index("Sujet P1") < texte.index("Sujet P2") < texte.index("Sujet P3")


def test_les_plages_se_disent_en_francais_sans_dependre_de_la_locale() -> None:
    """`strftime('%b')` écrit « Dec » sur un runner sans locale française : les mois sont en dur."""
    assert fr_intervalle(date(2026, 12, 8), date(2026, 12, 14)) == "du 8 au 14 déc. 2026"
    assert fr_intervalle(date(2026, 11, 26), date(2026, 12, 2)) == "du 26 nov. au 2 déc. 2026"
    assert fr_intervalle(date(2026, 12, 1), date(2026, 12, 7)) == "du 1er au 7 déc. 2026"
    assert fr_intervalle(date(2026, 12, 3), date(2026, 12, 3)) == "le 3 déc. 2026"
    assert fr_intervalle(date(2025, 12, 28), date(2026, 1, 4)) == "du 28 déc. 2025 au 4 janv. 2026"


def _boucher_la_cli(
    monkeypatch: pytest.MonkeyPatch, app_settings: Settings, in_memory_engine: Engine
) -> None:
    """La CLI parle à la base en mémoire et au profil d'exemple, pas à ceux du poste."""
    monkeypatch.setattr("press_digest.cli.settings", app_settings)
    monkeypatch.setattr("press_digest.report.render.default_engine", in_memory_engine)
    monkeypatch.setattr("press_digest.report.summary.default_engine", in_memory_engine)
    monkeypatch.setattr("press_digest.report.summary.settings", app_settings)


def test_plage_sans_article_ne_produit_aucun_fichier(
    base: Engine,
    app_settings: Settings,
    in_memory_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rien d'envoyable par erreur : pas de HTML, code de sortie non nul, et l'idée de la revue."""
    with Session(in_memory_engine) as session:
        session.add(RevuePresse(date_edition=date(2026, 12, 3)))
        session.commit()

    _boucher_la_cli(monkeypatch, app_settings, in_memory_engine)

    sortie = tmp_path / "recap.html"
    resultat = CliRunner().invoke(
        app,
        ["render", "--from", "2020-01-01", "--to", "2020-01-05", "--output", str(sortie)],
    )

    assert resultat.exit_code == 1
    assert not sortie.exists()
    assert "aucun article arrivé du 1er au 5 janv. 2020" in resultat.stdout
    assert "Revue #1 du 03/12/2026" in resultat.stdout


def test_date_unique_rend_une_journee_sans_plage(
    base: Engine,
    app_settings: Settings,
    in_memory_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`--date` évite `--from`/`--to` doubles pour une seule journée."""
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        _article(
            session, source_id, "https://e.org/a", DEDANS, sujet=_sujet(session, theme_id, "Sujet")
        )

    _boucher_la_cli(monkeypatch, app_settings, in_memory_engine)

    sortie = tmp_path / "recap.html"
    resultat = CliRunner().invoke(
        app,
        ["render", "--date", "2026-12-03", "--output", str(sortie), "--no-archive"],
    )

    assert resultat.exit_code == 0, resultat.stdout
    assert "Le 3 déc. 2026 : 1 article(s) arrivé(s), 1 sujet(s) retenu(s)." in resultat.stdout
    assert "le 3 déc. 2026" in flat(sortie.read_text(encoding="utf-8"))


def test_from_sans_to_couvre_jusqua_aujourdhui(
    base: Engine,
    app_settings: Settings,
    in_memory_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Une borne de début seule se ferme à aujourd'hui, comme `collect --from`."""
    aujourdhui = datetime.now(UTC).date()
    avec_un_article_ici(
        base, datetime.combine(aujourdhui - timedelta(days=2), time(12), tzinfo=UTC)
    )
    _boucher_la_cli(monkeypatch, app_settings, in_memory_engine)

    sortie = tmp_path / "recap.html"
    resultat = CliRunner().invoke(
        app,
        [
            "render",
            "--from",
            str(aujourdhui - timedelta(days=6)),
            "--output",
            str(sortie),
            "--no-archive",
        ],
    )

    assert resultat.exit_code == 0, resultat.stdout
    assert "1 article(s) arrivé(s), 1 sujet(s) retenu(s)" in resultat.stdout


def test_from_en_avenir_refuse_car_la_fin_vaut_aujourdhui(
    app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sans `--to` la fin se prend à aujourd'hui : une borne de début future est inversée."""
    _boucher_la_cli_simple(monkeypatch, app_settings)

    resultat = CliRunner().invoke(
        app,
        ["render", "--from", str(datetime.now(UTC).date() + timedelta(days=10)), "--no-archive"],
    )

    assert resultat.exit_code == 2
    assert "Période inversée" in resultat.stdout


def test_to_sans_from_refuse(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fermer une plage sans l'ouvrir laisserait tout l'historique dedans."""
    resultat = CliRunner().invoke(app, ["render", "--to", "2026-12-07"])

    assert resultat.exit_code == 2
    assert "`--to` sans `--from`" in resultat.stdout


def test_date_exclut_les_autres_fenetres(
    app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deux façons de dire la période, deux réponses différentes : la CLI refuse."""
    _boucher_la_cli_simple(monkeypatch, app_settings)

    bornes_interdites = [
        ["--date", "2026-12-03", "--last", "7"],
        ["--date", "2026-12-03", "--to", "2026-12-07"],
    ]
    for bornes in bornes_interdites:
        resultat = CliRunner().invoke(app, ["render", *bornes])
        assert resultat.exit_code == 2
        assert "`--date` couvre déjà une journée entière" in resultat.stdout


def _boucher_la_cli_simple(monkeypatch: pytest.MonkeyPatch, app_settings: Settings) -> None:
    """Les refus se décident avant d'ouvrir la base : seul le profil compte."""
    monkeypatch.setattr("press_digest.cli.settings", app_settings)


def avec_un_article_ici(base: Engine, quand: datetime) -> None:
    """Un article arrivé avec son sujet, à une date que la CLI doit retrouver."""
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        _article(
            session,
            source_id,
            "https://e.org/a",
            quand,
            sujet=_sujet(session, theme_id, "Sujet"),
        )


def test_une_journee_unique_se_dit_en_une_date(base: Engine, app_settings: Settings) -> None:
    """« Couvre du 14/12 au 14/12 — 1 jour » est une façon longue de dire « le 14/12 »."""
    with Session(base) as session:
        theme_id, source_id = _identifiants(session)
        _article(
            session, source_id, "https://e.org/a", DEDANS, sujet=_sujet(session, theme_id, "Sujet")
        )

    un_jour = Periode.entre_dates(date(2026, 12, 3), date(2026, 12, 3), "Europe/Paris")
    bilan, html = render_periode_html(un_jour, target_engine=base, app_settings=app_settings)
    texte = flat(html)

    assert nom_fichier_periode(un_jour) == "recap_2026-12-03.html"
    assert nom_fichier_periode(PERIODE) == "recap_2026-12-01_au_2026-12-07.html"
    assert "le 3 déc. 2026" in texte
    assert "Couvre" not in texte
    assert "03/12/2026" not in texte
    assert "7 j" not in texte
    assert periode_summary(un_jour, bilan) == (
        "Le 3 déc. 2026 : 1 article(s) arrivé(s), 1 sujet(s) retenu(s)."
    )
