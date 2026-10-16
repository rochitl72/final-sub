"""
v4 phase 4 — the LLM as a translator INTO the dictionary's language.

When the rules find nothing to analyse in a message (unknown script, slang, typos, odd phrasing),
one short schema-constrained call rewrites it as plain English: same person, same facts, nothing
added. The normal pipeline (dictionary → scene matcher → verifier → reasoner → pricing) then runs
on that English, so every language is handled by one mechanism instead of a lexeme per phrase.

The user sees "I read this as: …" and can correct it. Output is ~20–60 tokens; the prompt is
fixed (cache-friendly) apart from the message itself.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

log = logging.getLogger("drivelegal.scenario")

_SYSTEM = """Rewrite the user's message as short, plain English for an Indian traffic-law assistant.
Keep the same speaker ("I" stays "I"), the same people, vehicles, places, numbers and facts.
Translate any language or script; expand slang ("4 pegs" = "four alcoholic drinks"); fix typos.
Never add facts, guesses, advice or offences that the message does not state.
If the message is not a meaningful sentence (code, gibberish, random symbols), return english as "".
is_traffic: true only if the message is about roads, vehicles, driving, traffic police, challans or road accidents.
Return JSON only."""

_SCHEMA = {"type": "object", "required": ["english", "is_traffic"], "properties": {
    "english": {"type": "string", "maxLength": 300},
    "is_traffic": {"type": "boolean"}}}

_NON_LATIN = re.compile(r"[^\x00-\x7F\u2010-\u2027\u20b9]")


_WORD = re.compile(r"[^\W\d_]{2,}", re.U)


def needs_translation(text: str) -> bool:
    t = (text or "").strip()
    if len(_WORD.findall(t)) < 2:              # code, symbols, a single token: nothing to translate
        return False
    return len(t) >= 3 and (bool(_NON_LATIN.search(t)) or len(t.split()) >= 2)


def faithful(source: str, english: str) -> bool:
    """A translation is about as long as its source; an invented story is much longer."""
    limit = max(12, 3 * len((source or "").split()))
    return 0 < len((english or "").split()) <= limit


def to_english(text: str) -> Optional[dict]:
    """{'english': str, 'is_traffic': bool} or None when no LLM is available."""
    import llm_provider
    msgs = [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": text.strip()[:600]}]
    try:
        if llm_provider.provider() == "ollama":
            raw = llm_provider.ollama_chat(msgs, max_tokens=120, temperature=0.0, purpose="translate", schema=_SCHEMA)
        else:
            import llm_chatbot
            raw = llm_chatbot._call_groq(msgs, max_tokens=120, temperature=0.0, json_mode=True, reasoning=False)
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception as exc:
        log.info("translation unavailable: %s", exc)
        return None
    eng = str(data.get("english") or "").strip()
    if not eng or not faithful(text, eng):
        log.info("translation rejected (empty or not faithful): %r", eng[:80])
        return None
    return {"english": eng[:300], "is_traffic": bool(data.get("is_traffic"))}


def same_meaning_text(a: str, b: str) -> bool:
    """The rewrite changed nothing useful (already plain English)."""
    n = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()  # noqa: E731
    return n(a) == n(b)
