from press_digest.config import Settings


def test_load_sources_filtre_par_sous_chaine(app_settings: Settings) -> None:
    assert [s.nom for s in app_settings.load_sources("dReE")] == ["DREES"]
    assert [s.nom for s in app_settings.load_sources("france")] == ["Franceinfo Société"]
    assert app_settings.load_sources("introuvable") == []
