import pytest

from press_digest.config import Settings


def test_load_sources_filtre_par_sous_chaine(app_settings: Settings) -> None:
    assert [s.nom for s in app_settings.load_sources("dReE")] == ["DREES"]
    assert [s.nom for s in app_settings.load_sources("france")] == ["Franceinfo Société"]
    assert app_settings.load_sources("introuvable") == []


def test_llm_context_window_par_defaut(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_CONTEXT_WINDOW", raising=False)
    assert Settings(_env_file=None).llm_context_window == 350_000


def test_llm_context_window_se_surcharge_par_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_CONTEXT_WINDOW", "123456")
    assert Settings(_env_file=None).llm_context_window == 123456
