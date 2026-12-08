"""
Verifier — the LLM proposes, code decides.

The rules extraction is the base case. An LLM extraction may only ADD to it, and
every addition must pass deterministic checks:

  1. People are locked. An LLM person is mapped onto a rules person by relation,
     label words or role; a third party can never become "You", and an offence the
     rules already attributed to someone is never moved to someone else.
  2. Evidence. A new offence needs an evidence span that is really in the user's
     words, and that span must point to the offence (retrieval agrees, or the
     offence's own cue words appear in it).
  3. Cue words for serious codes. Drunk driving, fake plates, criminal hurt,
     distraction, toll evasion … need their trigger words in the evidence.
  4. No removals. Nothing the rules found is dropped by the LLM.
  5. A cap on how much a single proposal may add.

Anything that fails is dropped; the rules answer stands. `verify_merge` returns
(scenario, report) where report lists accepted and rejected proposals.
"""
from __future__ import annotations

import copy
import re
from typing import Dict, List, Optional, Tuple

from .kb import get_kb

MAX_NEW_OFFENCES = 3          # per proposal
MAX_NEW_PER_EVENT = 2

# Codes that need explicit words in the user's own sentence before an LLM may add them.
_CUES: List[Tuple[str, re.Pattern]] = [
    ("IMPAIRED_DRUNK", re.compile(r"\b(drunk|drink\w*|alcohol|liquor|beer|whisky|peg|daaru|daru|sharab|nash[ae]|tight|boozed?)\b", re.I)),
    ("IMPAIRED_DRUGS", re.compile(r"\b(drug|ganja|weed|high on|stoned|narcotic)\w*\b", re.I)),
    ("MOD_FAKE_NUMBER_PLATE", re.compile(r"\b(fake|forged|copied|duplicate|false|someone else'?s)\b.{0,20}\b(plate|number)\b", re.I)),
    ("MOD_FANCY_NUMBERPLATE", re.compile(r"\b(fancy|stylish|stylised|design\w*|illegible|unreadable|broken|damaged|cracked)\b.{0,25}\b(plate|number)\b|\b(plate|number)\b.{0,25}\b(fancy|broken|damaged|illegible|unreadable)\b", re.I)),
    ("MOD_HSRP", re.compile(r"\b(hsrp|high[- ]security)\b", re.I)),
    ("CRIM_", re.compile(r"\b(hit|hurt|injur\w*|knocked|ran over|died|dead|killed|bleed\w*)\b", re.I)),
    ("ACC_CAUSING_DEATH", re.compile(r"\b(died|dead|death|killed|fatal)\b", re.I)),
    ("DIST_EATING_GROOMING", re.compile(r"\b(eat\w*|food|snack|makeup|make-up|shav\w*|groom\w*|comb\w*)\b", re.I)),
    ("DIST_MOBILE_USE", re.compile(r"\b(phone|mobile|call\w*|text\w*|whatsapp|scroll\w*)\b", re.I)),
    ("DIST_HEADPHONES", re.compile(r"\b(headphone|earphone|earbud|airpod)\w*\b", re.I)),
    ("TOLL_EVASION", re.compile(r"\b(evad\w*|skip\w*|jump\w*|broke|without paying|didn'?t pay)\b.{0,25}\btoll\b|\btoll\b.{0,25}\b(evad\w*|without paying|barrier)\b", re.I)),
    ("FASTAG_", re.compile(r"\bfast ?tag\b", re.I)),
    ("SAFETY_NO_ADAS", re.compile(r"\badas\b", re.I)),
    ("SPEED_", re.compile(r"\b(speed\w*|fast|kmph|km/?h|kph|\d{2,3}\s*in\s*(a|an)?\s*\d{2,3})\b", re.I)),
    ("DANGER_RACING", re.compile(r"\b(rac(e|ing)|drag)\b", re.I)),
    ("NOISE_", re.compile(r"\b(horn|honk\w*|silencer|loud)\b", re.I)),
    ("PARK_", re.compile(r"\b(park\w*|left (it|the|my|his|her)|stopped on|towed)\b", re.I)),
    ("DIR_", re.compile(r"\b(wrong (side|way)|one[- ]way|u[- ]turn|no[- ]entry|lane|overtak\w*|cut)\b", re.I)),
    ("OVERLOAD_", re.compile(r"\b(overload\w*|over ?weight|excess|extra|too many|\d+ (people|passengers|persons|tonnes?|tons?))\b", re.I)),
    ("COMM_", re.compile(r"\b(permit|taxi|cab|commercial|fare|meter|badge|aggregator|passengers?)\b", re.I)),
]

# The user as the DOER: a subject pronoun, not a possessive ("my brother drove" is not the user driving).
_FIRST_PERSON = re.compile(r"\b(i|i'm|im|i've|i was|me|myself|main|maine|mai|mujhe)\b", re.I)
# Offences the reasoner derives from facts (age, injury, fleeing, ownership): an LLM may
# supply the FACTS, never these codes directly.
_DERIVED = {"DOC_UNDERAGE", "JUV_MINOR_DRIVING", "DOC_UNAUTHORIZED_USE_VEHICLE", "ACC_HIT_AND_RUN",
            "ACC_HIT_AND_RUN_RELATED", "ACC_NOT_REPORT", "ACC_CAUSING_DEATH", "CRIM_HURT_RASH_NEGLIGENT",
            "CRIM_RASH_DRIVING_PUBLIC_WAY", "DOC_TAKING_VEHICLE_WITHOUT_AUTH"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (s or "").lower())).strip()


def _in_story(span: str, story_n: str) -> bool:
    """The evidence must be the user's words (allowing light paraphrase: 70% of its words in order-free form)."""
    sn = _norm(span)
    if not sn:
        return False
    if sn in story_n:
        return True
    words = [w for w in sn.split() if len(w) > 2]
    if not words:
        return False
    hit = sum(1 for w in words if re.search(rf"\b{re.escape(w)}\b", story_n))
    return hit / len(words) >= 0.7


def _cue_ok(code: str, evidence: str) -> bool:
    for prefix, rx in _CUES:
        if code.startswith(prefix):
            return bool(rx.search(evidence or ""))
    return True


def _supported(code: str, evidence: str) -> bool:
    kb = get_kb()
    try:
        cands = set(kb.candidates(evidence, 10))
    except Exception:
        cands = set()
    return code in cands or any(code.startswith(p) for p, _ in _CUES) and _cue_ok(code, evidence)


def _words(label: str) -> set:
    return set(re.findall(r"[a-z]+", (label or "").lower())) - {"the", "your", "a", "an", "my", "his", "her", "their"}


def _map_actor(la: dict, base_actors: List[dict]) -> Optional[dict]:
    """Which rules person is this LLM person? None = genuinely new."""
    rel = (la.get("relation") or "other").lower()
    if rel == "self":
        return next((a for a in base_actors if a.get("relation") == "self"), None)
    if rel not in ("other", ""):
        m = [a for a in base_actors if a.get("relation") == rel]
        if len(m) == 1:
            return m[0]
    lw = _words(la.get("label")) | _words(la.get("ref"))
    for a in base_actors:
        if a.get("relation") == "self":
            continue
        if lw & (_words(a.get("label")) | _words(a.get("ref")) | {a.get("relation") or ""}):
            return a
    roles = set(la.get("roles") or [])
    same_role = [a for a in base_actors if a.get("relation") != "self" and roles & set(a.get("roles") or [])]
    if len(same_role) == 1:
        return same_role[0]
    return None


def verify_merge(llm: Optional[dict], rules: dict, text: str) -> Tuple[dict, dict]:
    """Rules case + the LLM additions that pass every check."""
    base = copy.deepcopy(rules)
    report: Dict[str, list] = {"accepted": [], "rejected": []}
    if not llm:
        return base, report
    story_n = _norm(text)
    base.setdefault("actors", [])
    base.setdefault("events", [])
    base.setdefault("vehicles", [])
    rules_codes: Dict[str, str] = {}          # code → rules actor id
    for e in base["events"]:
        for c in e.get("offences") or []:
            rules_codes.setdefault(c, e["actor"])

    # 1. people: map every LLM person onto a rules person (or keep as new, if it is in the story)
    id_map: Dict[str, str] = {}
    for la in llm.get("actors") or []:
        tgt = _map_actor(la, base["actors"])
        if tgt is None:
            if (la.get("relation") or "") == "self":
                continue
            if not _in_story(la.get("ref") or la.get("label") or "", story_n):
                report["rejected"].append(("person", la.get("label"), "not in the story"))
                continue
            new = {k: la.get(k) for k in ("label", "relation", "roles", "age", "licence", "is_victim", "count", "ref")}
            new.update({"id": f"L{la['id']}", "vehicle": None})
            new["relation"] = new.get("relation") if new.get("relation") not in (None, "self") else "other"
            new["_pending"] = True                 # kept only if one of their offences is accepted
            base["actors"].append(new)
            tgt = new
        else:
            # fill what the rules left blank — never overwrite, never change who it is
            if tgt.get("age") is None and la.get("age") is not None and re.search(rf"\b{la['age']}\b", text):
                tgt["age"] = la["age"]
            if tgt.get("licence") is None and la.get("licence"):
                tgt["licence"] = la["licence"]
            for r in la.get("roles") or []:
                if r not in (tgt.get("roles") or []) and r in ("driver", "rider", "pillion", "passenger", "owner"):
                    if not (tgt.get("relation") == "self" and r in ("driver", "rider") and
                            any(set(a.get("roles") or []) & {"driver", "rider"} for a in base["actors"] if a is not tgt)):
                        tgt.setdefault("roles", []).append(r)
        id_map[str(la["id"])] = tgt["id"]

    # 2-5. offences
    added = 0
    for e in llm.get("events") or []:
        actor = id_map.get(str(e.get("actor")))
        ev = e.get("text") or e.get("evidence") or ""
        if not actor:
            report["rejected"].append(("event", e.get("offences"), "unknown person"))
            continue
        if not _in_story(ev, story_n):
            report["rejected"].append(("event", e.get("offences"), "evidence not in the user's words"))
            continue
        actor_obj = next(a for a in base["actors"] if a["id"] == actor)
        if actor_obj.get("relation") == "self" and not _FIRST_PERSON.search(ev) \
                and any(a.get("relation") != "self" for a in base["actors"]):
            report["rejected"].append(("event", e.get("offences"), "would charge the user for someone else's act"))
            continue
        new_here = []
        for c in e.get("offences") or []:
            if c in _DERIVED:
                report["rejected"].append((c, actor, "derived by the reasoner from facts, not proposed directly"))
                continue
            if c in rules_codes:
                if rules_codes[c] != actor:
                    report["rejected"].append((c, actor, "already attributed by the rules to someone else"))
                continue
            if not _cue_ok(c, ev):
                report["rejected"].append((c, ev[:60], "cue words missing"))
                continue
            if not _supported(c, ev):
                report["rejected"].append((c, ev[:60], "evidence doesn't point to this offence"))
                continue
            if added >= MAX_NEW_OFFENCES or len(new_here) >= MAX_NEW_PER_EVENT:
                report["rejected"].append((c, ev[:60], "cap reached"))
                continue
            new_here.append(c)
            added += 1
        if new_here:
            base["events"].append({"id": f"L{e.get('id') or len(base['events']) + 1}", "actor": actor,
                                   "vehicle": actor_obj.get("vehicle"), "offences": new_here, "text": ev[:160],
                                   "source": "llm"})
            actor_obj.pop("_pending", None)
            for c in new_here:
                rules_codes[c] = actor
            report["accepted"].append((actor_obj.get("label"), new_here, ev[:80]))

    base["actors"] = [a for a in base["actors"] if not a.pop("_pending", None)]
    # facts: fill blanks only; outcome and collision stay with the rules reading
    lf, bf = llm.get("facts") or {}, base.setdefault("facts", {})
    for k in ("fled", "owner_permitted", "zone", "time"):
        if bf.get(k) is None and lf.get(k) is not None:
            bf[k] = lf[k]
    base["source"] = "rules+llm" if report["accepted"] else rules.get("source") or "rules"
    return base, report
