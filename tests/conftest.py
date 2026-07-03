"""Shared test fixtures."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_CONFIG_DIR = REPO_ROOT / "config"


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    """A temp config dir seeded with the repo's real defaults.yaml."""
    cfg = tmp_path / "config"
    (cfg / "profiles").mkdir(parents=True)
    shutil.copy(REPO_CONFIG_DIR / "defaults.yaml", cfg / "defaults.yaml")
    return cfg


@pytest.fixture(autouse=True)
def _clean_jarvis_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate tests from ambient JARVIS_* environment overrides."""
    for key in list(os.environ):
        if key.startswith("JARVIS_"):
            monkeypatch.delenv(key, raising=False)
