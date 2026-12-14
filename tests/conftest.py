from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import SQLModel, create_engine

from press_digest.config import Settings

PROFILE_DIR = Path("profiles/example_famille")


@pytest.fixture
def app_settings() -> Settings:
    """Profil d'exemple, base en mémoire, sans lire le `.env` du poste."""
    return Settings(
        _env_file=None,
        profile_dir=PROFILE_DIR,
        database_url="sqlite://",
        llm_api_key="cle-de-test",
    )


@pytest.fixture
def in_memory_engine() -> Iterator[Engine]:
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()
