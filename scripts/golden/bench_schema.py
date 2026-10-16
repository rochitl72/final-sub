#!/usr/bin/env python3
"""
Benchmark: free-JSON vs schema-constrained vs compact schema-constrained LLM gap fill.

Stories = every first turn of the two hold-out suites that the v3 gate sends to the LLM.
Each variant sees the same story, people and candidate codes; output goes through the same
verifier. Measures time, tokens, valid output, accepted additions, and whether the expected
offence (from the hold-out expectations, written before any run) ended up in the answer.

    python3 scripts/golden/bench_schema.py            # writes scripts/golden/results/bench_schema.json
"""
import json, os, re, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).parent))
os.chdir(ROOT / "backend")
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
import logging
logging.disable(logging.WARNING)

import llm_provider
from scenario import extract_rules
from scenario.extract_llm import _GAP_SYSTEM, gap_clauses, needs_llm
from scenario.kb import get_kb
from scenario.verifier import verify_merge
import holdout, holdout2

kb = get_kb()
NAMES = {ln.split("=", 1)[0].split(":", 1)[0].strip(): ln for ln in kb.catalogue_lines()}

COMPACT_SYSTEM = """Find traffic offences a rule engine missed in an Indian road story.
Output JSON: {"a":[{"p":"<person id or NEW>","o":["CODE"],"e":"<=8 exact words from the story"}],"n":[{"l":"label","r":"relation"}]}
Only CANDIDATE codes. Only conduct the story states. Each offence on the person who did it; never on "You" for someone else's act.
NEW = a person not in PEOPLE (list them in n, same order). Nothing missing → {"a":[],"n":[]}"""


def inputs(text, rules):
    gaps = gap_clauses(text, rules)
    people = [a for a in rules.get("actors") or [] if not a.get("is_victim")]
    cands = []
    for g in gaps or [text]:
        cands += [c for c in kb.candidates(g, 8) if c not in cands]
    found = {c for e in rules.get("events") or [] for c in e.get("offences") or []}
    cands = [c for c in cands if c not in found][:14]
    plines = "\n".join(f"{a['id']}: {a.get('label')} ({a.get('relation')}; {', '.join(a.get('roles') or []) or 'role unknown'})"
                       for a in people)
    return gaps, people, cands, plines


def user_msg(text, gaps, plines, cands, compact=False):
    cl = "\n".join(NAMES.get(c, c) for c in cands)
    if compact:
        cl = "\n".join(f"{c}: {kb.violation(c).get('name', '')}" for c in cands)
    return (f"STORY:\n{text.strip()[:1200]}\n\nPEOPLE:\n{plines or '(none)'}\n\nCLAUSES NOT EXPLAINED:\n"
            + ("\n".join(f"- {g}" for g in gaps) or "- (who did what is unclear)") + f"\n\nCANDIDATE codes:\n{cl}\n\nJSON only.")


def schema_full(ids, cands):
    return {"type": "object", "required": ["add", "new_people"], "properties": {
        "add": {"type": "array", "maxItems": 4, "items": {"type": "object", "required": ["person", "offences", "evidence"], "properties": {
            "person": {"type": "string", "enum": ids + ["NEW"]},
            "offences": {"type": "array", "maxItems": 2, "items": {"type": "string", "enum": cands}},
            "evidence": {"type": "string", "maxLength": 120}}}},
        "new_people": {"type": "array", "maxItems": 2, "items": {"type": "object", "required": ["label", "relation"], "properties": {
            "label": {"type": "string", "maxLength": 30},
            "relation": {"type": "string", "enum": ["friend", "brother", "sister", "son", "daughter", "cousin", "uncle",
                                                    "father", "mother", "wife", "husband", "other"]}}}}}}


def schema_compact(ids, cands):
    return {"type": "object", "required": ["a", "n"], "properties": {
        "a": {"type": "array", "maxItems": 4, "items": {"type": "object", "required": ["p", "o", "e"], "properties": {
            "p": {"type": "string", "enum": ids + ["NEW"]},
            "o": {"type": "array", "maxItems": 2, "items": {"type": "string", "enum": cands}},
            "e": {"type": "string", "maxLength": 60}}}},
        "n": {"type": "array", "maxItems": 2, "items": {"type": "object", "required": ["l", "r"], "properties": {
            "l": {"type": "string", "maxLength": 30},
            "r": {"type": "string", "enum": ["friend", "brother", "sister", "son", "daughter", "cousin", "uncle",
                                             "father", "mother", "wife", "husband", "other"]}}}}}}


def to_llm(data, rules, cands, compact):
    if compact:
        data = {"add": [{"person": x.get("p"), "offences": x.get("o"), "evidence": x.get("e")} for x in data.get("a") or []],
                "new_people": [{"label": x.get("l"), "relation": x.get("r")} for x in data.get("n") or []]}
    actors = [dict(a) for a in rules.get("actors") or []]
    new_ids = []
    for i, npn in enumerate(data.get("new_people") or []):
        nid = f"N{i + 1}"
        actors.append({"id": nid, "label": str(npn.get("label") or "Someone")[:40], "relation": (npn.get("relation") or "other"),
                       "roles": [], "age": None, "licence": None, "is_victim": False, "vehicle": None, "count": 1,
                       "ref": str(npn.get("label") or "")})
        new_ids.append(nid)
    ids = {a["id"] for a in actors}
    events, k = [], 0
    for ev in data.get("add") or []:
        pid = str(ev.get("person") or "")
        if pid.upper() == "NEW":
            pid = new_ids[k] if k < len(new_ids) else ""
            k += 1
        codes = [c for c in (ev.get("offences") or []) if c in cands]
        if pid in ids and codes:
            events.append({"id": f"G{len(events)+1}", "actor": pid, "offences": codes, "text": str(ev.get("evidence") or "")})
    return {"actors": actors, "vehicles": [], "events": events, "facts": {}, "asks": []}


def run_variant(name, text, rules, gaps, people, cands, plines):
    ids = [a["id"] for a in people]
    compact = name == "C_compact_schema"
    system = COMPACT_SYSTEM if compact else _GAP_SYSTEM
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user_msg(text, gaps, plines, cands, compact)}]
    kw = {"max_tokens": 300, "temperature": 0.0, "purpose": "extract"}
    if name == "A_free_json":
        kw["json_mode"] = True
    else:
        kw["schema"] = schema_compact(ids, cands) if compact else schema_full(ids, cands)
    t0 = time.time()
    try:
        raw = llm_provider.ollama_chat(msgs, **kw)
        err = None
    except Exception as e:
        raw, err = "", repr(e)[:120]
    secs = round(time.time() - t0, 2)
    st = dict(llm_provider.last_stats() or {})
    try:
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        valid = True
    except Exception:
        data, valid = {}, False
    llm = to_llm(data, rules, cands, compact) if valid else None
    merged, rep = verify_merge(llm, rules, text) if llm else (rules, {"accepted": [], "rejected": []})
    codes = {c for e in merged.get("events") or [] for c in e.get("offences") or []}
    proposed = sum(len(e["offences"]) for e in (llm or {}).get("events") or [])
    return {"variant": name, "secs": secs, "prompt_tokens": st.get("prompt_tokens"), "output_tokens": st.get("output_tokens"),
            "valid": valid, "error": err, "proposed": proposed, "accepted": sum(len(x[1]) for x in rep["accepted"]),
            "codes": sorted(codes)}


def main():
    stories = []
    for suite, mod in (("holdout", holdout), ("holdout2", holdout2)):
        for cid, mode, loc, turns in mod.CASES:
            text, exp = turns[0]
            rules = extract_rules.extract(text)
            if needs_llm(text, rules):
                want = set(exp.get("has", [])) | set(exp.get("any", []))
                stories.append((f"{suite}:{cid}", text, rules, want, set(exp.get("any", [])) and not exp.get("has")))
    print(f"{len(stories)} stories need the LLM", flush=True)
    rows = []
    for sid, text, rules, want, any_mode in stories:
        gaps, people, cands, plines = inputs(text, rules)
        base = {c for e in rules.get("events") or [] for c in e.get("offences") or []}
        for name in ("A_free_json", "B_schema", "C_compact_schema"):
            r = run_variant(name, text, rules, gaps, people, cands, plines)
            have = set(r["codes"])
            if want:
                r["correct"] = bool(want & have) if any_mode else want <= have
                r["fixed"] = r["correct"] and not ((bool(want & base)) if any_mode else want <= base)
            else:
                r["correct"] = r["fixed"] = None
            r["story"], r["cands_include_answer"] = sid, bool(want & set(cands)) if want else None
            rows.append(r)
            print(sid, name, r["secs"], r["prompt_tokens"], r["output_tokens"], "valid" if r["valid"] else "INVALID",
                  "acc", r["accepted"], "correct" if r["correct"] else ("-" if r["correct"] is None else "wrong"), flush=True)
    out = ROOT / "scripts" / "golden" / "results" / "bench_schema.json"
    out.write_text(json.dumps(rows, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
