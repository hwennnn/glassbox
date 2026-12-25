"""Where the app keeps its files. GLASSBOX_DATA moves everything, which is how tests stay apart."""

import fcntl
import os
from pathlib import Path
from typing import IO

ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    path = Path(os.environ.get("GLASSBOX_DATA", ROOT / "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


class DataInUse(Exception):
    """Another Glassbox works on this data folder."""


def lock_data() -> IO[str]:
    """One supervisor for each data folder. Two would each start services and workers, and stop those of the other.

    The lock belongs to the open file, so it is free again when this process is gone, however it went.
    """
    file = (data_dir() / "lock").open("a+")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.seek(0)
        who = file.read().strip()
        file.close()
        raise DataInUse(f"{data_dir()} is in use by process {who}") from None
    file.truncate(0)
    file.write(str(os.getpid()))
    file.flush()
    return file


def lab_db() -> Path:
    return data_dir() / "lab.db"


def world_db() -> Path:
    return data_dir() / "world.db"


def volume_dir(run_id: str) -> Path:
    return data_dir() / "volumes" / run_id
