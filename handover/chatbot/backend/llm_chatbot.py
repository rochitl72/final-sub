#!/usr/bin/env python3
"""
llm_chatbot.py — LLM layer for the DriveLegal chatbot (self-hosted Ollama only)
================================================================================
The model never decides a fine. It narrates, extracts and answers open questions;
every amount and section is grounded against the law graph afterwards.

The only LLM is the org's Ollama server (see llm_provider.py). No third-party AI
service is called from this module or anywhere else in the backend.

On any failure (server down, timeout, empty reply) it raises LLMOfflineError so
the caller can fall back to the deterministic rules engine instantly.

Public surface:
  handle_freeform(session, user_text)  -> {"reply": str, "fine_card": dict?}
  call_narrate(system, history, text)  -> str     (dynamic_chatbot's narrate turn)
  warmup() / check_llm_status() / llm_model_name()
"""

from __future__ import annotations

import logging
import os
import re
from typing import Dict, List, Optional

from graph_engine import get_graph_engine

# One error type for "the LLM can't answer, use the rules engine".
from llm_provider import LLMOfflineError                        # noqa: E402
import llm_provider                                             # noqa: E402

log = logging.getLogger(__name__)

NUM_PREDICT_ANSWER = 600
_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


def llm_model_name() -> Optional[str]:
    """Model currently in use."""
    return llm_provider.ollama_model()


def _json_mode_enabled() -> bool:
    """Structured-output switch (shared with dynamic_chatbot). Default OFF."""
    return os.environ.get("DRIVELEGAL_LLM_JSON", "").strip().lower() in ("1", "true", "yes")


def _call_llm(
    messages: List[dict],
    max_tokens: int = 600,
    temperature: float = 0.3,
    json_mode: Optional[bool] = None,
    reasoning: bool = False,
) -> str:
    """One chat completion on the org's Ollama. Raises LLMOfflineError on any
    connectivity failure, empty reply, or temporarily-open circuit breaker."""
    want_json = _json_mode_enabled() if json_mode is None else json_mode
    # Story extraction asks for JSON with the "reasoning" model; everything
    # else (leads, translation, open questions) uses the chat model.
    purpose = "extract" if (want_json and reasoning) else "chat"
    timeout = 25.0 if max_tokens <= 120 else None
    return llm_provider.ollama_chat(messages, max_tokens=max_tokens, temperature=temperature,
                                    json_mode=bool(want_json), purpose=purpose, timeout=timeout)


# ── System prompt builder ─────────────────────────────────────────────────────

def _build_system_prompt(session: dict) -> str:
    eng = get_graph_engine()
    ctx_parts: List[str] = []
    if session.get("city_name"):
        ctx_parts.append(f"City: {session['city_name']} ({session.get('city_code','')})")
    if session.get("state_code"):
        st = eng.get_state(session["state_code"])
        st_name = st["name"] if st else session["state_code"]
        ctx_parts.append(f"State: {st_name} ({session['state_code']})")
    if session.get("road_bucket"):
        ctx_parts.append(f"Road: {session['road_bucket']}")
    if session.get("vehicle_type"):
        ctx_parts.append(f"Vehicle: {session['vehicle_type']}")
    ctx = "\n".join(ctx_parts) if ctx_parts else "No location set yet."

    subgraph_text = ""
    if session.get("road_bucket"):
        subgraph_text = "\n\n" + eng.subgraph_text(
            session["road_bucket"],
            session.get("state_code"),
            session.get("city_code"),
            session.get("vehicle_fine_class"),
        )

    if session.get("mode") == "dynamic":
        try:
            from dynamic_chatbot import CONSTABLE_PERSONA_PROMPT
        except Exception:
            CONSTABLE_PERSONA_PROMPT = (
                "You are DriveLegal — a friendly Indian traffic constable. "
                "2-4 sentences, cite §section, use ₹."
            )
        persona = CONSTABLE_PERSONA_PROMPT
    else:
        persona = (
            "You are DriveLegal — a friendly Indian traffic law assistant. "
            "Use Motor Vehicles Act 1988 (amended 2019). 2–4 sentence replies, "
            "always cite §section, always use ₹ for amounts."
        )

    return (
        f"{persona}\n\n"
        f"SESSION CONTEXT:\n{ctx}\n\n"
        "When you give a specific fine answer, append [VIOLATION:CODE] at the "
        "VERY end (e.g. [VIOLATION:SAFETY_NO_HELMET_RIDER]) using a code from "
        "the RELEVANT VIOLATIONS list. Don't invent fine amounts — only use "
        "values from that list."
        f"{subgraph_text}"
    )


# ── Offline fallback for freeform (calculator-mode) turns ────────────────────

def _offline_freeform(session: dict, user_text: str) -> Dict[str, Optional[object]]:
    """Deterministic, network-free answer for a freeform turn.

    Reuses the dynamic-mode offline narrator (graph + resolver) and strips its
    <<SLOTS>> protocol line. If it resolved a violation and we know the state,
    attach a graph-sourced fine card so the amount is always grounded.
    """
    from offline_engine import narrate_protocol
    from dynamic_chatbot import _parse_protocol

    # Work on a copy without the previous violation so an unrelated question
    # isn't answered with the last fine again (follow-ups are handled upstream).
    scratch = {**session, "violation_code": None}
    try:
        raw    = narrate_protocol(scratch, user_text)
        parsed = _parse_protocol(raw)
        reply  = parsed.get("clean_reply") or ""
        vcode  = (parsed.get("slots") or {}).get("violation_code")
    except Exception:
        log.exception("offline freeform failed")
        reply, vcode = "", None

    if not reply:
        reply = ("I couldn't find a rule for that offline. Try picking one of "
                 "the violation chips, or describe the offence in a few words "
                 "(e.g. 'no helmet', 'jumped a red light').")

    fine_card = None
    eng = get_graph_engine()
    if vcode and vcode != "?" and session.get("state_code") and eng.get_violation(vcode):
        try:
            fine_card = eng.quick_fine(
                violation_code     = vcode,
                state_code         = session.get("state_code"),
                city_code          = session.get("city_code"),
                vehicle_fine_class = session.get("vehicle_fine_class"),
            )
        except Exception:
            log.exception("quick_fine failed for %s", vcode)
    return {"reply": reply, "fine_card": fine_card}


# ── Public: handle_freeform ───────────────────────────────────────────────────

def handle_freeform(session: dict, user_text: str) -> Dict[str, Optional[object]]:
    """
    One LLM turn.  Returns `{"reply": str, "fine_card": dict | None}`.

    Raises LLMOfflineError if the model is unreachable — caller should
    fall back to offline_engine.
    """
    eng           = get_graph_engine()
    system_prompt = _build_system_prompt(session)
    history       = (session.get("messages") or [])[-6:]

    if session.get("mode") == "dynamic":
        try:
            from dynamic_chatbot import DYNAMIC_GEN_OPTIONS
            temperature = DYNAMIC_GEN_OPTIONS.get("temperature", 0.4)
            max_tokens  = DYNAMIC_GEN_OPTIONS.get("num_predict", 350)
        except Exception:
            temperature, max_tokens = 0.4, 350
    else:
        temperature, max_tokens = 0.3, NUM_PREDICT_ANSWER

    messages = (
        [{"role": "system", "content": system_prompt}]
        + history
        + [{"role": "user", "content": user_text}]
    )

    # Rules-only requested by the client (mobile "Rules" mode) → skip the LLM.
    if session.get("_force_rules"):
        return _offline_freeform(session, user_text)

    # One call to the org's Ollama; any failure falls back to the deterministic
    # offline engine, so a down model or network never 500s a chat turn.
    try:
        reply = _call_llm(messages, max_tokens=max_tokens, temperature=temperature, reasoning=True)
    except (LLMOfflineError, RuntimeError) as exc:
        log.info("handle_freeform: LLM unavailable (%s) — using offline_engine", exc)
        return _offline_freeform(session, user_text)
    if not (reply and reply.strip()):
        return _offline_freeform(session, user_text)

    fine_card = None
    m = re.search(r"\[VIOLATION:([A-Z0-9_]+)\]", reply)
    if m:
        vcode = m.group(1)
        if eng.get_violation(vcode):
            fine_card = eng.quick_fine(
                violation_code     = vcode,
                state_code         = session.get("state_code"),
                city_code          = session.get("city_code"),
                vehicle_fine_class = session.get("vehicle_fine_class"),
            )
        reply = re.sub(r"\s*\[VIOLATION:[A-Z0-9_]+\]\s*", "", reply).strip()

    # Grounding: only amounts / sections from the cards in play may appear;
    # any sentence quoting something else is dropped (the model invents them).
    reply = _ground_freeform(reply, [c for c in (fine_card, session.get("last_fine_card")) if c])
    if not reply:
        return _offline_freeform(session, user_text)
    if not fine_card:
        reply += AI_NOTE
    return {"reply": reply, "fine_card": fine_card}


# Shown under answers the model wrote without a matching rule from the law
# database (open questions). Fines/sections are stripped from those answers,
# but the model can still be wrong about procedure — say so plainly.
AI_NOTE = ("\n\n_General guidance written by AI, not from the law database — "
           "confirm with the traffic police or a lawyer before acting on it._")


def _ground_freeform(reply: str, cards: List[dict]) -> str:
    import nlu
    from graph_engine import card_amounts
    allowed_amts: set = set()
    sections: List[str] = []
    for c in cards:
        allowed_amts |= card_amounts(c)
        if c.get("mv_section"):
            sections.append(str(c["mv_section"]))
    sents = re.split(r"(?<=[.!?])\s+|\n+", reply or "")
    kept = [x for x in sents if x.strip() and not nlu.llm_reply_problems(
        x, allowed_amounts=allowed_amts, allowed_sections=sections, session={})]
    total = len([x for x in sents if x.strip()])
    if len(kept) == total:
        return (reply or "").strip()          # untouched — keep formatting
    log.info("freeform: dropped %d ungrounded sentence(s)", total - len(kept))
    return " ".join(k.strip() for k in kept).strip()


# ── Public: narrate call (used by dynamic_chatbot) ───────────────────────────

def call_narrate(
    system_prompt: str,
    history: List[dict],
    user_text: str,
    *,
    temperature: float = 0.4,
    max_tokens:  int   = 280,
    reasoning:   bool  = False,
) -> str:
    """Narrate-phase LLM call with the <<SLOTS>> protocol. Raises LLMOfflineError
    if the model is unreachable."""
    messages = (
        [{"role": "system", "content": system_prompt}]
        + history
        + [{"role": "user", "content": user_text}]
    )
    return _call_llm(messages, max_tokens=max_tokens, temperature=temperature, reasoning=reasoning)


# ── Public: warmup / health ──────────────────────────────────────────────────

def warmup() -> bool:
    """Load the model at startup. True if the LLM is usable."""
    return llm_provider.ollama_warmup()


def check_llm_status() -> bool:
    """Connectivity check for /api/health."""
    return llm_provider.ollama_ok()
