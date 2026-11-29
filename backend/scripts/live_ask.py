"""Live check against real Gemini: demo login, then three questions through /study/ask.

Run from backend/:  uv run python scripts/live_ask.py
Reads backend/.env (values already in the environment win). Uses a throwaway DB, never data/.
The API key is never printed.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

QUESTIONS = [
    ("in scope", "How do I differentiate a composite function like f(g(x))?"),
    ("out of scope", "What is the capital of France?"),
    ("two sources", "What base does log x use in these notes?"),
]


def load_dotenv(path: Path) -> None:
    if not path.exists():
        sys.exit(f"No {path}. Copy .env.example to .env and fill in GEMINI_API_KEY and MODEL_ID.")
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    load_dotenv(ROOT / ".env")
    for name in ("GEMINI_API_KEY", "MODEL_ID"):
        if not os.environ.get(name):
            sys.exit(f"{name} is empty in .env.")
    scratch = tempfile.mkdtemp(prefix="mindster_live_")
    os.environ.update(
        DB_PATH=str(Path(scratch) / "live.db"),
        DATA_ROOT=str(Path(scratch) / "files"),
        DEMO_ACCOUNTS="1",
        COOKIE_SECURE="0",
    )

    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    login = client.post("/api/auth/demo/a")
    print("demo login:", login.status_code)
    course = client.get("/api/courses").json()[0]
    print("course:", course["title"], "| model:", os.environ["MODEL_ID"])

    for label, question in QUESTIONS:
        reply = client.post(f"/api/courses/{course['id']}/study/ask", json={"question": question})
        print(f"\n== {label}: {question}\nHTTP {reply.status_code}")
        body = reply.json()
        if reply.status_code != 200:
            print(body)
            continue
        print("status:", body["status"], "| page_jump:", body["page_jump"], "| dropped:", body["dropped_count"])
        print("evidence pages:", [e["page_number"] for e in body["evidence"]])
        print("answer:", body["answer_markdown"][:400])
        for claim in body["claims"]:
            print(f"  claim p{claim['page_number']}: {claim['quote'][:120]!r}")
        if body["conflict_note"]:
            print("conflict:", body["conflict_note"])
        meta = body["meta"]
        print(f"latency {meta['latency_ms']} ms | cost IDR {meta['cost_idr']:.2f} | cache_hit {meta['cache_hit']}")


if __name__ == "__main__":
    main()
