"""
No-login transparency endpoints. Deliberately the most exposed part of the
portal (it publishes the project's own gap numbers) and deliberately the
most differentiating: a legal-answer chatbot that publishes its own
evidence and its own known gaps is answerable in a way one that silently
asserts numbers is not. Read-only, aggregate only -- no official's name,
no row-level submission content, nothing a citizen couldn't already infer
from the chatbot's own answers.
"""
from fastapi import APIRouter
from .. import db
from .stats_router import coverage_public

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/coverage")
def public_coverage():
    data = coverage_public()
    # Strip anything that isn't meant for a public audience even though
    # nothing here is sensitive -- keep this endpoint's shape deliberately
    # narrower than the authenticated one so it can evolve independently.
    return {
        "as_of": db.now_iso(),
        "totals": data["totals"],
        "states": [
            {k: s[k] for k in ("state_code", "state_name", "penalty_rows", "verified_pct", "is_focus_state")}
            for s in data["states"]
        ],
        "note": (
            "This page shows the same coverage numbers DriveLegal's own internal audit found "
            "(Task A, 2026): most fine/violation rows in the dataset are unverified against a "
            "primary source. Tamil Nadu is the one state this project has worked through end to "
            "end with government officials; other states' figures still rely on the central "
            "fallback schedule until their own officials review them here."
        ),
    }


@router.get("/about")
def about():
    return {
        "name": "DriveLegal Data Portal",
        "purpose": (
            "A data entry and audit portal for government transport officials to verify, correct "
            "and extend the traffic-fine dataset that powers the DriveLegal citizen chatbot. Every "
            "entry requires a gazette/notification number and date; every change is logged against "
            "the named official who made it; nothing reaches the live chatbot without a second "
            "official's approval (maker-checker)."
        ),
        "focus_state": db.FOCUS_STATE,
        "focus_state_name": db.STATE_NAMES.get(db.FOCUS_STATE),
    }
