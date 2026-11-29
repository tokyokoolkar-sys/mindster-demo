"""Record one real response from every endpoint the frontend uses, as JSON samples for frontend work.

Run from backend/:  uv run python scripts/dump_contracts.py [out.json]
Uses a throwaway DB and demo account A. /study/ask calls real Gemini when backend/.env has a key;
otherwise that sample is skipped. The API key is never printed or written.
"""

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from live_ask import load_dotenv  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT.parent / "frontend" / "contracts" / "samples.json")
    if (ROOT / ".env").exists():
        load_dotenv(ROOT / ".env")
    scratch = tempfile.mkdtemp(prefix="mindster_contracts_")
    os.environ.update(DB_PATH=str(Path(scratch) / "c.db"), DATA_ROOT=str(Path(scratch) / "files"), DEMO_ACCOUNTS="1", COOKIE_SECURE="0")

    from fastapi.testclient import TestClient

    from app.main import app

    c = TestClient(app)
    samples: dict[str, dict[str, Any]] = {}

    def rec(label: str, method: str, url: str, **kw: Any) -> Any:
        r = c.request(method, url, **kw)
        ctype = r.headers.get("content-type", "")
        body = r.json() if "json" in ctype else f"<{ctype}, {len(r.content)} bytes>"
        samples[f"{method} {label}"] = {"url": url, "status": r.status_code, "request": kw.get("json"), "response": body}
        return body

    rec("/api/auth/demo/{which}", "POST", "/api/auth/demo/a")
    rec("/api/auth/me", "GET", "/api/auth/me")
    courses = rec("/api/courses", "GET", "/api/courses")
    cid = courses[0]["id"]
    detail = rec("/api/courses/{course_id}", "GET", f"/api/courses/{cid}")
    rec("/api/courses/{course_id}/graph", "GET", f"/api/courses/{cid}/graph")
    vid = detail.get("active_source_version_id") if isinstance(detail, dict) else None
    files = detail.get("files", []) if isinstance(detail, dict) else []
    if vid:
        rec("/api/courses/{course_id}/versions/{version_id}/passages?flagged=true", "GET", f"/api/courses/{cid}/versions/{vid}/passages?flagged=true")
        if files:
            fid = files[0]["id"]
            rec("/api/courses/{course_id}/versions/{version_id}/pages/{n}.png?file_id=", "GET", f"/api/courses/{cid}/versions/{vid}/pages/1.png?file_id={fid}")
            rec("/api/courses/{course_id}/versions/{version_id}/files/{file_id}", "GET", f"/api/courses/{cid}/versions/{vid}/files/{fid}")
    problems = rec("/api/courses/{course_id}/problems", "GET", f"/api/courses/{cid}/problems")
    rec("/api/courses/{course_id}/problems?practice=true", "GET", f"/api/courses/{cid}/problems?practice=true")
    if os.environ.get("GEMINI_API_KEY") and os.environ.get("MODEL_ID"):
        rec("/api/courses/{course_id}/study/ask", "POST", f"/api/courses/{cid}/study/ask", json={"question": "How do I differentiate a composite function like f(g(x))?"})
    if isinstance(problems, list) and problems:
        p = problems[0]
        start = rec("/api/courses/{course_id}/trace/start", "POST", f"/api/courses/{cid}/trace/start", json={"problem_id": p["id"], "root_answer": "1"})
        tid = (start.get("trace") or {}).get("trace_id") if isinstance(start, dict) else None
        if tid:
            # answer every check wrong, so the trace ends on a gap
            for i in range(6):
                step = rec(f"/api/courses/{{course_id}}/trace/{{trace_id}}/step #{i + 1}", "POST", f"/api/courses/{cid}/trace/{tid}/step", json={"answer": "0", "idempotency_key": f"sample-step-{i + 1}"})
                if not isinstance(step, dict) or (step.get("trace") or step).get("status") != "active":
                    break
            rec("/api/courses/{course_id}/gaps (save)", "POST", f"/api/courses/{cid}/gaps", json={"trace_id": tid})
    rec("/api/courses/{course_id}/gaps", "GET", f"/api/courses/{cid}/gaps")
    rec("/api/courses/{course_id}/review-queue", "GET", f"/api/courses/{cid}/review-queue")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(samples, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in samples.items():
        print(v["status"], k)


if __name__ == "__main__":
    main()
