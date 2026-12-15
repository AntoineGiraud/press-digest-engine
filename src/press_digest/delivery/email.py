"""Envoi de l'édition par email via Resend : le rendu HTML vit dans `press_digest.report`."""

from datetime import UTC, datetime

import httpx
from sqlalchemy.engine import Engine
from sqlmodel import Session

from press_digest.config import ProfileConfig, Settings, settings
from press_digest.db.engine import engine as default_engine
from press_digest.db.models import RevuePresse
from press_digest.report.dates import fr_intervalle


def email_subject(revue: RevuePresse, profile_cfg: ProfileConfig) -> str:
    """Sujet d'email daté comme le document : une journée ou la plage qu'elle couvre."""
    return (
        f"{profile_cfg.edition.nom} — "
        f"{fr_intervalle(revue.date_edition, revue.date_fin or revue.date_edition)}"
    )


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
