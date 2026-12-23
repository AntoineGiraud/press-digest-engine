import re
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from openai import APIConnectionError, AuthenticationError
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.ai import pipeline
from press_digest.ai.pipeline import (
    ERREURS_REPRISE,
    STATUT_BRUT,
    STATUT_ERREUR,
    STATUT_FILTRE,
    STATUT_NON_CLASSE,
    ErreurAnalyseFatale,
    ReponseInexploitable,
    _call_llm_resilient,
    get_analysis_stats,
    run_analysis,
)
from press_digest.ai.schemas import DigestOutput, OpportuniteOutput, SujetOutput
from press_digest.config import Settings
from press_digest.db.models import RawArticle, RevuePresse, Source
from press_digest.db.seed import seed_from_profile

_ENDPOINT = "https://llm.example/v1/chat/completions"


def _sans_attente(delai: float) -> None:
    """Les tests de reprise ne doivent pas dormir pour de vrai."""


def _digest() -> DigestOutput:
    return DigestOutput(sujets=[], articles_ignores_ids=[])


def _erreur_reseau() -> APIConnectionError:
    return APIConnectionError(request=httpx2.Request("POST", _ENDPOINT))


def _erreur_auth() -> AuthenticationError:
    requete = httpx2.Request("POST", _ENDPOINT)
    return AuthenticationError(
        "clé invalide", response=httpx2.Response(401, request=requete), body=None
    )


@pytest.fixture
def endormi() -> list[float]:
    """Un `sleeper` qui consigne les backoffs au lieu de dormir."""
    return []


@pytest.fixture
def faux_llm(monkeypatch: pytest.MonkeyPatch):
    """Scripte `_call_llm` : une valeur par appel (DigestOutput) ou l'exception à lever."""

    def _installer(*scénarios: Any) -> list[int]:
        appels: list[int] = []

        def fake(*args: Any, **kwargs: Any) -> DigestOutput:
            scénario = scénarios[min(len(appels), len(scénarios) - 1)]
            appels.append(len(appels))
            if isinstance(scénario, Exception):
                raise scénario
            return scénario

        monkeypatch.setattr(pipeline, "_call_llm", fake)
        return appels

    return _installer


def test_une_erreur_passagere_est_reessayee_avant_de_reussir(
    app_settings: Settings, endormi, faux_llm
) -> None:
    appels = faux_llm(ReponseInexploitable("json tronqué"), _erreur_reseau(), _digest())

    digest = _call_llm_resilient(app_settings, "sys", "user", sleeper=endormi.append)

    assert digest.sujets == []
    assert len(appels) == 3
    assert endormi == [2.0, 4.0]


def test_une_erreur_de_config_arrete_tout_sans_insister(
    app_settings: Settings, endormi, faux_llm
) -> None:
    appels = faux_llm(_erreur_auth())

    with pytest.raises(ErreurAnalyseFatale):
        _call_llm_resilient(app_settings, "sys", "user", sleeper=endormi.append)

    assert len(appels) == 1
    assert endormi == []


def test_un_echec_persistant_remonte_la_derniere_erreur(
    app_settings: Settings, endormi, faux_llm
) -> None:
    appels = faux_llm(ReponseInexploitable("json invalide"))

    with pytest.raises(ReponseInexploitable):
        _call_llm_resilient(app_settings, "sys", "user", sleeper=endormi.append)

    assert len(appels) == 3


def test_l_erreur_de_config_n_est_pas_rattrapable() -> None:
    assert not issubclass(AuthenticationError, ERREURS_REPRISE)
    assert ReponseInexploitable in ERREURS_REPRISE


def test_stats_comptent_les_nouveaux_statuts(in_memory_engine: Engine) -> None:
    """Un lot perdu ou un article oublié doivent être visibles avant de relancer."""
    now = datetime(2026, 12, 14, tzinfo=UTC)
    statuts = ["brut", "filtre", "ignore", "erreur_analyse", "non_classe"]
    with Session(in_memory_engine) as session:
        source = Source(nom="S", categorie="presse", methode_collecte="rss", url_flux="https://s")
        session.add(source)
        session.flush()
        assert source.id is not None
        session.add_all(
            [
                RawArticle(
                    source_id=source.id,
                    url=f"https://a/{i}",
                    titre=f"A{i}",
                    extrait_public="x",
                    date_publication=now,
                    statut_traitement=statut,
                )
                for i, statut in enumerate(statuts)
            ]
        )
        session.commit()

    stats = get_analysis_stats(target_engine=in_memory_engine)

    assert stats["brut"] == 1
    assert stats["erreur_analyse"] == 1
    assert stats["non_classe"] == 1


# --- Ce que la passe fait quand le modèle flanche -------------------------------


def _sujet(raw_id: int) -> SujetOutput:
    return SujetOutput(
        raw_article_ids=[raw_id],
        thematique_code="pol_fam",
        titre_synthese=f"Sujet {raw_id}",
        resume="Résumé.",
        impact_cible="Effet test.",
        priorite=1,
        justification_priorite="Publication institutionnelle.",
    )


def _digest_lot(user_prompt: str) -> DigestOutput:
    """Un LLM honnête : un sujet par article cité dans le prompt."""
    ids = [int(m) for m in re.findall(r"\[ARTICLE (\d+)\]", user_prompt)]
    return DigestOutput(sujets=[_sujet(i) for i in ids], articles_ignores_ids=[])


def _base(in_memory_engine: Engine, app_settings: Settings, n: int) -> list[int]:
    """Profil + source + `n` articles bruts, et retourne leurs ids dans l'ordre d'ajout."""
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)
    now = datetime(2026, 12, 14, tzinfo=UTC)
    with Session(in_memory_engine) as session:
        source = session.exec(select(Source)).first()
        assert source is not None and source.id is not None
        ids: list[int] = []
        for i in range(n):
            article = RawArticle(
                source_id=source.id,
                url=f"https://exemple.org/{i}",
                titre=f"Article {i}",
                extrait_public="Extrait",
                date_publication=now,
            )
            session.add(article)
            session.flush()
            assert article.id is not None
            ids.append(article.id)
        session.commit()
    return ids


def _statuts(engine: Engine) -> dict[int, str]:
    with Session(engine) as session:
        return {
            a.id: a.statut_traitement
            for a in session.exec(select(RawArticle)).all()
            if a.id is not None
        }


def test_un_article_toxique_nempeche_plus_d_analyser_le_reste_du_lot(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _base(in_memory_engine, app_settings, 4)
    toxique = ids[2]

    def faux_llm(
        cfg: Settings, system_prompt: str, user_prompt: str, **kwargs: Any
    ) -> DigestOutput:
        if f"[ARTICLE {toxique}]" in user_prompt:
            raise ReponseInexploitable("le modèle renvoie un JSON invalide")
        return _digest_lot(user_prompt)

    monkeypatch.setattr(pipeline, "_call_llm", faux_llm)

    bilan = run_analysis(
        target_engine=in_memory_engine,
        app_settings=app_settings,
        batch_size=4,
        sleeper=_sans_attente,
    )

    statuts = _statuts(in_memory_engine)
    assert [statuts[i] for i in ids if i != toxique] == [STATUT_FILTRE] * 3
    assert statuts[toxique] == STATUT_ERREUR
    assert bilan.lots_en_echec == 1
    assert bilan.decoupages >= 1
    assert bilan.ids_en_erreur == (toxique,)
    assert bilan.articles_analyses == 3


def test_un_article_oublie_par_le_modele_est_signale_non_classe(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cas réel des ids 132/142/143 : cités dans aucun sujet, aucun `articles_ignores_ids`."""
    ids = _base(in_memory_engine, app_settings, 3)
    oublié = ids[1]

    def faux_llm(
        cfg: Settings, system_prompt: str, user_prompt: str, **kwargs: Any
    ) -> DigestOutput:
        digest = _digest_lot(user_prompt)
        digest.sujets = [s for s in digest.sujets if s.raw_article_ids != [oublié]]
        return digest

    monkeypatch.setattr(pipeline, "_call_llm", faux_llm)

    bilan = run_analysis(target_engine=in_memory_engine, app_settings=app_settings)

    assert _statuts(in_memory_engine)[oublié] == STATUT_NON_CLASSE
    assert bilan.ids_non_classes == (oublié,)
    assert bilan.non_analyses == 1


def test_une_erreur_de_config_interrompt_la_passe_sans_fausser_les_statuts(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _base(in_memory_engine, app_settings, 3)

    def faux_llm(cfg: Settings, *args: Any, **kwargs: Any) -> DigestOutput:
        raise _erreur_auth()

    monkeypatch.setattr(pipeline, "_call_llm", faux_llm)

    with pytest.raises(ErreurAnalyseFatale, match="laissés en attente"):
        run_analysis(target_engine=in_memory_engine, app_settings=app_settings, batch_size=1)

    assert set(_statuts(in_memory_engine).values()) == {STATUT_BRUT}
    assert len(ids) == 3
    with Session(in_memory_engine) as session:
        # Une passe qui n'a rien analyse ne doit pas laisser d'edition fantome du jour
        assert session.exec(select(RevuePresse)).first() is None


def test_rejouer_les_erreurs_ressort_les_articles_marques(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _base(in_memory_engine, app_settings, 1)
    with Session(in_memory_engine) as session:
        article = session.exec(select(RawArticle)).first()
        assert article is not None
        article.statut_traitement = STATUT_ERREUR
        session.add(article)
        session.commit()

    def faux_llm(
        cfg: Settings, system_prompt: str, user_prompt: str, **kwargs: Any
    ) -> DigestOutput:
        return _digest_lot(user_prompt)

    monkeypatch.setattr(pipeline, "_call_llm", faux_llm)

    bilan = run_analysis(
        target_engine=in_memory_engine,
        app_settings=app_settings,
        retry_statuts=(STATUT_ERREUR,),
        sleeper=_sans_attente,
    )

    assert _statuts(in_memory_engine)[ids[0]] == STATUT_FILTRE
    assert bilan.lots_ok == 1
    assert session_libre(in_memory_engine)


def test_une_analyse_ciblee_ne_touche_que_les_sources_selectionnees(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _base(in_memory_engine, app_settings, 1)
    with Session(in_memory_engine) as session:
        source_cible = session.exec(select(Source)).first()
        assert source_cible is not None and source_cible.id is not None
        autre = Source(
            nom="Autre média",
            categorie="presse",
            methode_collecte="rss",
            url_flux="https://autre.example/rss",
        )
        session.add(autre)
        session.flush()
        assert autre.id is not None
        autre_article = RawArticle(
            source_id=autre.id,
            url="https://autre.example/article",
            titre="Article autre",
            extrait_public="Extrait",
            date_publication=datetime.now(UTC),
        )
        session.add(autre_article)
        session.flush()
        assert autre_article.id is not None
        autre_id = autre_article.id
        nom_cible = source_cible.nom
        session.commit()

    stats = get_analysis_stats(target_engine=in_memory_engine, source_noms=(nom_cible,))
    assert stats[STATUT_BRUT] == 1

    monkeypatch.setattr(pipeline, "_call_llm", lambda *args, **kwargs: _digest_lot(args[2]))
    bilan = run_analysis(
        target_engine=in_memory_engine,
        app_settings=app_settings,
        source_noms=(nom_cible,),
    )

    statuts = _statuts(in_memory_engine)
    assert statuts[ids[0]] == STATUT_FILTRE
    assert statuts[autre_id] == STATUT_BRUT
    assert bilan.articles_analyses == 1


def session_libre(engine: Engine) -> bool:
    """Rien ne reste en `brut` ni en `erreur_analyse` après un rejeu réussi."""
    statuts = set(_statuts(engine).values())
    return statuts == {STATUT_FILTRE}


def test_une_passe_sans_objet_ne_cree_pas_de_revue(
    in_memory_engine: Engine, app_settings: Settings
) -> None:
    seed_from_profile(target_engine=in_memory_engine, app_settings=app_settings)

    bilan = run_analysis(target_engine=in_memory_engine, app_settings=app_settings)

    assert bilan.revue_id is None
    with Session(in_memory_engine) as session:
        assert session.exec(select(RevuePresse)).first() is None


def test_un_format_hors_enum_declenche_un_rejeu(app_settings: Settings, endormi, faux_llm) -> None:
    def digest_with_format(value: str) -> DigestOutput:
        return DigestOutput(
            sujets=[
                SujetOutput(
                    raw_article_ids=[],
                    thematique_code="pol_fam",
                    titre_synthese="Sujet",
                    resume="Résumé.",
                    impact_cible="Impact.",
                    priorite=1,
                    justification_priorite="Justification.",
                    opportunites=[
                        OpportuniteOutput(
                            format_recommande=value,
                            angle_editorial="Angle",
                            message_principal="Message",
                            degre_urgence="Fond",
                        )
                    ],
                )
            ]
        )

    appels = faux_llm(digest_with_format("format_inconnu"), digest_with_format("communique"))
    digest = _call_llm_resilient(app_settings, "sys", "user", sleeper=endormi.append)

    assert len(appels) == 2
    assert endormi == [2.0]
    assert digest.sujets[0].opportunites[0].format_recommande == "communique"
