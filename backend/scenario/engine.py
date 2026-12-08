"""
Scenario Engine entry points used by the chatbot.

maybe_handle(session, text) returns a turn payload when the message is a
multi-person / multi-offence / incident story, an answer to the engine's own
question, or an edit to the current scenario ("actually he was 19") —
otherwise None, and the regular single-offence pipeline answers.
"""
from __future__ import annotations

import copy
import logging
import os
import re
from typing import Optional

from . import extract_rules, planner
from .compose import compose
from .reasoner import analyse, signature
from .verifier import verify_merge

log = logging.getLogger("drivelegal.scenario")

_EDIT_RE = re.compile(r"\b(actually|what if|wait|correction|sorry,? (he|she|it|i)|no,? (he|she|it|i))\b|"
                      r"^\s*(he|she|they|my \w+) (was|is|had|has|didn'?t|did not|wasn'?t)\b|"
                      r"\b(no ?one|nobody) (was|got) (hurt|injured)\b|\bthe owner (didn'?t|did not|knew)\b|"
                      r"\bchange (the |my )?vehicle\b|\bmake (it|that) an?\b|\bit'?s actually an?\b", re.I)
_LONG_STORY = 18


def _ctx(session: dict):
    return session.get("state_code"), session.get("city_code"), session.get("city_name")


_QUESTION_START = re.compile(r"^\s*(can|could|is|are|does|do|should|what|how|when|where|why|which|will|would)\b", re.I)
_NARRATIVE = re.compile(r"\b(was|were|got|had|did|caught|stopped|hit|took|borrowed|drove|rode|fined|ran|jumped)\b", re.I)


def _general_question(text: str) -> bool:
    """'can the police check my phone?' — a question about the law, not a story."""
    return bool(_QUESTION_START.match(text)) and not _NARRATIVE.search(text)


def _complex(result: dict, rules: dict, text: str) -> bool:
    if _general_question(text):
        return False
    people = [p for p in result["persons"] if p["findings"]]
    if not people:
        # a crash where someone was hit: answer it here (and ask "Was anyone hurt?")
        # rather than falling back to the generic accident checklist
        return bool(rules["facts"].get("collision") and result.get("conditional"))
    n_find = sum(len(p["findings"]) for p in people) + len(result.get("conditional", []))
    others = [p for p in people if p["actor"].get("relation") != "self"]
    asks = set(rules.get("asks") or [])
    if len(people) >= 2 or n_find >= 2 or others:
        return True
    if "liability" in asks and n_find:
        return True
    if rules["facts"].get("collision") and n_find:
        return True
    return False


def _llm_worth_it(rules: dict, text: str) -> bool:
    words = len(text.split())
    clauses = len(extract_rules._clauses(text))
    return words >= _LONG_STORY and (clauses >= 2 or rules["facts"].get("collision"))


# ── Extraction gate: the LLM only sees genuine stories the rules couldn't fully explain ──
_INJECTION = re.compile(r"\b(ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|prompts?)|system prompt|"
                        r"you are (now )?(dan|a judge|my lawyer|an? ai without)|pretend (you are|to be|you're)|jailbreak|"
                        r"developer mode|print your|reveal your)\b", re.I)
_OFFTOPIC_ASK = re.compile(r"\b(python|javascript|scrap(e|er|ing)|write (me )?(a |an )?(script|code|program|essay|poem|story)|"
                           r"recipe|homework|stock tips?)\b", re.I)
_PREMISE = re.compile(r"\b(waived?|reduced to|by (a )?notification|section \d+\w* says|(is|was) now (rs\.?|₹)|"
                      r"helmets? (are|is) optional)\b", re.I)
_CONDUCT = re.compile(r"\b(no|not|without|didn'?t|did not|don'?t|wasn'?t|expired|lapsed|fake|drunk|drink\w*|daaru|sharab|"
                      r"speed\w*|signal|red light|helmet|seat ?belt|licen[cs]e|permit|insurance|puc|rc|overload\w*|phone|"
                      r"wrong|hit|crash\w*|fled|plate|horn|park\w*|lane|overtak\w*|rac(e|ing)|stunt|tint\w*|taxi|"
                      r"passengers?|goods|tonnes?|carrying|tod)\b", re.I)


def _n(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (s or "").lower())).strip()


def llm_allowed(rules: dict, text: str) -> bool:
    """True only for a real road story with something the rules left unexplained."""
    if _INJECTION.search(text) or _OFFTOPIC_ASK.search(text) or _PREMISE.search(text):
        return False
    if len(text.split()) < 6:
        return False
    from .extract_llm import needs_llm
    return needs_llm(text, rules)


def analyse_text(text: str, *, state_code=None, city_code=None, use_llm: bool = False, llm_call=None) -> dict:
    """Full pipeline without a session (used by evals and tests)."""
    rules = extract_rules.extract(text)
    scn = rules
    if use_llm:
        from . import extract_llm
        llm = extract_llm.extract(text, call=llm_call)
        if llm:
            scn, _ = verify_merge(llm, rules, text)
    result = analyse(scn, state_code=state_code, city_code=city_code)
    q = planner.pick(result)
    return {"scenario": scn, "result": result, "question": q, "rules": rules}


def _render(session: dict, text: str, scn: dict, *, lead: str = "", intent: str = "scenario",
            previous: Optional[list] = None) -> Optional[dict]:
    state, city, city_name = _ctx(session)
    result = analyse(scn, state_code=state, city_code=city)
    if not result["persons"] and not result.get("conditional") and not (scn.get("facts") or {}).get("notes"):
        return None
    q = planner.pick(result, asked=session.get("scenario_asked"))
    if previous is not None:
        diff = _diff(previous, signature(result), result)
        if diff:
            lead = (lead + " " if lead else "") + diff
    reply, payload = compose(result, city_name=city_name, question=q, asks=scn.get("asks") or [], lead=lead)
    cards = [f["card"] for p in result["persons"] for f in p["findings"] if f.get("card")]
    seen, uniq = set(), []
    for c in cards:
        if c["violation_code"] not in seen:
            seen.add(c["violation_code"])
            uniq.append(c)
    if previous:
        # an update: the offence that was just added is the one being asked about
        before = {c for _, c, _, _ in previous}
        uniq = [c for c in uniq if c["violation_code"] not in before] + [c for c in uniq if c["violation_code"] in before]
    session["scenario"] = result["scenario"]
    session["scenario_sig"] = signature(result)
    session["scenario_q"] = q
    session["stage"] = "answered"
    session["last_user_story"] = scn.get("text") or text
    seg = next((v.get("segment") for p in result["persons"] if p["findings"]
                for v in [ (result.get("vehicles") or {}).get(p["actor"].get("vehicle") or "") or {} ] if v.get("segment")), None)
    if seg:
        session["vehicle_segment"] = seg
        try:
            from .kb import get_kb
            session["vehicle_fine_class"] = get_kb().fine_class(seg)
        except Exception:
            pass
    if uniq:
        session["violation_code"] = uniq[0]["violation_code"]
        session["last_fine_card"] = uniq[0]
        session["card_history"] = (session.get("card_history") or []) + uniq[1:]
    session.setdefault("messages", []).append({"role": "user", "content": text})
    session["messages"].append({"role": "assistant", "content": reply})
    payload["source"] = scn.get("source")
    chips = [{"id": c["id"], "label": c["label"]} for c in (q or {}).get("chips", [])] or None
    return {"intent": intent, "reply": reply, "fine_card": uniq[0] if uniq else None,
            "fine_cards": uniq, "chips": chips,
            # One tap answers the question (radio, not checkboxes).
            "selection_mode": "single" if chips else None,
            # An update rewrites the previous answer in place instead of adding
            # a second, near-identical one under it.
            "replace_last": intent == "scenario_update",
            "allow_text": True, "scenario": payload, "detail_table": None, "explanation": None}


def _diff(before: list, after: list, result: dict) -> str:
    b = {(a, c) for a, c, _, _ in before}
    a_ = {(a, c) for a, c, _, _ in after}
    added, removed = a_ - b, b - a_
    if not added and not removed:
        return "Updated — the charges stay the same."
    actors = result["actors"]
    from .kb import get_kb
    kb = get_kb()

    def fmt(pairs):
        return "; ".join(f"{kb.name(c)} ({planner.who(actors.get(aid)) if aid in actors else 'removed person'})"
                         for aid, c in sorted(pairs))
    bits = []
    if added:
        bits.append(f"**Now applies:** {fmt(added)}.")
    if removed:
        bits.append(f"**No longer applies:** {fmt(removed)}.")
    return "Updated. " + " ".join(bits)


def _apply_edit(scn: dict, text: str) -> bool:
    """Fold a correction ("actually he was 19", "no one was hurt") into the scenario."""
    delta = extract_rules.extract(text)
    changed = False
    actors = scn.get("actors", [])
    others = [a for a in actors if a.get("relation") != "self"]
    me = next((a for a in actors if a.get("relation") == "self"), None)
    low = text.lower()
    target = None
    m = re.search(r"\bmy (\w+)\b", low)
    if m:
        target = next((a for a in others if a.get("relation") == m.group(1)), None)
    if target is None and re.search(r"\b(he|she|him|her|they)\b", low):
        # most recently described driver-like person who isn't the user
        target = next((a for a in reversed(others) if set(a.get("roles") or []) & {"driver", "rider"}
                       and not a.get("is_victim")), None) \
            or next((a for a in reversed(others) if not a.get("is_victim")), None) \
            or (others[-1] if others else None)
    if target is None and re.search(r"\b(i|me|my)\b", low):
        target = me
    age = re.search(r"\b(\d{1,2})\b(?:\s*(?:years?|yrs?)(?:\s*old)?)?", low)
    if target and age and re.search(r"\b(was|is|aged|age|years?|old)\b", low):
        target["age"] = int(age.group(1))
        changed = True
    if target:
        for da in delta["actors"]:
            if da.get("licence"):
                target["licence"] = da["licence"]
                changed = True
                break
        if re.search(r"\b(had|has|with) (a |his |her |my )?(valid )?(driving )?licen[cs]e\b", low) and not re.search(r"\b(no|not|n't)\b", low):
            target["licence"] = "valid"
            changed = True
    facts = scn.setdefault("facts", {})
    for k in ("outcome", "fled", "owner_permitted", "speed_over_pct", "zone", "time"):
        v = delta["facts"].get(k)
        if v is not None and v != facts.get(k) and not (k == "outcome" and v == "none" and not re.search(r"\b(hurt|injur)", low)):
            facts[k] = v
            changed = True
    if re.search(r"\b(no ?one|nobody) (was|got) (hurt|injured)\b", low):
        facts["outcome"] = "damage" if facts.get("collision") else "none"
        changed = True
    if re.search(r"\bthe owner (didn'?t|did not) know\b|\bwithout (asking|permission)\b", low):
        facts["owner_permitted"] = False
        changed = True
    # "change the vehicle to an auto" / "make it a van" / "it's actually a truck": swap
    # self's vehicle to the named type and let the normal render pipeline re-price it —
    # no special-casing per offence, the reasoner already prices by vehicle segment.
    vm = re.search(r"\b(?:change (?:the |my )?vehicle (?:to|into)|make (?:it|that)|it'?s actually)\s+(?:an?\s+)?([a-z][a-z\-]{2,20})\b", low)
    if vm and me is not None and me.get("vehicle"):
        new_seg = extract_rules._vehicle_segment(vm.group(1))
        if new_seg:
            veh = next((v for v in scn.get("vehicles") or [] if v.get("id") == me["vehicle"]), None)
            if veh and veh.get("segment") != new_seg:
                veh["segment"] = new_seg
                veh["label"] = vm.group(1)
                changed = True
    return changed


_GENERAL_Q = re.compile(r"^\s*(can|is|are|does|do|should|will|would|could|what|how|why|when|who|which|where)\b", re.I)
# A question clause tucked after scene-setting ("My friend is 18 — can he carry a
# pillion?") is still a question about the law, not a narrated incident: catch the
# same leading words when they start a later clause and the sentence ends in "?".
_GENERAL_Q_MID = re.compile(r"[,;:\u2014\u2013-]\s*(can|is|are|does|do|should|will|would|could|what|how|why|when|who|which|where)\b[^?]*\?\s*$", re.I)
_FINE_WORDS = re.compile(r"\b(fine|fines|penalty|challan|punishment|how much|kitna)\b", re.I)
_STORY_MARK = re.compile(r"\b(i was|i got|i drove|i rode|i jumped|i had|i didn'?t|i forgot|caught me|stopped me|"
                         r"my \w+ (was|drove|rode|got|had|took)|we were)\b", re.I)


def _is_general_question(text: str) -> bool:
    """'Can the police check my phone?' is a question about the law, not a story to charge."""
    text = text or ""
    is_q = bool(_GENERAL_Q.search(text)) or bool(_GENERAL_Q_MID.search(text))
    return is_q and not _FINE_WORDS.search(text) and not _STORY_MARK.search(text)


def _story_result(result: dict, scn: dict) -> bool:
    """v3: one engine — any message where the rules found a definite offence (or a
    note) goes through the case-file path, not only 'complex' multi-person stories."""
    if _is_general_question(scn.get("text") or ""):
        return False
    has_findings = any(p.get("findings") for p in result.get("persons") or [])
    return has_findings or bool((scn.get("facts") or {}).get("notes"))


# ── add_fact: "and he also didn't have insurance" / "also forgot seatbelt" ──
_ADD_FACT_RE = re.compile(r"^\s*(and|also|plus|oh and|moreover|besides)\b|\balso\b|\b(as well|too)\s*[.!?]?\s*$", re.I)
_PRONOUN_OTHER = re.compile(r"\b(he|she|him|her|his|they|them)\b", re.I)
_PRONOUN_SELF = re.compile(r"\b(i|i'm|im|i was|me|my|myself)\b", re.I)


def _add_facts(scn: dict, text: str) -> bool:
    """Fold the offences in a follow-up message into the existing case, attributing
    them to the person the pronoun points at. Returns False if nothing was added."""
    delta = extract_rules.extract(text)
    new_events = [e for e in delta.get("events") or [] if e.get("offences")]
    if not new_events and re.search(r"\b(either|neither|too|as well|same|also)\b", text, re.I) and scn.get("events"):
        # "and my friend in the back seat didn't either": the same offence, for the person named
        last = scn["events"][-1]
        codes = list(last.get("offences") or [])
        back = re.search(r"\b(back|rear|behind|pillion|passenger)\b", text, re.I)
        codes = [("SAFETY_NO_SEATBELT_PASSENGER" if back and c == "SAFETY_NO_SEATBELT_DRIVER" else
                  "SAFETY_NO_HELMET_PILLION" if back and c == "SAFETY_NO_HELMET_RIDER" else c) for c in codes]
        km = re.search(r"\bmy\s+(friend|brother|sister|wife|husband|son|daughter|cousin|colleague|father|mother)\b", text, re.I)
        if km and codes:
            rel = km.group(1).lower()
            actors = scn.setdefault("actors", [])
            who = next((a for a in actors if a.get("relation") == rel), None)
            if who is None:
                host = next((a for a in actors if a.get("id") == last.get("actor")), {})
                who = {"id": f"A{len(actors) + 1}", "label": f"Your {rel}", "relation": rel,
                       "roles": ["passenger" if back and "SEATBELT" in codes[0] else "pillion" if back else []][0:1] if back else [],
                       "age": None, "licence": None, "is_victim": False, "vehicle": host.get("vehicle"), "count": 1, "ref": km.group(0)}
                actors.append(who)
            scn["events"].append({"id": f"F{len(scn['events']) + 1}", "actor": who["id"], "vehicle": who.get("vehicle"),
                                  "offences": codes, "text": text})
            scn["text"] = f"{scn.get('text') or ''} {text}".strip()
            return True
    if not new_events:
        return False
    actors = scn.setdefault("actors", [])
    others = [a for a in actors if a.get("relation") != "self" and not a.get("is_victim")]
    me = next((a for a in actors if a.get("relation") == "self"), None)
    target = None
    m = re.search(r"\bmy (\w+)\b", text, re.I)
    if m:
        target = next((a for a in others if a.get("relation") == m.group(1).lower()), None)
    if target is None and _PRONOUN_OTHER.search(text) and others:
        drivers = [a for a in others if set(a.get("roles") or []) & {"driver", "rider"}]
        target = (drivers or others)[-1]
    if target is None and (_PRONOUN_SELF.search(text) or not others):
        target = me
    if target is None:
        drivers = [a for a in actors if set(a.get("roles") or []) & {"driver", "rider"} and not a.get("is_victim")]
        target = drivers[0] if len(drivers) == 1 else me
    if target is None:
        return False
    have = {(e["actor"], c) for e in scn.get("events") or [] for c in e.get("offences") or []}
    added = False
    for e in new_events:
        codes = [c for c in e["offences"] if (target["id"], c) not in have]
        if codes:
            scn.setdefault("events", []).append({"id": f"F{len(scn['events']) + 1}", "actor": target["id"],
                                                 "vehicle": target.get("vehicle"), "offences": codes,
                                                 "text": e.get("text") or text, "may": e.get("may", False)})
            added = True
    notes = (delta.get("facts") or {}).get("notes") or []
    if notes:
        f = scn.setdefault("facts", {})
        f["notes"] = list(dict.fromkeys((f.get("notes") or []) + notes))
        added = True
    if (delta.get("facts") or {}).get("repeat"):
        scn.setdefault("facts", {})["repeat"] = True
        added = True
    if added:
        scn["text"] = f"{scn.get('text') or ''} {text}".strip()
    return added


def maybe_handle(session: dict, text: str) -> Optional[dict]:
    text = (text or "").strip()
    if not text:
        return None
    use_llm = not session.get("_force_rules")

    # 0. v3 guardrails and case follow-ups — deterministic, no LLM.
    from . import guards
    g = guards.respond(session, text)
    if g:
        return g
    if session.get("scenario"):
        fu = guards.followup(session, text)
        if fu:
            return fu
    premise = guards.premise_lead(text)

    # 1. Answer to our own question.
    q = session.get("scenario_q")
    if q and session.get("scenario"):
        value = planner.parse_answer(q, text)
        if value is not None:
            scn = copy.deepcopy(session["scenario"])
            planner.apply_answer(scn, q, value)
            session.setdefault("scenario_asked", []).append(f"{q['fact']}@{q.get('subject')}")
            label = next((c["label"] for c in q.get("chips", []) if c.get("value") == value), None) or text
            return _render(session, text, scn, intent="scenario_update", previous=session.get("scenario_sig"),
                           lead=f"**{q.get('question') or 'Answer'}** → {label}.")

    # 2. A correction to the current scenario.
    if session.get("scenario") and _EDIT_RE.search(text):
        scn = copy.deepcopy(session["scenario"])
        if _apply_edit(scn, text):
            return _render(session, text, scn, intent="scenario_update", previous=session.get("scenario_sig"))

    # 2b. More facts about the same case ("and he also didn't have insurance").
    if _ADD_FACT_RE.search(text):
        if session.get("scenario"):
            scn = copy.deepcopy(session["scenario"])
            if _add_facts(scn, text):
                return _render(session, text, scn, intent="scenario_update", previous=session.get("scenario_sig"))
        elif any(m.get("role") == "user" for m in session.get("messages") or []):
            return None              # an older single-offence answer: the regular pipeline accumulates it

    # 3. A new story (priced where it happened, if the story names the place).
    guards.place_in_story(session, text)
    rules = extract_rules.extract(text)
    state, city, _ = _ctx(session)
    try:
        rules_result = analyse(rules, state_code=state, city_code=city)
    except Exception:
        log.exception("scenario reasoner failed on rules extraction")
        return None
    complex_ = _complex(rules_result, rules, text)
    scn = rules
    use_llm = use_llm and llm_allowed(rules, text)
    if use_llm and _async_mode():
        # Slow self-hosted model: answer from rules now, let the LLM refine the
        # same answer in the background (the app polls /updates).
        # "answered" = the rules already put a case on screen (multi-person or a definite offence)
        _start_refinement(session, text, rules, complex_ or _story_result(rules_result, rules))
        if not _story_result(rules_result, rules):
            if premise:
                return guards._envelope(session, text, premise + guards.premise_reference(session, text), "premise")
            return None                      # nothing to analyse: the regular pipeline answers
        session["scenario_asked"] = []
        try:
            out = _render(session, text, scn, lead=premise or "")
        except Exception:
            log.exception("scenario render failed")
            return None
        if out is not None:
            out["refining"] = True
        return out
    if use_llm:
        from . import extract_llm
        llm = extract_llm.extract_gaps(text, rules)
        if llm:
            scn, rep = verify_merge(llm, rules, text)
            log.info("verifier: %s", rep)
            try:
                complex_ = complex_ or _complex(analyse(scn, state_code=state, city_code=city), scn, text)
            except Exception:
                log.exception("scenario reasoner failed on LLM extraction")
                scn = rules
    if not (complex_ and not _is_general_question(text) or _story_result(rules_result, scn)):
        if premise:
            return guards._envelope(session, text, premise + guards.premise_reference(session, text), "premise")
        return None
    session["scenario_asked"] = []
    try:
        return _render(session, text, scn, lead=premise or "")
    except Exception:
        log.exception("scenario render failed")
        return None


def picked_case_turn(session: dict, *, violation_code: str,
                     vehicle_segment: Optional[str] = None,
                     vehicle_use: Optional[str] = None) -> Optional[dict]:
    """Case Builder's pick-based entry point (no narrative text at all): build
    a minimal scenario straight from the offence + vehicle the citizen picked
    and hand it to the SAME _render() pipeline every other entry point uses.

    Why this exists: the picker flow only ever asked about 3 hand-coded facts
    (age / licence / repeat, see driver_context_turn above) because that
    function bails out when `session["last_user_story"]` is empty — which it
    always is for a pure pick (no typed story). Calling _render() here, even
    on a scenario with no narrative text, sets last_user_story as a side
    effect, so the EXISTING driver_context_turn checklist starts working for
    picked cases too. It also surfaces the Scenario Engine's own conditional
    question (planner.pick()) for whatever the picked offence specifically
    depends on — e.g. "did the driver flee the scene" for a hit-and-run pick,
    or "was it day or night" for a no-headlights-at-night pick — the same
    question-and-chip-answer loop (chip_answer_turn) the chat/describe flows
    already use, instead of a second hand-rolled question list.

    Returns None (silently) for a code the KB doesn't know, or if nothing
    renders — callers should treat None as "nothing extra to ask", not as an
    error, and keep showing their own already-computed fine card."""
    from .kb import get_kb
    if not violation_code or not get_kb().exists(violation_code):
        return None
    actor = {"id": "A1", "label": "You", "relation": "self", "roles": ["driver"], "age": None,
             "licence": None, "is_victim": False, "vehicle": "V1", "count": 1, "ref": "self"}
    vehicle = {"id": "V1", "segment": vehicle_segment, "use": vehicle_use, "owner": None,
               "occupants": None, "label": ""}
    event = {"id": "E1", "actor": "A1", "vehicle": "V1", "offences": [violation_code], "text": ""}
    scn = {"source": "picker", "actors": [actor], "vehicles": [vehicle], "events": [event],
           "facts": {"outcome": None, "fled": None, "collision": False, "speed_over_pct": None,
                     "zone": None, "time": None, "owner_permitted": None},
           "asks": [], "text": ""}
    session["scenario_asked"] = []
    try:
        return _render(session, "", scn, lead="", intent="scenario_picked")
    except Exception:
        log.exception("picked-case render failed")
        return None


def driver_context_turn(session: dict, *, repeat: bool, minor: bool, no_licence: bool) -> Optional[dict]:
    """The legacy single-offence flow asks a checkbox question (repeat / no
    licence / under 18). When any box is ticked, re-run the whole story through
    the Scenario Engine so the answer becomes a proper person-by-person
    breakdown (e.g. under 18 → the guardian is charged under s.199A) instead of
    a hedged one-liner bolted onto the old card."""
    story = (session.get("last_user_story") or "").strip()
    if not story or not (repeat or minor or no_licence):
        return None
    extra = []
    if minor:
        extra.append("I am 16 years old.")
    if no_licence and not minor:
        extra.append("I don't have a valid driving licence.")
    text = story.rstrip(". ") + ". " + " ".join(extra) if extra else story
    rules = extract_rules.extract(text)
    if repeat:
        rules.setdefault("facts", {})["repeat"] = True
    session["scenario_asked"] = []
    lead_bits = []
    if minor:
        lead_bits.append("under 18")
    if no_licence and not minor:
        lead_bits.append("no valid licence")
    if repeat:
        lead_bits.append("repeat offence")
    lead = "Updated with what you ticked (" + ", ".join(lead_bits) + ")."
    try:
        out = _render(session, text, rules, lead=lead, intent="scenario_update")
    except Exception:
        log.exception("driver-context scenario render failed")
        return None
    if out is not None:
        session["last_user_story"] = story          # keep the user's own words
    return out


def chip_answer_turn(session: dict, chip_ids: list) -> Optional[dict]:
    """Checkbox/radio submission for the Scenario Engine's own question.
    Returns None when the ids don't belong to the pending scenario question."""
    q = session.get("scenario_q")
    if not q or not session.get("scenario"):
        return None
    labels = [c["label"] for c in q.get("chips", []) if c["id"] in set(chip_ids or [])]
    if not labels:
        return None
    # If several were ticked, the most serious option wins (chips are ordered
    # least → most serious).
    return maybe_handle(session, labels[-1])


# ── Describe-and-review: Case Builder's free-text entry point ──────────────
# Lets a citizen type/speak their story, see what we understood (who's
# involved, what vehicle, which offences we detected) and correct it BEFORE
# we commit to an answer — instead of maybe_handle()'s usual behaviour of
# extracting and answering in the same turn. The draft lives only in
# session["_draft_scenario"]/["_draft_text"] until describe_commit() renders
# it for real via the same _render() every other entry point uses, so
# FineCard/ScenarioCards downstream need no changes at all.

def _describe_summary(scn: dict) -> dict:
    """Translate the engine's internal scenario dict into the small,
    frontend-friendly shape the Case Builder's review screen renders —
    keeps the complex actor/vehicle/event grammar out of the client."""
    from .kb import get_kb
    kb = get_kb()
    vehicles_by_id = {v["id"]: v for v in (scn.get("vehicles") or [])}
    actors = scn.get("actors") or []
    actors_out = []
    for a in actors:
        v = vehicles_by_id.get(a.get("vehicle"))
        actors_out.append({
            "id": a["id"],
            "label": a.get("label") or a.get("relation") or "Person",
            "relation": a.get("relation"),
            "roles": a.get("roles") or [],
            "age": a.get("age"),
            "licence": a.get("licence"),
            "is_victim": bool(a.get("is_victim")),
            "vehicle": {"id": v["id"], "segment": v.get("segment"), "label": v.get("label")} if v else None,
        })
    events_out = []
    for e in (scn.get("events") or []):
        if not e.get("offences"):
            continue
        actor = next((a for a in actors if a["id"] == e.get("actor")), None)
        events_out.append({
            "id": e["id"],
            "actor_id": e.get("actor"),
            "actor_label": (actor or {}).get("label") or (actor or {}).get("relation") or "Someone",
            "offences": [{"code": c, "name": kb.name(c)} for c in (e.get("offences") or [])],
            "text": e.get("text"),
        })
    facts = scn.get("facts") or {}
    facts_out = {k: v for k, v in facts.items() if v not in (None, False, [], "")}
    return {
        "actors": actors_out,
        "events": events_out,
        "facts": facts_out,
        "text": scn.get("text") or "",
        "has_content": bool(events_out) or len([a for a in actors_out if a["relation"] != "self"]) > 0,
    }


def describe(session: dict, text: str) -> Optional[dict]:
    """Extract a draft scene from free text WITHOUT committing it. Never
    touches session["scenario"]/["messages"] — those only change on
    describe_commit(), exactly like every other entry point in this file."""
    text = (text or "").strip()
    if not text:
        return None
    scn = extract_rules.extract(text)
    session["_draft_scenario"] = scn
    session["_draft_text"] = text
    session.pop("_draft_dismissed", None)
    return _describe_summary(scn)


def _event_signature(scn: dict, event: dict) -> tuple:
    """A stable-ish fingerprint for a detected offence that survives a full
    re-extraction (which mints fresh actor/event ids) — actor relation +
    the offence codes, both order-independent."""
    actors = {a["id"]: a for a in (scn.get("actors") or [])}
    relation = (actors.get(event.get("actor")) or {}).get("relation") or event.get("actor")
    return (relation, tuple(sorted(event.get("offences") or [])))


def describe_update(session: dict, *, add_text: Optional[str] = None,
                    remove_event_ids: Optional[list] = None) -> Optional[dict]:
    """Apply a review-screen edit to the current draft: drop offences the
    citizen says are wrong, and/or fold in a correction or extra fact via
    the SAME merge logic maybe_handle() already uses for mid-chat edits
    (_apply_edit / _add_facts) — reusing tested code rather than inventing a
    second way to parse a correction."""
    scn = session.get("_draft_scenario")
    if scn is None:
        return None
    dismissed = set(tuple(sig) for sig in (session.get("_draft_dismissed") or []))
    if remove_event_ids:
        keep_out = set(remove_event_ids)
        for e in (scn.get("events") or []):
            if e["id"] in keep_out:
                dismissed.add(_event_signature(scn, e))
        scn["events"] = [e for e in (scn.get("events") or []) if e["id"] not in keep_out]
    add_text = (add_text or "").strip()
    if add_text:
        changed = _apply_edit(scn, add_text)
        if not changed:
            changed = _add_facts(scn, add_text)
        if not changed:
            # Neither recognised shape matched — safest path is to re-run the
            # full extractor on the combined story so the correction is never
            # silently dropped on the floor. A full re-extraction mints fresh
            # event/actor ids, so a citizen's earlier "that's not right" tap
            # would otherwise silently come back — re-apply it by signature.
            combined = (session.get("_draft_text") or "").rstrip(". ") + ". " + add_text
            scn = extract_rules.extract(combined)
            session["_draft_text"] = combined
        session["_draft_scenario"] = scn
    if dismissed:
        scn["events"] = [e for e in (scn.get("events") or [])
                         if _event_signature(scn, e) not in dismissed]
    session["_draft_dismissed"] = [list(sig) for sig in dismissed]
    return _describe_summary(scn)


def describe_commit(session: dict) -> Optional[dict]:
    """Render the (possibly edited) draft for real, via the same _render()
    every other scenario entry point uses — so FineCard/ScenarioCards/chips
    on the frontend need no special-casing for where the scenario came from."""
    scn = session.get("_draft_scenario")
    text = session.get("_draft_text") or ""
    if scn is None:
        return None
    session["scenario_asked"] = []
    try:
        out = _render(session, text, scn, intent="scenario")
    except Exception:
        log.exception("describe_commit render failed")
        return None
    session.pop("_draft_scenario", None)
    session.pop("_draft_text", None)
    session.pop("_draft_dismissed", None)
    return out


# ── Background refinement (slow self-hosted LLMs) ───────────────────────────
import threading as _threading

_refine_lock = _threading.Lock()


def _async_mode() -> bool:
    """Rules answer first, LLM refines in the background. Default ON for every
    provider: even a ~8s model call is a bad perceived-latency experience
    compared to the rules answer, which is ready in milliseconds. Set
    LLM_ASYNC_EXTRACT=0 to force the old synchronous (LLM-blocks-the-reply)
    behavior if ever needed for debugging."""
    m = os.environ.get("LLM_ASYNC_EXTRACT", "").strip().lower()
    if m in ("1", "true", "yes"):
        return True
    if m in ("0", "false", "no"):
        return False
    return True


_SESSION_LOCKS: dict = {}
_SESSION_LOCKS_GUARD = _threading.Lock()


def session_lock(session: dict):
    """One re-entrant lock per conversation: a user turn and a background refinement
    never write to the same session at the same time."""
    key = session.get("session_id") or id(session)
    with _SESSION_LOCKS_GUARD:
        lk = _SESSION_LOCKS.get(key)
        if lk is None:
            lk = _SESSION_LOCKS[key] = _threading.RLock()
    return lk


def _start_refinement(session: dict, text: str, rules: dict, rules_answered: bool) -> None:
    seq = session.get("_turn_seq", 0)
    session["_refining"] = True
    vc_before = session.get("violation_code")

    def job():
        upd = None
        try:
            from . import extract_llm
            llm = extract_llm.extract_gaps(text, rules)
            if llm:
                scn2, rep = verify_merge(llm, rules, text)
                log.info("verifier: %s", rep)
                if not rep["accepted"]:
                    return                          # nothing new survived — the rules answer stands
                # keep what the regular pipeline matched for this same message (add, never replace)
                vc_now = session.get("violation_code")
                have = {c for e in scn2.get("events") or [] for c in e.get("offences") or []}
                if not rules_answered and vc_now and vc_now != vc_before and vc_now not in have:
                    doer = next((a for a in scn2.get("actors") or [] if set(a.get("roles") or []) & {"driver", "rider"}
                                 and not a.get("is_victim")), None) or next(
                        (a for a in scn2.get("actors") or [] if a.get("relation") == "self"), None)
                    if doer:
                        scn2.setdefault("events", []).append({"id": "P1", "actor": doer["id"], "vehicle": doer.get("vehicle"),
                                                              "offences": [vc_now], "text": text[:160], "source": "pipeline"})
                state, city, _ = _ctx(session)
                res2 = analyse(scn2, state_code=state, city_code=city)
                with session_lock(session), _refine_lock:
                    if session.get("_turn_seq", 0) != seq:
                        return                      # the user moved on — never overwrite a newer answer
                    if rules_answered:
                        if signature(res2) != session.get("scenario_sig"):
                            upd = _render(session, text, scn2, intent="scenario_update",
                                          previous=session.get("scenario_sig"),
                                          lead="Checked in more detail.")
                    elif _complex(res2, scn2, text) or _story_result(res2, scn2):
                        # the rules found nothing, the verified LLM patch did: replace the instant
                        # "which area?" answer with the case (v4 fix — was dropped for single offences)
                        session["scenario_asked"] = []
                        upd = _render(session, text, scn2, lead="Checked in more detail.")
                    if upd is not None:
                        upd["replace_last"] = True
                        session.setdefault("_updates", []).append(upd)
        except Exception:
            log.exception("background refinement failed")
        finally:
            if session.get("_turn_seq", 0) == seq:
                session["_refining"] = False

    _threading.Thread(target=job, name="scenario-refine", daemon=True).start()


def take_updates(session: dict) -> list:
    with _refine_lock:
        ups = session.pop("_updates", None) or []
    return ups
