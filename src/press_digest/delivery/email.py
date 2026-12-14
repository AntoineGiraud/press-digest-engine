from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.config import ProfileConfig, Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import (
    STATUT_ERREUR,
    STATUT_NON_CLASSE,
    OpportuniteCom,
    RawArticle,
    RevuePresse,
    RevueSujet,
    Source,
    Sujet,
    Thematique,
    as_utc,
)

TEMPLATES_DIR = Path(__file__).parent / "templates"
ARCHIVE_SUBFOLDER = ("data", "revues-presse")


def fr_date(value: datetime | None) -> str:
    """Date numérique : `strftime('%A')` et `'%B'` dépendent de la locale de l'hôte."""
    return value.strftime("%d/%m/%Y") if value else ""


def fr_datetime(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else ""


def _zone(profile_timezone: str) -> ZoneInfo:
    try:
        return ZoneInfo(profile_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _hint_rejeu(nb_en_erreur: int, nb_non_classes: int) -> str:
    """La commande exacte qui ressort les articles manquant à l'édition."""
    commandes = []
    if nb_en_erreur:
        commandes.append("`press-digest analyze --rejouer-erreurs`")
    if nb_non_classes:
        commandes.append("`press-digest analyze --rejouer-non-classes`")
    return " puis ".join(commandes)


def _local(value: datetime | None, tz: ZoneInfo) -> datetime | None:
    return as_utc(value).astimezone(tz) if value is not None else None


def _articles_in_window(
    articles: Sequence[RawArticle], start: datetime | None, end: datetime | None
) -> list[RawArticle] | None:
    """Sous-ensemble collecté dans la fenêtre ; `None` si l'édition n'a pas de fenêtre connue."""
    if start is None or end is None:
        return None
    low, high = as_utc(start), as_utc(end)
    return [a for a in articles if low <= as_utc(a.date_collecte) <= high]


def email_subject(revue: RevuePresse, profile_cfg: ProfileConfig) -> str:
    """Sujet d'email daté, avec le signal week-end pour l'édition du lundi."""
    subject = f"{profile_cfg.edition.nom} — {revue.date_edition.strftime('%d/%m/%Y')}"
    if revue.type_edition == "lundi_weekend":
        subject += " · couvre le week-end"
    return subject


def render_revue_html(
    revue_id: int | None = None,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> tuple[int, str]:
    """Génère et enregistre le HTML d'une revue (la dernière par défaut)."""
    eng = target_engine or default_engine
    cfg = app_settings or settings
    profile_cfg = cfg.load_profile_config()

    with Session(eng) as session:
        if revue_id is not None:
            revue = session.get(RevuePresse, revue_id)
        else:
            revue = session.exec(select(RevuePresse).order_by(col(RevuePresse.id).desc())).first()

        if revue is None or revue.id is None:
            msg = "Aucune revue trouvée en base."
            raise ValueError(msg)

        links = session.exec(select(RevueSujet).where(RevueSujet.revue_id == revue.id)).all()
        themes = session.exec(select(Thematique)).all()
        theme_map = {t.id: t.libelle for t in themes if t.id is not None}

        by_theme: dict[str, list[dict[str, Any]]] = {t.libelle: [] for t in themes}
        opportunites: list[dict[str, object]] = []

        all_sources = session.exec(select(Source)).all()
        sources_by_id = {s.id: s.categorie for s in all_sources if s.id is not None}
        sources_name_by_id = {s.id: s.nom for s in all_sources if s.id is not None}

        for link in links:
            sujet = session.get(Sujet, link.sujet_id)
            if sujet is None or sujet.id is None:
                continue

            articles = session.exec(select(RawArticle).where(RawArticle.sujet_id == sujet.id)).all()

            sources_grouped: dict[str, list[dict[str, str]]] = {}
            for art in articles:
                nom = sources_name_by_id.get(art.source_id, "Source")
                date_str = art.date_publication.strftime("%d/%m") if art.date_publication else ""
                sources_grouped.setdefault(nom, []).append(
                    {"titre": art.titre, "url": art.url, "date": date_str}
                )

            opps = session.exec(
                select(OpportuniteCom).where(OpportuniteCom.sujet_id == sujet.id)
            ).all()
            for opp in opps:
                opportunites.append(
                    {
                        "opp": opp,
                        "sujet_id": sujet.id,
                        "sujet_titre": sujet.titre_synthese,
                    }
                )

            item = {
                "sujet": sujet,
                "sources_grouped": sources_grouped,
                "statut": link.statut_nouveaute,
            }

            label = theme_map.get(sujet.thematique_id)
            if label is not None:
                by_theme[label].append(item)

        # Statistiques de l'édition : bornées sur la période couverte, sinon toute la base
        all_raw = session.exec(select(RawArticle)).all()
        scoped = _articles_in_window(all_raw, revue.coverage_from, revue.coverage_to)
        scope = "edition" if scoped is not None else "base"
        scoped_articles = scoped if scoped is not None else all_raw

        stats_by_cat: dict[str, dict[str, int]] = {}
        for art in scoped_articles:
            cat = sources_by_id.get(art.source_id, "autre")
            bucket = stats_by_cat.setdefault(cat, {"total": 0, "retenus": 0})
            bucket["total"] += 1
            if art.statut_traitement == "filtre":
                bucket["retenus"] += 1

        # Comptage des sujets de la revue par priorité (P1 à P4)
        stats_by_prio: dict[int, int] = {1: 0, 2: 0, 3: 0, 4: 0}
        for link in links:
            sujet = session.get(Sujet, link.sujet_id)
            if sujet is not None and sujet.priorite in stats_by_prio:
                stats_by_prio[sujet.priorite] += 1

        stats_summary = {
            "total_scannes": len(scoped_articles),
            "total_retenus": sum(b["retenus"] for b in stats_by_cat.values()),
            "nb_sujets": len(links),
            "par_categorie": stats_by_cat,
            "par_priorite": stats_by_prio,
            "scope": scope,
        }

        tz = _zone(profile_cfg.edition.timezone)
        hours = None
        if revue.coverage_from is not None and revue.coverage_to is not None:
            span = as_utc(revue.coverage_to) - as_utc(revue.coverage_from)
            hours = round(span.total_seconds() / 3600)
        nb_en_erreur = sum(1 for a in scoped_articles if a.statut_traitement == STATUT_ERREUR)
        nb_non_classes = sum(1 for a in scoped_articles if a.statut_traitement == STATUT_NON_CLASSE)
        coverage = {
            "start": _local(revue.coverage_from, tz),
            "end": _local(revue.coverage_to, tz),
            "hours": hours,
            "timezone": profile_cfg.edition.timezone,
            "scope": scope,
            "weekend": revue.type_edition == "lundi_weekend",
            # Seules les sources RSS sont réellement parcourues par le moteur
            "nb_sources_collectees": sum(
                1 for s in all_sources if s.est_actif and s.methode_collecte == "rss"
            ),
            "nb_articles": len(scoped_articles),
            # Un lot perdu ou un article oublié par le modèle doit se voir dans l'édition
            "nb_en_erreur": nb_en_erreur,
            "nb_non_classes": nb_non_classes,
            "nb_non_analyses": nb_en_erreur + nb_non_classes,
            "hint_rejeu": _hint_rejeu(nb_en_erreur, nb_non_classes),
        }

        env = Environment(
            loader=FileSystemLoader(TEMPLATES_DIR),
            autoescape=select_autoescape(["html", "j2"]),
        )
        env.filters["fr_date"] = fr_date
        env.filters["fr_datetime"] = fr_datetime
        template = env.get_template("digest.html.j2")
        html = template.render(
            config=profile_cfg,
            revue=revue,
            by_theme=by_theme,
            opportunites=opportunites,
            stats=stats_summary,
            coverage=coverage,
        )

        revue.contenu_html = html
        session.add(revue)
        session.commit()
        return revue.id, html


def archive_revue_html(
    revue_id: int,
    html: str,
    name: str | None = None,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> Path:
    """Archive le HTML d'une édition dans `<PROFILE_DIR>/data/revues-presse/`."""
    eng = target_engine or default_engine
    cfg = app_settings or settings

    with Session(eng) as session:
        revue = session.get(RevuePresse, revue_id)
        if revue is None:
            msg = f"Revue #{revue_id} introuvable."
            raise ValueError(msg)
        filename = name or f"{revue.date_edition}_{revue.type_edition}.html"

    folder = cfg.profile_dir.joinpath(*ARCHIVE_SUBFOLDER)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    path.write_text(html, encoding="utf-8")
    return path


def coverage_summary(
    revue_id: int,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> str:
    """Ligne de période couverte prête pour la sortie CLI."""
    eng = target_engine or default_engine
    cfg = app_settings or settings
    tz = _zone(cfg.load_profile_config().edition.timezone)

    with Session(eng) as session:
        revue = session.get(RevuePresse, revue_id)
        if revue is None:
            return "période couverte indisponible (édition inconnue)"
        start, end = _local(revue.coverage_from, tz), _local(revue.coverage_to, tz)
        span = None
        if revue.coverage_from is not None and revue.coverage_to is not None:
            delta = as_utc(revue.coverage_to) - as_utc(revue.coverage_from)
            span = round(delta.total_seconds() / 3600)

    if start is None or end is None:
        return "période couverte non enregistrée pour cette édition"
    return f"couvre du {fr_date(start)} au {fr_date(end)} — fenêtre {span} h"


def send_revue_email(
    revue_id: int,
    target_engine: Engine | None = None,
    app_settings: Settings | None = None,
) -> bool:
    """Envoie la revue par email via l'API Resend."""
    eng = target_engine or default_engine
    cfg = app_settings or settings
    if not (cfg.resend_api_key and cfg.email_from and cfg.email_to):
        return False

    profile_cfg = cfg.load_profile_config()

    with Session(eng) as session:
        revue = session.get(RevuePresse, revue_id)
        if revue is None or not revue.contenu_html:
            return False

        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {cfg.resend_api_key}"},
            json={
                "from": cfg.email_from,
                "to": [cfg.email_to],
                "subject": email_subject(revue, profile_cfg),
                "html": revue.contenu_html,
            },
            timeout=15.0,
        )
        resp.raise_for_status()
        revue.envoyee_le = datetime.now(UTC)
        session.add(revue)
        session.commit()
        return True
