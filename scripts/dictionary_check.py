#!/usr/bin/env python3
"""
v4 schema dictionary gate + loader.

  python3 scripts/dictionary_check.py          # checks; exit 1 on any gap
  python3 scripts/dictionary_check.py --load   # also writes the dictionary tables into data/drivelegal.db

Checks
  1. every offence in the database has a pattern, and every pattern names a real offence
  2. every atom names a real term / predicate; every pattern names real atoms
  3. every non-derived pattern has a route (atoms or fact conditions)
  4. coverage: how many offences are reachable from words alone (atoms), from facts, or derived
"""
import json, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from dictionary.patterns import ATOMS, PATTERNS  # noqa: E402
from dictionary.vocab import MODALITY, NEG, PREDS, TERMS  # noqa: E402

DB = ROOT / "data" / "drivelegal.db"


def main() -> int:
    errs = []
    con = sqlite3.connect(DB)
    codes = {r[0] for r in con.execute("select code from violation")}
    missing = sorted(codes - set(PATTERNS))
    extra = sorted(set(PATTERNS) - codes)
    if missing:
        errs.append(f"offences without a pattern: {missing}")
    if extra:
        errs.append(f"patterns for unknown offences: {extra}")
    for name, a in ATOMS.items():
        if a["term"] and a["term"] not in TERMS:
            errs.append(f"atom {name}: unknown term {a['term']}")
        if a["pred"] and a["pred"] not in PREDS:
            errs.append(f"atom {name}: unknown predicate {a['pred']}")
    for code, p in PATTERNS.items():
        for at in p["all"] + p["none"]:
            if at not in ATOMS and at != "no_indicator_word":
                errs.append(f"{code}: unknown atom {at}")
        if not p["derived"] and not p["all"] and not p["facts"]:
            errs.append(f"{code}: no route (no atoms, no facts, not derived)")
    by_words = sum(1 for p in PATTERNS.values() if p["all"])
    by_facts = sum(1 for p in PATTERNS.values() if not p["all"] and p["facts"])
    derived = sum(1 for p in PATTERNS.values() if p["derived"])
    print(f"offences: {len(codes)} · patterns: {len(PATTERNS)} · atoms: {len(ATOMS)} · terms: {len(TERMS)} · "
          f"predicates: {len(PREDS)} · negation lexemes: {len(NEG)}")
    print(f"reachable from words: {by_words} · from facts only: {by_facts} · derived by the reasoner: {derived}")
    lexemes = sum(len(v) for v in TERMS.values()) + sum(len(v) for v in PREDS.values()) + len(NEG) + \
        sum(len(v) for v in MODALITY.values())
    print(f"lexemes: {lexemes}")

    if "--load" in sys.argv and not errs:
        con.executescript("""
            DROP TABLE IF EXISTS dict_term; DROP TABLE IF EXISTS dict_predicate; DROP TABLE IF EXISTS dict_lexeme;
            DROP TABLE IF EXISTS dict_atom; DROP TABLE IF EXISTS violation_pattern;
            CREATE TABLE dict_term (name TEXT PRIMARY KEY);
            CREATE TABLE dict_predicate (name TEXT PRIMARY KEY);
            CREATE TABLE dict_lexeme (kind TEXT NOT NULL, target TEXT NOT NULL, pattern TEXT NOT NULL);
            CREATE TABLE dict_atom (name TEXT PRIMARY KEY, term TEXT, predicate TEXT, negated INTEGER);
            CREATE TABLE violation_pattern (violation_code TEXT PRIMARY KEY REFERENCES violation(code),
                atoms_json TEXT NOT NULL, excludes_json TEXT NOT NULL, segments_json TEXT, uses_json TEXT,
                facts_json TEXT NOT NULL, deciding_json TEXT NOT NULL, derived INTEGER NOT NULL, note TEXT,
                alternatives_json TEXT NOT NULL DEFAULT '[]');
        """)
        con.executemany("insert into dict_term values (?)", [(t,) for t in TERMS])
        con.executemany("insert into dict_predicate values (?)", [(p,) for p in PREDS])
        rows = [("neg", "neg", x) for x in NEG] + [("term", k, x) for k, v in TERMS.items() for x in v] + \
               [("pred", k, x) for k, v in PREDS.items() for x in v] + [("modality", k, x) for k, v in MODALITY.items() for x in v]
        con.executemany("insert into dict_lexeme values (?,?,?)", rows)
        con.executemany("insert into dict_atom values (?,?,?,?)",
                        [(n, a["term"], a["pred"], None if a["neg"] is None else int(a["neg"])) for n, a in ATOMS.items()])
        con.executemany("insert into violation_pattern values (?,?,?,?,?,?,?,?,?,?)",
                        [(c, json.dumps(p["all"]), json.dumps(p["none"]), json.dumps(p["seg"]), json.dumps(p["use"]),
                          json.dumps(p["facts"]), json.dumps(p["decide"]), int(p["derived"]), p["note"],
                          json.dumps(p.get("alt") or []))
                         for c, p in PATTERNS.items()])
        con.commit()
        print(f"loaded into {DB.name}: {len(rows)} lexemes, {len(ATOMS)} atoms, {len(PATTERNS)} patterns")

    for e in errs:
        print("ERROR", e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
