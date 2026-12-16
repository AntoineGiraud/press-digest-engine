"""Le document d'une journée et son envoi : ce que voit le lecteur, ce que reçoit la boîte mail."""

import re
from datetime import UTC, date, datetime

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.config import Settings
from press_digest.db.models import (
    STATUT_BRUT,
    STATUT_ERREUR,
    STATUT_NON_CLASSE,
    RawArticle,
    RevuePresse,
    Source,
    Sujet,
    Thematique,
)
from press_digest.db.seed import seed_from_profile
from press_digest.period import Periode
from press_digest.report.render import id_ligne_rendue, render_periode_html
from press_digest.report.summary import coverage_summary

JOUR = date(2026, 12, 12)
MIDI = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
JOURNAL = Periode.entre_dates(JOUR, JOUR, "Europe/Paris")
ANCIEN = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def flat(html: str) -> str:
    """HTML sans blancs multiples : le template rend des sauts de ligne dans le texte."""
    return re.sub(r"\s+", " ", html)


@pytest.fixture
def base(in_memory_engine: Engine, app_settings: Settings) -> Engine:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    return in_memory_engine


def _articles_dun_sujet(
    session: Session,
    *,
    dans: int = 2,
    dehors: int = 3,
    statut_dedans: str = "filtre",
) -> None:
    """`dans` articles publiés le jour rendu, `dehors` publiés un mois avant."""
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
    session.add(sujet)
    session.flush()
    assert sujet.id is not None

    for i in range(dans):
        session.add(
            RawArticle(
                source_id=source.id,
                sujet_id=sujet.id,
                url=f"https://example.org/dedans-{i}",
                titre=f"Article dedans {i}",
                date_publication=MIDI,
                statut_traitement="filtre" if i == 0 else statut_dedans,
            )
        )
    for i in range(dehors):
        session.add(
            RawArticle(
                source_id=source.id,
                url=f"https://example.org/dehors-{i}",
                titre=f"Article dehors {i}",
                date_publication=ANCIEN,
                statut_traitement="filtre",
            )
        )
    session.commit()


def _statuts(session: Session, **par_url: str) -> None:
    for url, statut in par_url.items():
        article = session.exec(select(RawArticle).where(RawArticle.url == url)).first()
        assert article is not None
        article.statut_traitement = statut
        session.add(article)
    session.commit()


def test_le_document_dit_le_jour_pas_une_fenetre(base: Engine, app_settings: Settings) -> None:
    """La portée du document tient dans sa date ; la fenêtre vécue reste dans la ligne CLI."""
    with Session(base) as session:
        _articles_dun_sujet(session)

    _, html = render_periode_html(JOURNAL, target_engine=base, app_settings=app_settings)
    text = flat(html)

    assert "Édition du 12 déc. 2026" in text
    assert "Couvre" not in text
    assert "Détails de collecte" not in text
    assert "12/12/2026" not in text


def test_stats_bornees_sur_la_journee_rendue(base: Engine, app_settings: Settings) -> None:
    with Session(base) as session:
        _articles_dun_sujet(session, dans=2, dehors=3, statut_dedans=STATUT_BRUT)

    _, html = render_periode_html(JOURNAL, target_engine=base, app_settings=app_settings)
    text = flat(html)

    assert "1 / 2 articles retenus" in text
    # Les 3 articles publiés avant restent hors décompte
    assert "/ 5 articles retenus" not in text


def test_coverage_resume_pour_la_sortie_cli(base: Engine, app_settings: Settings) -> None:
    """La ligne CLI dit la portée du document en jours, journée comme plage."""
    plage = Periode.entre_dates(date(2026, 12, 12), date(2026, 12, 14), "Europe/Paris")
    with Session(base) as session:
        _articles_dun_sujet(session)

    render_periode_html(JOURNAL, target_engine=base, app_settings=app_settings)
    render_periode_html(plage, target_engine=base, app_settings=app_settings)

    journee = id_ligne_rendue(JOURNAL, target_engine=base)
    plage_rendue = id_ligne_rendue(plage, target_engine=base)
    assert coverage_summary(journee or 0, target_engine=base) == "couvre le 12 déc. 2026"
    assert coverage_summary(plage_rendue or 0, target_engine=base) == (
        "couvre du 12 au 14 déc. 2026"
    )


def test_le_rapport_signale_les_articles_non_analyses(base: Engine, app_settings: Settings) -> None:
    """Un lot perdu ne doit pas rester invisible derrière une date d'édition rassurante."""
    with Session(base) as session:
        _articles_dun_sujet(session, dans=3)
        _statuts(
            session,
            **{
                "https://example.org/dedans-1": STATUT_ERREUR,
                "https://example.org/dedans-2": STATUT_NON_CLASSE,
            },
        )

    _, html = render_periode_html(JOURNAL, target_engine=base, app_settings=app_settings)
    text = flat(html)

    assert "2 article(s) de la période n'ont pas été analysés" in text
    assert "press-digest analyze --rejouer-erreurs --rejouer-non-classes" in text
    # L'alerte ne tombe jamais dans un repli : seuls les <details> des listes d'articles plient
    assert "Détails de collecte" not in text


def test_aucune_alerte_quand_tout_a_ete_analyse(base: Engine, app_settings: Settings) -> None:
    with Session(base) as session:
        _articles_dun_sujet(session, dans=1)

    _, html = render_periode_html(JOURNAL, target_engine=base, app_settings=app_settings)

    assert "n'ont pas été analysés" not in flat(html)


def test_un_article_en_attente_compte_dans_la_periode_rendue(
    base: Engine, app_settings: Settings
) -> None:
    """Un papier publié ce jour-là et jamais analysé se signale au lecteur."""
    with Session(base) as session:
        _articles_dun_sujet(session, dans=2, statut_dedans=STATUT_BRUT)

    _, html = render_periode_html(JOURNAL, target_engine=base, app_settings=app_settings)

    assert "1 article(s) de la période n'ont pas été analysés" in flat(html)


def _ligne(
    engine: Engine,
    app_settings: Settings,
    *,
    html: str = "<html>revue</html>",
    date_fin: date | None = None,
    archive: str = "data/revues-presse/recap_2026-12-12.html",
    ecrire: bool = True,
) -> tuple[int, RevuePresse]:
    """Une ligne d'édition rendue : son chemin en base, son document sur le disque du profil."""
    if ecrire:
        fichier = app_settings.profile_dir / archive
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_text(html, encoding="utf-8")
    with Session(engine) as session:
        revue = RevuePresse(date_edition=JOUR, date_fin=date_fin, chemin_fichier=archive)
        session.add(revue)
        session.commit()
        assert revue.id is not None
        return revue.id, revue


def test_l_email_de_la_periode_date_le_sujet_et_marque_l_envoi(
    base: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§ 9 du cahier : l'envoi quotidien doit être vérifiable sans clé Resend."""
    from press_digest.delivery.email import email_subject, send_revue_email

    revue_id, revue = _ligne(base, app_settings)
    assert email_subject(revue, app_settings.load_profile_config()) == (
        "Revue de presse Famille & Société — le 12 déc. 2026"
    )

    envoyes: list[dict[str, str]] = []

    class Reponse:
        def raise_for_status(self) -> None:
            return None

    monkeypatch.setattr(
        "press_digest.delivery.email.httpx.post",
        lambda *args, **kwargs: envoyes.append(kwargs["json"]) or Reponse(),
    )
    cfg = app_settings.model_copy(
        update={"resend_api_key": "cle", "email_from": "veille@afc.fr", "email_to": "com@afc.fr"}
    )

    assert send_revue_email(revue_id, target_engine=base, app_settings=cfg) is True
    assert envoyes[0]["to"] == ["com@afc.fr"]
    # Le corps envoyé vient de l'archive, plus de la base
    assert envoyes[0]["html"] == "<html>revue</html>"
    with Session(base) as session:
        assert session.get(RevuePresse, revue_id).envoyee_le is not None


def test_sans_config_email_l_envoi_est_refuse_sans_ecrire(
    base: Engine, app_settings: Settings
) -> None:
    """`--send` sans destinataire ne doit pas marquer une édition comme envoyée."""
    from press_digest.delivery.email import send_revue_email

    revue_id, _ = _ligne(base, app_settings)

    assert send_revue_email(revue_id, target_engine=base, app_settings=app_settings) is False
    with Session(base) as session:
        revue = session.get(RevuePresse, revue_id)
        assert revue is not None and revue.envoyee_le is None


def test_un_fichier_manquant_n_envoie_rien(base: Engine, app_settings: Settings) -> None:
    """La ligne pointe un document qui n'est plus là : rien à envoyer, rien de marqué envoyé."""
    from press_digest.delivery.email import send_revue_email

    cfg = app_settings.model_copy(
        update={"resend_api_key": "cle", "email_from": "veille@afc.fr", "email_to": "com@afc.fr"}
    )
    revue_id, _ = _ligne(base, cfg, ecrire=False)

    assert send_revue_email(revue_id, target_engine=base, app_settings=cfg) is False
    with Session(base) as session:
        revue = session.get(RevuePresse, revue_id)
        assert revue is not None and revue.envoyee_le is None


def test_archiver_ecrit_dans_le_profil_actif(base: Engine, app_settings: Settings) -> None:
    """Le rendu écrit l'archive aux bornes de la période et la ligne n'en garde que le chemin."""
    with Session(base) as session:
        _articles_dun_sujet(session)

    _, html = render_periode_html(JOURNAL, target_engine=base, app_settings=app_settings)

    path = app_settings.profile_dir / "data" / "revues-presse" / "recap_2026-12-12.html"
    assert path.read_text(encoding="utf-8") == html
    with Session(base) as session:
        revue = session.exec(select(RevuePresse)).first()
        assert revue is not None
    assert revue.chemin_fichier == "data/revues-presse/recap_2026-12-12.html"
