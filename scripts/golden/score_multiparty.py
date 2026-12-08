#!/usr/bin/env python3
"""Per-person scoring over holdout6: actor recall, offence recall (expected `has`), unwanted-offence rate
(`not` / not_self_codes violated = 'invention'). Run: python3 scripts/golden/score_multiparty.py"""
import subprocess, sys, re, pathlib
root = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "scripts" / "golden"))
import holdout6
tot = {"people": 0, "people_found": 0, "has": 0, "has_found": 0, "not": 0, "not_violated": 0}
out = subprocess.run([sys.executable, str(root / "scripts/golden/run_golden.py"), "--cases", "holdout6"],
                     capture_output=True, text=True, cwd=root).stdout
fails = re.findall(r"t0 FAIL (.*)", out)
for cid, _, _, turns in holdout6.CASES:
    for _, exp in turns:
        for who, w in (exp.get("who") or {}).items():
            tot["people"] += 1
            tot["has"] += len(w.get("has", [])); tot["not"] += len(w.get("not", []))
        tot["has"] += len(exp.get("has", [])); tot["not"] += len(exp.get("not_self_codes", []))
miss = sum(len(re.findall(r"missing \S+|none of \[", f)) for f in fails)
nop = sum(len(re.findall(r"no person '", f)) for f in fails)
bad = sum(len(re.findall(r"unwanted|user charged|charged ", f)) for f in fails)
print(f"cases {len(holdout6.CASES)}  people expected {tot['people']}  actor recall {1 - nop / max(1, tot['people']):.2f}")
print(f"expected offences {tot['has']}  offence recall {1 - miss / max(1, tot['has']):.2f}")
print(f"unwanted charges {bad} (invention rate target 0)  of {tot['not'] + 0} 'must not' checks")
