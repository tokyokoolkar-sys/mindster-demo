"""Local dev server for the frontend: loads backend/.env (variables already set win), turns on the demo
accounts and plain-HTTP cookies, and serves on 127.0.0.1:8000.

Run from backend/:  uv run python scripts/dev_server.py
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from live_ask import load_dotenv  # noqa: E402

if __name__ == "__main__":
    os.chdir(ROOT)
    os.environ.setdefault("DEMO_ACCOUNTS", "1")
    os.environ.setdefault("COOKIE_SECURE", "0")
    if (ROOT / ".env").exists():
        load_dotenv(ROOT / ".env")
    # the default DB and file paths live under backend/data/, which may not exist yet
    (ROOT / "data" / "files").mkdir(parents=True, exist_ok=True)
    if not os.environ.get("MODEL_ID"):
        os.environ["MODEL_ID"] = "gemini-3.5-flash-lite"

    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
