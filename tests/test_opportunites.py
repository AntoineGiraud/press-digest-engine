from press_digest.config import Settings
from press_digest.opportunites import angle_key, format_label


def test_normalisation_des_formats_et_des_angles(app_settings: Settings) -> None:
    config = app_settings.load_profile_config().opportunites_com

    assert angle_key("  Angle   TEST\n") == "angle test"
    assert (
        format_label("COMMUNIQUE", config.formats_disponibles, config.libelles_formats)
        == "Communiqué de presse"
    )
    assert (
        format_label("post_reseaux", config.formats_disponibles, config.libelles_formats)
        == "Publication réseaux sociaux"
    )
    assert format_label("podcast", config.formats_disponibles, config.libelles_formats) == "Podcast"
    assert (
        format_label("format_inconnu", config.formats_disponibles, config.libelles_formats)
        == "Format inconnu"
    )
