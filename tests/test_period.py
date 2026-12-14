"""La fenêtre d'une édition : jours calendaires, ou fenêtre glissante du profil."""

from datetime import UTC, date, datetime, timedelta

import pytest

from press_digest.config import EditionConfig, Settings
from press_digest.period import Periode

LUNDI = datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
MARDI = datetime(2026, 12, 15, 7, 0, tzinfo=UTC)


def test_la_fenetre_de_ledition_est_de_72h_le_lundi_et_24h_le_reste() -> None:
    edition = EditionConfig(nom="Test")

    assert edition.fenetre_heures(LUNDI) == 72
    assert edition.fenetre_heures(MARDI) == 24


def test_la_fenetre_de_ledition_vient_des_seuils_du_profil(app_settings: Settings) -> None:
    edition = app_settings.load_profile_config().edition

    assert edition.fenetre_heures(LUNDI) == edition.fenetre_lundi_heures
    assert edition.fenetre_heures(MARDI) == edition.fenetre_semaine_heures


def test_la_fenetre_edition_est_glissante_et_non_calendaire() -> None:
    edition = EditionConfig(nom="Test", fenetre_lundi_heures=36)
    fenetre = Periode.fenetre_edition(edition, LUNDI)

    assert fenetre.start == LUNDI - timedelta(hours=36)
    assert fenetre.end == LUNDI
    assert fenetre.heures == 36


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
