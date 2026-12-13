from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.config import Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import (
    OpportuniteCom,
    RawArticle,
    RevuePresse,
    RevueSujet,
    Source,
    Sujet,
    Thematique,
)

TEMPLATES_DIR = Path(__file__).parent / "templates"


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
        opportunites: list[OpportuniteCom] = []

        all_sources = session.exec(select(Source)).all()
        sources_by_id = {s.id: s.categorie for s in all_sources if s.id is not None}
        sources_name_by_id = {s.id: s.nom for s in all_sources if s.id is not None}

        for link in links:
            sujet = session.get(Sujet, link.sujet_id)
            if sujet is None or sujet.id is None:
                continue

            articles = session.exec(select(RawArticle).where(RawArticle.sujet_id == sujet.id)).all()

            # Compter les occurrences par source pour numéroter uniquement si > 1
            articles = session.exec(select(RawArticle).where(RawArticle.sujet_id == sujet.id)).all()

            sources_grouped: dict[str, list[dict[str, str]]] = {}
            for art in articles:
                nom = sources_name_by_id.get(art.source_id, "Source")
                sources_grouped.setdefault(nom, []).append({"titre": art.titre, "url": art.url})

            opps = session.exec(
                select(OpportuniteCom).where(OpportuniteCom.sujet_id == sujet.id)
            ).all()
            opportunites.extend(opps)

            item = {
                "sujet": sujet,
                "sources_grouped": sources_grouped,
                "statut": link.statut_nouveaute,
            }

            label = theme_map.get(sujet.thematique_id)
            if label is not None:
                by_theme[label].append(item)

        # Statistiques globales et par catégorie de source
        sources_by_id = {
            s.id: s.categorie for s in session.exec(select(Source)).all() if s.id is not None
        }
        all_raw = session.exec(select(RawArticle)).all()
        stats_by_cat: dict[str, dict[str, int]] = {}
        for art in all_raw:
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
            "total_scannes": len(all_raw),
            "total_retenus": sum(b["retenus"] for b in stats_by_cat.values()),
            "nb_sujets": len(links),
            "par_categorie": stats_by_cat,
            "par_priorite": stats_by_prio,
        }

        env = Environment(
            loader=FileSystemLoader(TEMPLATES_DIR),
            autoescape=select_autoescape(["html", "j2"]),
        )
        template = env.get_template("digest.html.j2")
        html = template.render(
            config=profile_cfg,
            revue=revue,
            by_theme=by_theme,
            opportunites=opportunites,
            stats=stats_summary,
        )

        revue.contenu_html = html
        session.add(revue)
        session.commit()
        return revue.id, html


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
                "subject": f"{profile_cfg.edition.nom} — {revue.date_edition}",
                "html": revue.contenu_html,
            },
            timeout=15.0,
        )
        resp.raise_for_status()
        revue.envoyee_le = datetime.now(UTC)
        session.add(revue)
        session.commit()
        return True
