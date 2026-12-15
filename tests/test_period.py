"""Les bornes d'un document : des jours calendaires, dans le fuseau de l'édition."""

from datetime import UTC, date, datetime

import pytest

from press_digest.config import EditionConfig, Settings
from press_digest.period import Periode

LUNDI = datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
MARDI = datetime(2026, 12, 15, 7, 0, tzinfo=UTC)


def test_le_lundi_couvre_trois_jours_et_les_autres_un_seul() -> None:
    """Le lundi remonte à samedi : le week-end publié entre deux passes reste dans le document."""
    edition = EditionConfig(nom="Test")

    assert edition.jours_a_couvrir(LUNDI) == 3
    assert edition.jours_a_couvrir(MARDI) == 1


def test_le_nombre_de_jours_couverts_vient_du_profil(app_settings: Settings) -> None:
    edition = app_settings.load_profile_config().edition

    assert edition.jours_a_couvrir(LUNDI) == edition.jours_edition_lundi
    assert edition.jours_a_couvrir(MARDI) == edition.jours_edition


def test_une_journee_unique_na_pas_de_borne_de_fin() -> None:
    """La clé d'un document : `(jour, None)` sur une journée, les deux dates sur une plage."""
    journee = Periode.entre_dates(date(2026, 12, 14), date(2026, 12, 14), "Europe/Paris")
    week_end = Periode.entre_dates(date(2026, 12, 12), date(2026, 12, 14), "Europe/Paris")

    assert journee.borne_calendaire == (date(2026, 12, 14), None)
    assert week_end.borne_calendaire == (date(2026, 12, 12), date(2026, 12, 14))


def test_les_derniers_jours_partent_de_minuit_dans_le_fuseau_du_profil() -> None:
    fenetre = Periode.derniers_jours(7, "Europe/Paris", datetime(2026, 12, 3, 9, 30, tzinfo=UTC))

    assert fenetre.start == datetime(2026, 11, 26, 23, 0, tzinfo=UTC)  # 27 nov. 00:00 à Paris
    assert fenetre.jours == 7


def test_une_plage_inversee_est_refusee() -> None:
    with pytest.raises(ValueError, match="Période inversée"):
        Periode.entre_dates(date(2026, 12, 7), date(2026, 12, 1), "Europe/Paris")


def test_une_plage_sans_jour_est_refusee() -> None:
    with pytest.raises(ValueError, match="au moins 1 jour"):
        Periode.derniers_jours(0, "Europe/Paris")
