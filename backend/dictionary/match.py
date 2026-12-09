"""
v4 scene matcher — the schema dictionary is the contract for offences.

    scn = extract_rules.extract(text)      # people, vehicles, facts, first-pass events
    scn = match.apply(scn)                 # scene equations: generate + gate

1. Scenes   Split the message into clauses; give each clause a DOER (the person it is about)
            and a MODALITY (happened / hypothetical / reported / question / denied).
2. Atoms    For each doer, the atoms that hold in the clauses that HAPPENED.
3. Generate An offence applies to a doer when every atom of its pattern holds for that doer,
            no excluded atom does, and the doer's vehicle fits the pattern's segment/use.
4. Gate     A first-pass offence from similarity retrieval is kept only if its pattern holds
            for its doer — a near-miss ("stopped on the zebra" vs "didn't yield at the zebra")
            or an invented charge is dropped. Explicit lexicon rules and reasoner-derived
            offences are not gated.
5. Scope    Nothing is charged from a clause that is a question, a hypothetical, a claim or a
            denial, and nothing from a non-motor vehicle.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Set

from . import atoms_in, modality_of
from .patterns import PATTERNS

_FIRST = re.compile(r"\b(i|i'm|im|i've|i'd|me|myself|we|main|maine|mai|naan|nan|njan|ami|amar|nenu|naanu|naa|mu|maru|mera|mere)\b|"
                    r"मैं|मैंने|நான்|నేను|ನಾನು|আমি|ഞാൻ", re.I)
_NON_MOTOR = re.compile(r"\b(cycl(e|ing|ist)|bicycle|bi-cycle|walking|on foot|pedestrian)\b", re.I)
_MOTOR = re.compile(r"\b(bike|motorbike|motorcycle|scooter|scooty|car|auto|truck|lorry|bus|van|jeep|tractor|"
                    r"e-?scooter|vehicle|driv\w*|drove|rode)\b", re.I)
_SPLIT = re.compile(r"(?<=[.!?;])\s+|,\s+(?=(?:and|but|then|also|so)\b)|\s+(?:and then|but then|and also|and)\s+(?=(?:i|he|she|they|my|his|her|the)\b(?!\s+both\b))", re.I)


def _clauses(text: str) -> List[str]:
    parts = [p.strip(" ,.") for p in _SPLIT.split(text or "") if p and p.strip(" ,.")]
    return parts or [text]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


def _words(a: dict) -> Set[str]:
    out = set(re.findall(r"[a-z]+", ((a.get("label") or "") + " " + (a.get("ref") or "")).lower()))
    rel = (a.get("relation") or "").lower()
    if rel and rel not in ("self", "other"):
        out.add(rel)
    return out - {"the", "your", "my", "his", "her", "their", "a", "an", "you", "self"}


def _doers(scn: dict, clauses: List[str]) -> List[Optional[dict]]:
    """Which person each clause is about."""
    actors = [a for a in scn.get("actors") or [] if not a.get("is_victim")]
    me = next((a for a in actors if a.get("relation") == "self"), None)
    others = [a for a in actors if a.get("relation") != "self"]
    by_event = {}
    for e in scn.get("events") or []:
        by_event[_norm(e.get("text") or "")] = e["actor"]
    amap = {a["id"]: a for a in actors}
    out: List[Optional[dict]] = []
    prev = None
    last_other = None
    for c in clauses:
        nc = _norm(c)
        doer = None
        named = [a for a in others if _words(a) & set(nc.split())]
        if named and not _FIRST.search(c):
            doer = named[0]                                     # "4 year old … without helmet": about the child
        if doer is None:
            for t, aid in by_event.items():                     # the first pass already placed this clause
                if t and (t in nc or nc in t) and aid in amap:
                    doer = amap[aid]
                    break
        if doer is None and re.match(r"\s*(he|she|they)\b", c, re.I) and last_other:
            doer = last_other                                   # "… but I wore my belt. He had no belt"
        if doer is None:
            if named:
                doer = named[0]
            elif _FIRST.search(c):
                doer = me
        if doer is None:
            doer = prev
        if doer is None and not others and me is not None:
            # Pro-dropped subject (common in Hindi/Telugu/Bengali when the speaker
            # is the only person in the story) and nobody else to attribute it to.
            doer = me
        out.append(doer)
        prev = doer or prev
        if doer is not None and doer is not me:
            last_other = doer
    return out


_ALL_OF_THEM = re.compile(r"\b(neither|both|none|all|each|every one|nobody)\s+(?:of\s+)?(?:them|the\s+(?:two|three|four)|us)\b|"
                          r"\b(?:neither|nobody)\b.{0,20}\b(?:wore|wearing|had)\b", re.I)


_SHARED_ATOMS = {"no_helmet", "no_seatbelt", "no_belt"}
_GEAR_WORD = re.compile(r"\b(helmets?|seat ?belts?|belts?)\b", re.I)


def _occupants_with(scn: dict, doer: Optional[dict]) -> List[dict]:
    """Everyone riding with `doer`: same vehicle, or a pillion/passenger not yet tied to one."""
    if not doer:
        return []
    out = []
    drivers = [x for x in scn.get("actors") or [] if set(x.get("roles") or []) & {"rider", "driver"} and not x.get("is_victim")]
    if not doer.get("vehicle") and set(doer.get("roles") or []) & {"pillion", "passenger"} and len(drivers) == 1:
        doer = {**doer, "vehicle": drivers[0].get("vehicle")}      # a passenger rides in the driver's vehicle
    for a in scn.get("actors") or []:
        if a.get("is_victim") or a.get("relation") == "employer":
            continue
        roles = set(a.get("roles") or [])
        loose = a.get("vehicle") is None and bool(roles & {"pillion", "passenger"})
        if a["id"] == doer["id"] or (roles & {"rider", "driver", "pillion", "passenger"} and
                                     (a.get("vehicle") == doer.get("vehicle") or loose)):
            if loose and doer.get("vehicle"):
                a["vehicle"] = doer["vehicle"]
            out.append(a)
    return out


def _vehicle(scn: dict, actor: Optional[dict]) -> dict:
    if not actor:
        return {}
    return next((v for v in scn.get("vehicles") or [] if v.get("id") == actor.get("vehicle")), {}) or {}


def _fits(p: dict, veh: dict) -> bool:
    seg, use = veh.get("segment"), veh.get("use")
    if p.get("seg") and seg and seg not in p["seg"]:
        return False
    if p.get("use") and use and use not in (p["use"] if isinstance(p["use"], list) else [p["use"]]):
        return False
    return True


_UNMAPPED = object()


def _fact(key: str, scn: dict, actor: dict, veh: dict):
    """Where each pattern fact lives in the extracted case (None = known field, value not stated;
    _UNMAPPED = no extractor field yet, so the condition can't be checked)."""
    facts = scn.get("facts") or {}
    roles = set(actor.get("roles") or [])
    if key == "role":
        if not roles:
            return None
        return next((r for r in ("rider", "driver", "pillion", "passenger", "owner") if r in roles), None)
    if key == "driving":
        return bool(roles & {"driver", "rider"}) if roles else None
    if key == "licence":
        return actor.get("licence")
    if key == "occupants":
        return veh.get("occupants") if veh.get("occupants") is not None else facts.get("occupants")
    if key == "night":
        t = facts.get("time")
        return None if t is None else t == "night"
    if key in ("zone", "speed_over_pct", "fled", "outcome", "owner_permitted"):
        return facts.get(key)
    if key in facts:
        return facts[key]
    return _UNMAPPED


def _facts_ok(p: dict, scn: dict, actor: dict, veh: dict) -> Optional[bool]:
    """True = conditions hold (or can't be checked yet); False = one fails; None = a checkable one is unknown."""
    unknown = False
    for key, want in (p.get("facts") or {}).items():
        op = "eq"
        for suf in ("_in", "_gt", "_lt"):
            if key.endswith(suf):
                key, op = key[: -len(suf)], suf[1:]
        have = _fact(key, scn, actor, veh)
        if have is _UNMAPPED:
            continue
        if have is None:
            unknown = True
            continue
        try:
            if (op == "in" and have not in want) or (op == "gt" and not have > want) or \
               (op == "lt" and not have < want) or (op == "eq" and have != want):
                return False
        except TypeError:
            unknown = True
    return None if unknown else True


def _better_explained(code: str, have: Set[str], actor: dict, scn: dict) -> bool:
    """Another offence's pattern fully holds for this person — so the first-pass code was a
    near-miss of that one (riding on a footpath vs parking on it) and is replaced by it."""
    veh = _vehicle(scn, actor)
    for c, q in PATTERNS.items():
        if c == code or q.get("derived") or not q.get("all"):
            continue
        if _holds(q, have) and _fits(q, veh) \
                and _facts_ok(q, scn, actor, veh) is not False:
            return True
    return False


def _has_general(code: str, p: dict) -> bool:
    """Another pattern covers the same atoms without this one's fact conditions (school-zone
    speeding vs speeding): with the fact unknown, the general offence is the safe reading."""
    atoms = set(p.get("all") or [])
    return bool(atoms) and any(c != code and set(q.get("all") or []) == atoms and not q.get("facts")
                               for c, q in PATTERNS.items())


def _vehicle_decides(code: str, p: dict, veh: dict, scn: dict = None, actor: dict = None) -> bool:
    """The vehicle is unknown and another pattern with the same atoms covers other vehicles:
    the vehicle decides which offence applies, so it must be asked, not guessed.

    But a "competitor" pattern that only LOOKS like it differs by vehicle segment can
    actually be ruled out by a fact we already know about the actor (e.g. driver vs.
    passenger seatbelt share the same atom ["no_seatbelt"] and differ in declared `seg`,
    but are really distinguished by the actor's ROLE — "I was driving and not wearing
    my belt" already tells us the role is driver, so there's nothing to ask). When scn/
    actor are supplied and a competitor's own `facts` conditions are already known and
    resolve to False, it isn't a real competitor and must not trigger a spurious
    vehicle-segment question. See claude/task-b-execution-plan.md Phase 3.5 Item 5 (V26)."""
    if not p.get("seg") or veh.get("segment"):
        return False
    atoms = set(p.get("all") or [])
    for c, q in PATTERNS.items():
        if c == code or set(q.get("all") or []) != atoms or q.get("seg") == p.get("seg"):
            continue
        if q.get("facts") and scn is not None and actor is not None and _facts_ok(q, scn, actor, veh) is False:
            continue
        return True
    return False


def _holds(p: dict, have: Set[str]) -> bool:
    """All atoms of the pattern (or of one of its alternatives) hold, and no excluded atom does."""
    if set(p.get("none") or []) & have:
        return False
    sets = [p.get("all") or []] + list(p.get("alt") or [])
    return any(s_ and set(s_) <= have for s_ in sets)


def _ask(scn: dict, slot: str) -> None:
    asks = scn.setdefault("_ask", [])            # a list: the case file is saved as JSON
    if slot not in asks:
        asks.append(slot)


def apply(scn: dict) -> dict:
    text = scn.get("text") or ""
    facts = scn.setdefault("facts", {})
    clauses = _clauses(text)
    doers = _doers(scn, clauses)
    mods = [modality_of(c) for c in clauses]

    # Scope: non-motor vehicles are outside the Motor Vehicles Act
    if _NON_MOTOR.search(text) and not _MOTOR.search(_NON_MOTOR.sub(" ", text)):
        scn["events"] = [e for e in scn.get("events") or [] if e.get("source") == "lexicon" and not e.get("offences") == []]
        scn["events"] = []
        facts.setdefault("notes", []).append(
            "Bicycles and pedestrians aren't motor vehicles, so Motor Vehicles Act fines don't apply here — "
            "local police or municipal rules may still apply to where you were.")
        return scn

    # Atoms per doer, from clauses that happened
    atoms: Dict[str, Set[str]] = {}
    evidence: Dict[str, Dict[str, str]] = {}
    blocked: Set[str] = set()                                   # clauses that must not produce charges
    me = next((a for a in scn.get("actors") or [] if a.get("relation") == "self" and not a.get("is_victim")), None)
    for c, d, m in zip(clauses, doers, mods):
        if m != "happened":
            blocked.add(_norm(c))
            continue
        if not d:
            continue
        got = atoms_in(c)
        atoms.setdefault(d["id"], set()).update(got)
        for a in got:
            evidence.setdefault(d["id"], {}).setdefault(a, c)
        # "Neither / both / none of them wore a helmet": the predicate belongs to everyone sharing the
        # vehicle (rider AND pillion), not just the person the clause was attributed to.
        if _ALL_OF_THEM.search(c):
            seg = next((x for x in re.split(r",\s*", c) if _ALL_OF_THEM.search(x)), c)
            # the quantifier sentence is about shared gear; the rest of the clause is about the one person
            seg_atoms = {x for x in (atoms_in(seg) | atoms_in(c)) if x in _SHARED_ATOMS} \
                if _GEAR_WORD.search(seg) else atoms_in(seg)
            if seg_atoms:
                for mate in _occupants_with(scn, d):
                    if mate["id"] == d["id"]:
                        continue
                    atoms.setdefault(mate["id"], set()).update(seg_atoms)
                    for a_ in seg_atoms:
                        evidence.setdefault(mate["id"], {}).setdefault(a_, seg)
        # Compound subject ("my wife and I both didn't wear seat belts", "we both ..."):
        # _doers() picks ONE doer per clause, but a shared predicate under an explicit
        # "both" applies to the other party named in the SAME clause too — not only
        # whichever one happened to be picked. Narrowly gated on the literal word
        # "both" so an ordinary clause about one person is never affected.
        if got and me is not None and re.search(r"\bboth\b", c, re.I):
            nc = _norm(c)
            other = None
            if d is me:
                other = next((a for a in scn.get("actors") or []
                              if a is not me and not a.get("is_victim") and _words(a) & set(nc.split())), None)
            elif _FIRST.search(c):
                other = me
            if other is not None and other["id"] != d["id"]:
                atoms.setdefault(other["id"], set()).update(got)
                for a in got:
                    evidence.setdefault(other["id"], {}).setdefault(a, c)
                # The vehicle has exactly one driver/rider; a co-occupant named in the
                # SAME "both" clause with no role of their own stated is, by elimination,
                # the complementary occupant role for that vehicle type (car driver's
                # co-occupant is a passenger; a two-wheeler rider's is the pillion) — not
                # a guess about WHO they are, just about which seat they're in, given the
                # driver/rider role is already pinned down for the other party.
                if not other.get("roles"):
                    veh = _vehicle(scn, d)
                    seg = veh.get("segment")
                    complement = {"rider": "pillion", "driver": "passenger"}
                    comp_role = next((complement[r] for r in (d.get("roles") or []) if r in complement), None)
                    consistent = (comp_role == "pillion" and seg == "two_wheeler") or \
                                 (comp_role == "passenger" and seg != "two_wheeler")
                    if comp_role and consistent:
                        other["roles"] = [comp_role]
    # Sentence level: a sentence whose clauses are all about one person ("an ambulance was behind me
    # and I didn't move aside") forms one scene, so atoms may span its clauses.
    for sent in re.split(r"(?<=[.!?;])\s+", text):
        idx = [i for i, c in enumerate(clauses) if _norm(c) and _norm(c) in _norm(sent)]
        people = {doers[i]["id"] for i in idx if doers[i]}
        if len(people) == 1 and all(mods[i] == "happened" for i in idx) and len(idx) > 1:
            pid = people.pop()
            got = atoms_in(sent)
            atoms.setdefault(pid, set()).update(got)
            for a in got:
                evidence.setdefault(pid, {}).setdefault(a, sent)
    amap = {a["id"]: a for a in scn.get("actors") or []}

    # Gate: first-pass (retrieval) offences must satisfy their pattern; nothing from blocked clauses
    kept = []
    for e in scn.get("events") or []:
        et = _norm(e.get("text") or "")
        if any(b and (b in et or et in b) for b in blocked) and e.get("source") != "pipeline":
            continue
        if e.get("source") in ("lexicon", "llm", "pipeline", "pattern"):
            kept.append(e)
            continue
        have = atoms.get(e["actor"], set())
        ok = []
        for code in e.get("offences") or []:
            p = PATTERNS.get(code)
            if not p or p.get("derived") or not p.get("all"):
                ok.append(code)                                 # facts-only / derived: the reasoner decides
            elif not _holds(p, have) and not _better_explained(code, have, amap.get(e["actor"]) or {}, scn):
                ok.append(code)                                 # pattern incomplete, nothing better: keep
            elif _holds(p, have):
                veh = _vehicle(scn, amap.get(e["actor"]))
                if _vehicle_decides(code, p, veh, scn, amap.get(e["actor"])):
                    _ask(scn, "vehicle.segment")
                elif _facts_ok(p, scn, amap.get(e["actor"]) or {}, veh) is False or (
                        _facts_ok(p, scn, amap.get(e["actor"]) or {}, veh) is None and _has_general(code, p)):
                    # a fact rules it out — or it's an aggravated form whose deciding fact is unknown
                    scn.setdefault("_gated", []).append((code, e.get("text")))
                else:
                    ok.append(code)
            else:
                scn.setdefault("_gated", []).append((code, e.get("text")))
        if ok:
            e["offences"] = ok
            kept.append(e)
    scn["events"] = kept

    # Generate: every pattern whose atoms all hold for one doer
    present = {(e["actor"], c) for e in scn["events"] for c in e.get("offences") or []}
    codes_any = {c for _, c in present}
    for aid, have in atoms.items():
        actor = amap.get(aid)
        if not actor:
            continue
        veh = _vehicle(scn, actor)
        for code, p in PATTERNS.items():
            if p.get("derived") or not p.get("all") or code in codes_any or code in (scn.get("_dropped") or []):
                continue
            if not _holds(p, have):
                continue
            if not _fits(p, veh):
                continue
            if _vehicle_decides(code, p, veh, scn, actor):
                _ask(scn, "vehicle.segment")
                continue
            if not _facts_ok(p, scn, actor, veh):          # unknown or false facts: never generated on a guess
                continue
            ev = evidence[aid].get(p["all"][0], text)
            scn["events"].append({"id": f"S{len(scn['events']) + 1}", "actor": aid, "vehicle": actor.get("vehicle"),
                                  "offences": [code], "text": ev[:160], "source": "pattern"})
            codes_any.add(code)
    _specific_wins(scn)
    return scn


def _specific_wins(scn: dict) -> None:
    """For one person, a pattern whose atoms strictly include another's is the more specific
    reading of the same act — keep it and drop the general one."""
    by_actor: Dict[str, Set[str]] = {}
    for e in scn.get("events") or []:
        by_actor.setdefault(e["actor"], set()).update(e.get("offences") or [])
    drop: Dict[str, Set[str]] = {}
    for aid, codes in by_actor.items():
        for a in codes:
            pa = set((PATTERNS.get(a) or {}).get("all") or [])
            if not pa:
                continue
            for b in codes:
                pb = set((PATTERNS.get(b) or {}).get("all") or [])
                if a != b and pb and pa < pb:
                    drop.setdefault(aid, set()).add(a)
    if not drop:
        return
    for e in scn["events"]:
        e["offences"] = [c for c in e["offences"] if c not in drop.get(e["actor"], set())]
    scn["events"] = [e for e in scn["events"] if e["offences"]]
