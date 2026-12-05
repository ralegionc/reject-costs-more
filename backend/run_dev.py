"""Local development API on port 8000, using the data from a local worker run (data/e2e)."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data" / "e2e"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(DATA / 'e2e.db').as_posix()}")
os.environ.setdefault("DATA_DIR", str(DATA))
os.environ.setdefault("ADMIN_TOKEN", "dev-token")
sys.path.insert(0, str(HERE))

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("rcm.api:app", host="127.0.0.1", port=8000)
