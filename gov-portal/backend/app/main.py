"""
DriveLegal Data Portal -- backend entrypoint.

A separate FastAPI app from the main DriveLegal backend, on its own port,
with its own database (gov_portal.db) and its own named-official auth. It
reads the main dataset (reference/drivelegal_source.db) read-only for
context and coverage stats, and never writes to it -- every change an
official makes here is layered on as a dated, sourced, approved patch,
exactly the way backend/patch_engine.py already layers scraped corrections
onto the live chatbot without ever touching the base graph.

Run (from gov-portal/backend/):
    pip install -r requirements.txt
    uvicorn app.main:app --reload --port 8001
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import db
from .routers import auth_router, review_router, submission_router, stats_router, public_router, audit_router, catalog_router

app = FastAPI(
    title="DriveLegal Data Portal",
    description="Data entry and audit portal for government transport officials.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.environ.get("GOV_PORTAL_CORS_ORIGINS", "*").split(",") if o.strip()],  # production: set to the portal origin
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    result = db.init_db()
    if result["seeded_users"]:
        print("Seeded demo accounts (CHANGE THESE PASSWORDS before real use):")
        for u in result["seeded_users"]:
            print(f"  - {u} / ChangeMe123!")
    if result["seeded_review_items"]:
        print(f"Seeded {result['seeded_review_items']} review items from Task A's audit queue.")


app.include_router(auth_router.router)
app.include_router(review_router.router)
app.include_router(submission_router.router)
app.include_router(stats_router.router)
app.include_router(public_router.router)
app.include_router(audit_router.router)
app.include_router(catalog_router.router)


@app.get("/api/health")
def health():
    return {"ok": True, "service": "drivelegal-gov-portal"}


# --- Serve the built React app (production) ---
from pathlib import Path as _P
from fastapi.staticfiles import StaticFiles as _SF
from fastapi.responses import FileResponse as _FR
_DIST = _P(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", _SF(directory=_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def _spa(full_path: str):
        if full_path.startswith("api/"):        # an unknown API route is a 404, never the app shell
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="not found")
        f = _DIST / full_path
        return _FR(f) if full_path and f.is_file() else _FR(_DIST / "index.html")
