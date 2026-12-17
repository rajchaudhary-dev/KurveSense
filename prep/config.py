"""Shared configuration loader for KurveSense preparation scripts."""

import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.json"


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Load the single central config.json file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
