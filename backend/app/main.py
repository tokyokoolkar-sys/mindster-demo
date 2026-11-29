"""FastAPI entry point. Run: uv run uvicorn app.main:app --reload (from backend/)."""

from fastapi import FastAPI

from app.api import routes_auth, routes_courses, routes_gaps, routes_study, routes_trace

app = FastAPI(title="Mindster API")

app.include_router(routes_auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(routes_courses.router, prefix="/api/courses", tags=["courses"])
app.include_router(routes_study.router, prefix="/api/courses", tags=["study"])
app.include_router(routes_trace.router, prefix="/api/courses", tags=["trace"])
app.include_router(routes_gaps.router, prefix="/api", tags=["gaps"])


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
