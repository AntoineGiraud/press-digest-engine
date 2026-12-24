from datetime import UTC, datetime
from typing import Any

import pytest
from typer.testing import CliRunner

import press_digest.cli._sources as sources_command
import press_digest.cli.analyze as analyze_command
import press_digest.cli.collect as collect_command
from press_digest.ai.pipeline import AnalysisReport
from press_digest.cli import app
from press_digest.collectors.rss import CollectionProgress, CollectionReport
from press_digest.config import Settings


def _stats() -> dict[str, int | bool]:
    return {
        "brut": 1,
        "filtre": 0,
        "ignore": 0,
        "erreur_analyse": 0,
        "non_classe": 0,
        "revue_today": False,
    }


def test_collect_pattern_cible_les_sources_du_yaml(
    app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(collect_command, "settings", app_settings)
    monkeypatch.setattr(sources_command, "settings", app_settings)
    apres_appel: dict[str, Any] = {}

    def faux_collect(**kwargs: Any) -> CollectionReport:
        apres_appel.update(kwargs)
        callback = kwargs["progress_callback"]
        callback(CollectionProgress(total_sources=1))
        callback(
            CollectionProgress(
                total_sources=1,
                current_source="DREES",
                current_page=1,
                added=2,
                skipped=1,
            )
        )
        callback(
            CollectionProgress(
                total_sources=1,
                completed_sources=1,
                current_source="DREES",
                added=2,
                skipped=1,
                source_done=True,
            )
        )
        return CollectionReport(
            added=2,
            skipped=1,
            window_start=kwargs["window_start"],
            window_end=datetime.now(UTC),
        )

    monkeypatch.setattr(collect_command, "collect_rss_sources", faux_collect)
    resultat = CliRunner().invoke(app, ["collect", "dReE", "--last", "1", "--no-extract"])

    assert resultat.exit_code == 0, resultat.stdout
    assert apres_appel["source_noms"] == ("DREES",)
    assert "Collecte de 1 source(s) RSS..." in resultat.stdout
    assert "+2 nouveaux, 1 ignorés" in resultat.stdout
    assert resultat.stdout.rfind("DREES") > resultat.stdout.rfind("source(s)")


def test_analyze_pattern_transmet_les_sources_ciblees(
    app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sources_command, "settings", app_settings)
    appel_stats: dict[str, Any] = {}
    appel_analyse: dict[str, Any] = {}

    def faux_stats(**kwargs: Any) -> dict[str, int | bool]:
        appel_stats.update(kwargs)
        return _stats()

    def faux_analyse(**kwargs: Any) -> AnalysisReport:
        appel_analyse.update(kwargs)
        return AnalysisReport(revue_id=None)

    monkeypatch.setattr(analyze_command, "get_analysis_stats", faux_stats)
    monkeypatch.setattr(analyze_command, "run_analysis", faux_analyse)
    resultat = CliRunner().invoke(app, ["analyze", "dReE"])

    assert resultat.exit_code == 0, resultat.stdout
    assert appel_stats["source_noms"] == ("DREES",)
    assert appel_analyse["source_noms"] == ("DREES",)


def test_analyze_sortie_finale_reste_courte(
    app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sources_command, "settings", app_settings)
    monkeypatch.setattr(analyze_command, "get_analysis_stats", lambda **kwargs: _stats())
    monkeypatch.setattr(
        analyze_command,
        "run_analysis",
        lambda **kwargs: AnalysisReport(revue_id=17, lots_ok=1, lots_total=1, articles_analyses=4),
    )
    monkeypatch.setattr(
        analyze_command, "coverage_summary", lambda revue_id: "couvre le 24 déc. 2026"
    )

    resultat = CliRunner().invoke(app, ["analyze"])

    assert resultat.exit_code == 0, resultat.stdout
    assert resultat.stdout.strip().endswith("Analyse terminée — couvre le 24 déc. 2026.")
    assert "ligne #17" not in resultat.stdout
    assert "lot(s) analysé(s)" not in resultat.stdout
    assert "article(s) passés" not in resultat.stdout


def test_afficher_bilan_conserve_les_anomalies(capsys: pytest.CaptureFixture[str]) -> None:
    bilan = AnalysisReport(
        revue_id=17,
        decoupages=1,
        lots_en_echec=1,
        ids_en_erreur=(1,),
        hors_fenetre=2,
        ids_non_classes=(3,),
    )

    analyze_command._afficher_bilan(bilan)
    sortie = capsys.readouterr().out

    assert "1 lot(s) découpé(s)" in sortie
    assert "ERREUR" in sortie
    assert "avant la fenêtre" in sortie
    assert "ATTENTION" in sortie
    assert "lot(s) analysé(s)" not in sortie


@pytest.mark.parametrize("commande", ["collect", "analyze"])
def test_pattern_sans_source_est_refuse(
    commande: str, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sources_command, "settings", app_settings)
    resultat = CliRunner().invoke(app, [commande, "introuvable"])

    assert resultat.exit_code == 2
    assert "Aucune source du profil ne contient" in resultat.stdout
