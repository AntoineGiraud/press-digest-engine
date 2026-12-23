from datetime import UTC, date, datetime

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from press_digest.ai.pipeline import _persist_batch
from press_digest.ai.schemas import DigestOutput, OpportuniteOutput, SujetOutput
from press_digest.config import Settings
from press_digest.db.models import (
    OpportuniteCom,
    RawArticle,
    RevuePresse,
    Source,
    Sujet,
    Thematique,
)
from press_digest.db.seed import seed_from_profile


def test_persistance_ignore_les_angles_deja_vus(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    now = datetime(2026, 12, 14, 12, tzinfo=UTC)
    with Session(in_memory_engine) as session:
        theme = session.exec(select(Thematique)).first()
        source = session.exec(select(Source)).first()
        assert (
            theme is not None
            and theme.id is not None
            and source is not None
            and source.id is not None
        )
        sujet = Sujet(
            thematique_id=theme.id,
            titre_synthese="Sujet existant",
            resume="Résumé.",
            priorite=1,
        )
        session.add(sujet)
        session.flush()
        assert sujet.id is not None
        article = RawArticle(
            source_id=source.id,
            sujet_id=sujet.id,
            url="https://example.org/opportunites",
            titre="Article",
            date_publication=now,
            date_collecte=now,
        )
        revue = RevuePresse(date_edition=date(2026, 12, 14))
        session.add_all([article, revue])
        session.commit()
        assert article.id is not None and revue.id is not None
        session.add(
            OpportuniteCom(
                sujet_id=sujet.id,
                format_recommande="communique",
                angle_editorial="Angle   existant",
                message_principal="ancien message",
                degre_urgence="Fond",
            )
        )
        session.commit()

        digest = DigestOutput(
            sujets=[
                SujetOutput(
                    raw_article_ids=[article.id],
                    thematique_code=theme.code,
                    titre_synthese="Sujet existant",
                    resume="Résumé actualisé.",
                    impact_cible="Impact.",
                    priorite=1,
                    justification_priorite="Justification.",
                    sujet_existant_id=sujet.id,
                    opportunites=[
                        OpportuniteOutput(
                            format_recommande="communique",
                            angle_editorial="angle existant",
                            message_principal="nouveau message ignoré",
                            degre_urgence="Immédiat",
                        ),
                        OpportuniteOutput(
                            format_recommande="post_reseaux",
                            angle_editorial="Nouvel angle",
                            message_principal="premier message",
                            degre_urgence="Cette semaine",
                        ),
                        OpportuniteOutput(
                            format_recommande="post_reseaux",
                            angle_editorial=" nouvel   angle ",
                            message_principal="doublon intra-lot",
                            degre_urgence="Immédiat",
                        ),
                    ],
                )
            ]
        )
        _persist_batch(
            session,
            revue.id,
            digest,
            [article],
            {theme.code: theme.id},
            set(),
        )

        rows = session.exec(
            select(OpportuniteCom)
            .where(OpportuniteCom.sujet_id == sujet.id)
            .order_by(col(OpportuniteCom.id))
        ).all()
        assert len(rows) == 2
        assert rows[0].message_principal == "ancien message"
        assert rows[1].message_principal == "premier message"
