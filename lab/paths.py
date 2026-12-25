"""Where the app keeps its files. GLASSBOX_DATA moves everything, which is how tests stay apart."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    path = Path(os.environ.get("GLASSBOX_DATA", ROOT / "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def lab_db() -> Path:
    return data_dir() / "lab.db"


def world_db() -> Path:
    return data_dir() / "world.db"


def volume_dir(run_id: str) -> Path:
    return data_dir() / "volumes" / run_id
