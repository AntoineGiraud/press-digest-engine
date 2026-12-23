import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import SQLModel, create_engine

from press_digest.config import Settings

PROFILE_DIR = Path("profiles/example_famille")


@pytest.fixture
def app_settings(tmp_path: Path) -> Settings:
    """Profil d'exemple copié sous `tmp_path`, base en mémoire, sans lire le `.env` du poste.

    La copie est obligatoire : chaque rendu écrit son archive sous `profile_dir/data/`.
    """
    profil = tmp_path / "profil"
    # `data/` porte les archives rendues : une sortie, pas une entrée du profil — sinon une archive
    # commise par erreur dans l'exemple pollue les tests qui observent ce dossier.
    shutil.copytree(PROFILE_DIR, profil, ignore=shutil.ignore_patterns("data"))
    return Settings(
        _env_file=None,
        profile_dir=profil,
        database_url="sqlite://",
        llm_api_key="cle-de-test",
    )


@pytest.fixture
def in_memory_engine() -> Iterator[Engine]:
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()
