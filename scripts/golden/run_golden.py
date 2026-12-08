#!/usr/bin/env python3
"""
Run the golden multi-turn suite through the real app (in-process).

    python3 scripts/golden/run_golden.py            # rules engine (fast, used by verify.sh)
    python3 scripts/golden/run_golden.py --ai       # self-hosted LLM; waits for background refinements
    python3 scripts/golden/run_golden.py -k L7 S2   # only some cases
    python3 scripts/golden/run_golden.py --min 38   # exit 1 below this many passing cases
"""
import argparse, json, os, re, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).parent))
os.chdir(ROOT / "backend")
os.environ.setdefault("SESSION_SECRET", "golden-suite-local-only")
os.environ.setdefault("TURN_RATE_LIMIT", "1000000")     # the suite sends hundreds of turns a minute
for line in (ROOT / ".env").read_text().splitlines() if (ROOT / ".env").exists() else []:
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

ap = argparse.ArgumentParser()
ap.add_argument("--ai", action="store_true")
ap.add_argument("-k", nargs="*")
ap.add_argument("--min", type=int, default=0)
ap.add_argument("-v", action="store_true", help="print every turn")
ap.add_argument("--cases", default="cases", help="cases module (cases = audit probes, holdout = unseen set)")
ap.add_argument("--max-seconds", type=float, default=None,
                help="regression gate: fail if the whole run takes longer than this (rules runs "
                     "should be near-instant; a jump here usually means something started calling "
                     "the network/LLM that shouldn't be on the rules path)")
ap.add_argument("--max-mean-prompt-tokens", type=float, default=None,
                help="regression gate (--ai only): fail if mean prompt tokens across this run's "
                     "LLM calls (from the CALL_LOG jsonl) exceeds this")
ap.add_argument("--max-p95-secs", type=float, default=None,
                help="regression gate (--ai only): fail if the p95 per-call LLM latency (from the "
                     "CALL_LOG jsonl) exceeds this")
args = ap.parse_args()
if not args.ai:
    os.environ["LLM_PROVIDER"] = "none"          # rules run never touches a network LLM

import logging  # noqa: E402
logging.disable(logging.WARNING)
import llm_provider  # noqa: E402

CALLS = []
CURRENT = {}
_orig = llm_provider.ollama_chat


CALL_LOG = Path("/tmp/golden_llm_calls.jsonl")
if args.ai:
    CALL_LOG.write_text("")      # fresh per-run log so regression stats below reflect only this run


def _counted(messages, **kw):
    CALLS.append(sum(len(m.get("content") or "") for m in messages))
    t0 = time.time()
    try:
        return _orig(messages, **kw)
    finally:
        try:
            st = dict(llm_provider.last_stats() or {})
        except Exception:
            st = {}
        with CALL_LOG.open("a") as fh:
            fh.write(json.dumps({"case": CURRENT.get("case"), "chars": CALLS[-1], "secs": round(time.time() - t0, 1),
                                 "prompt_tokens": st.get("prompt_tokens"), "output_tokens": st.get("output_tokens")}) + "\n")


llm_provider.ollama_chat = _counted

from fastapi.testclient import TestClient  # noqa: E402
import api  # noqa: E402
import importlib  # noqa: E402
from cases import MENU  # noqa: E402
CASES = importlib.import_module(args.cases).CASES

client = TestClient(api.app)
client.__enter__()
tok = client.post("/auth/device", json={"device_id": "0b1c2d3e-4f50-4617-8899-aabbccddeeff"}).json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}


def codes_of(env):
    out = set()
    for p in (env.get("scenario") or {}).get("people") or []:
        out |= {o.get("code") for o in p.get("offences") or []}
    for c in (env.get("fine_cards") or []) + ([env["fine_card"]] if env.get("fine_card") else []):
        out.add(c.get("violation_code"))
    return {c for c in out if c}


def person(env, key):
    people = (env.get("scenario") or {}).get("people") or []
    if key == "You":
        return next((p for p in people if (p.get("label") or "") == "You"), None)
    return next((p for p in people if key.lower() in (p.get("label") or "").lower()), None)


def check(env, exp, n_calls):
    bad = []
    reply = (env.get("reply") or env.get("question") or "") + "\n" + ((env.get("scenario") or {}).get("tail") or "")
    have = codes_of(env)
    for c in exp.get("has", []):
        if c not in have:
            bad.append(f"missing {c}")
    for c in exp.get("not", []):
        if c in have:
            bad.append(f"unwanted {c}")
    if exp.get("any") and not set(exp["any"]) & have:
        bad.append(f"none of {exp['any']}")
    if exp.get("nocodes") and have:
        bad.append(f"charged {sorted(have)}")
    if exp.get("not_friend_drunk"):
        fr = person(env, "friend")
        if fr and "IMPAIRED_DRUNK" in {o.get("code") for o in fr.get("offences") or []}:
            bad.append("friend (not driving) charged with drunk driving")
    if exp.get("nocodes_new") and env.get("intent") not in ("scenario", "scenario_update") and have:
        bad.append(f"charged on a follow-up question {sorted(have)}")
    me = person(env, "You")
    for c in exp.get("not_self_codes", []):
        if me and c in {o.get("code") for o in me.get("offences") or []}:
            bad.append(f"user charged {c}")
    for key, w in (exp.get("who") or {}).items():
        p = person(env, key)
        if not p:
            if set(w) - {"not"}:                 # a "must not have" check is met when the person isn't charged at all
                bad.append(f"no person '{key}'")
            continue
        pc = {o.get("code") for o in p.get("offences") or []}
        for c in w.get("has", []):
            if c not in pc:
                bad.append(f"{key}: missing {c}")
        for c in w.get("not", []):
            if c in pc:
                bad.append(f"{key}: unwanted {c}")
        if "total" in w and p.get("total_first") != w["total"]:
            bad.append(f"{key}: total {p.get('total_first')} != {w['total']}")
    if exp.get("not_self") and person(env, "You") and person(env, "You").get("offences"):
        bad.append("user charged")
    for rx in exp.get("reply", []):
        if not re.search(rx, reply, re.I):
            bad.append(f"reply lacks /{rx}/")
    for rx in exp.get("noreply", []):
        if re.search(rx, reply, re.I):
            bad.append(f"reply has /{rx}/")
    if exp.get("menu") is False and re.search(MENU, reply, re.I):
        bad.append("topic menu")
    if "state" in exp and (env.get("session_state") or {}).get("state_code") != exp["state"]:
        bad.append(f"state {(env.get('session_state') or {}).get('state_code')} != {exp['state']}")
    if args.ai and "llm" in exp and n_calls > exp["llm"]:
        bad.append(f"{n_calls} LLM calls")
    return bad


def run_case(case):
    cid, mode, loc, turns = case
    CURRENT["case"] = cid
    sid = client.post("/api/sessions/new", json={"mode": mode}, headers=H).json()["session_id"]
    client.post(f"/api/session/{sid}/turn", json={"prefer_rules": not args.ai}, headers=H)
    if loc:
        client.post(f"/api/session/{sid}/geo/manual", json={"state_code": loc[0], "city_code": loc[1]}, headers=H)
    fails = []
    for i, (msg, exp) in enumerate(turns):
        CALLS.clear()
        env = client.post(f"/api/session/{sid}/turn", json={"message": msg, "prefer_rules": not args.ai}, headers=H).json()
        n = len(CALLS)
        if args.ai and env.get("refining"):
            t0 = time.time()
            while time.time() - t0 < 150:
                time.sleep(2)
                u = client.get(f"/api/session/{sid}/updates", headers=H).json()
                for x in u.get("updates") or []:
                    env = x                      # the refined answer replaces the instant one
                if not u.get("refining"):
                    break
        bad = check(env, exp, n)
        if args.v or bad:
            ppl = "; ".join(f"{p.get('label')}: {sorted(o.get('code') for o in p.get('offences') or [])}"
                            for p in (env.get("scenario") or {}).get("people") or [])
            detail = ppl or sorted(codes_of(env))
            fails.append(f"  t{i} {'FAIL ' + ', '.join(bad) if bad else 'ok'}\n     → [{env.get('intent')}] {detail} | "
                         f"{(env.get('reply') or env.get('question') or '')[:160]!r}")
        if bad:
            return False, fails
    return True, fails


if __name__ == "__main__":
    todo = [c for c in CASES if not args.k or c[0] in args.k]
    passed = 0
    t0 = time.time()
    for c in todo:
        ok, lines = run_case(c)
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'} {c[0]}")
        for ln in lines:
            print(ln)
    elapsed = time.time() - t0
    print(f"\ngolden: {passed}/{len(todo)} cases pass ({'ai' if args.ai else 'rules'}) in {elapsed:.1f}s")

    failed_gates = []
    if passed < args.min:
        failed_gates.append(f"{passed} cases passed, need >= {args.min}")
    if args.max_seconds is not None and elapsed > args.max_seconds:
        failed_gates.append(f"run took {elapsed:.1f}s, regression gate is {args.max_seconds}s")
    if args.ai and (args.max_mean_prompt_tokens is not None or args.max_p95_secs is not None):
        rows = []
        if CALL_LOG.exists():
            for line in CALL_LOG.read_text().splitlines():
                if line.strip():
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
        prompt_tokens = [r["prompt_tokens"] for r in rows if isinstance(r.get("prompt_tokens"), (int, float))]
        secs = sorted(r["secs"] for r in rows if isinstance(r.get("secs"), (int, float)))
        if args.max_mean_prompt_tokens is not None:
            if not prompt_tokens:
                print("  (no prompt_tokens recorded this run — provider may not report usage; skipping that gate)")
            else:
                mean_pt = sum(prompt_tokens) / len(prompt_tokens)
                print(f"  mean prompt tokens: {mean_pt:.1f} over {len(prompt_tokens)} calls")
                if mean_pt > args.max_mean_prompt_tokens:
                    failed_gates.append(f"mean prompt tokens {mean_pt:.1f} > gate {args.max_mean_prompt_tokens}")
        if args.max_p95_secs is not None:
            if not secs:
                print("  (no per-call secs recorded this run — skipping p95 latency gate)")
            else:
                p95 = secs[min(len(secs) - 1, int(round(0.95 * (len(secs) - 1))))]
                print(f"  p95 LLM call latency: {p95:.1f}s over {len(secs)} calls")
                if p95 > args.max_p95_secs:
                    failed_gates.append(f"p95 LLM latency {p95:.1f}s > gate {args.max_p95_secs}s")

    if failed_gates:
        print("\nREGRESSION GATE FAILED:")
        for g in failed_gates:
            print(f"  - {g}")
        sys.exit(1)
    sys.exit(0)
