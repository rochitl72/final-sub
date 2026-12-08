#!/usr/bin/env python3
"""Run one narrated story through the real app (rules engine, in-process) and print who was
charged with what.   python3 scripts/probe_story.py "story text" [STATE CITY]   (default TN CHN)"""
import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")
os.environ.setdefault("SESSION_SECRET", "probe-local-only")
os.environ.setdefault("TURN_RATE_LIMIT", "1000000")
os.environ["LLM_PROVIDER"] = "none"
import logging; logging.disable(logging.WARNING)
from fastapi.testclient import TestClient
import api
text = sys.argv[1]
st, city = (sys.argv[2], sys.argv[3]) if len(sys.argv) > 3 else ("TN", "CHN")
c = TestClient(api.app); c.__enter__()
tok = c.post("/auth/device", json={"device_id": "0b1c2d3e-4f50-4617-8899-aabbccddeeff"}).json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}
sid = c.post("/api/sessions/new", json={"mode": "dynamic"}, headers=H).json()["session_id"]
c.post(f"/api/session/{sid}/turn", json={"prefer_rules": True}, headers=H)
c.post(f"/api/session/{sid}/geo/manual", json={"state_code": st, "city_code": city}, headers=H)
env = c.post(f"/api/session/{sid}/turn", json={"message": text, "prefer_rules": True}, headers=H).json()
sc = env.get("scenario") or {}
print("intent:", env.get("intent"))
print("head:", sc.get("head"))
for p in sc.get("people") or []:
    print(f"  PERSON {p.get('label')!r} age={p.get('age')} roles={p.get('roles')} kind={p.get('kind')} total={p.get('total_first')}")
    for o in p.get("offences") or []:
        print(f"     - {o.get('code')} {o.get('section') or ''} first={o.get('fine_first')} deemed={o.get('deemed')} juv={o.get('juvenile')}")
print("tail:", sc.get("tail"))
print("ENVKEYS:", [k for k in env if k not in ("scenario",)]); print("QUESTION:", json.dumps(env.get("clarification") or env.get("pending") or env.get("question"), default=str)[:400])
if not sc: print("reply:", (env.get("reply") or env.get("question") or "")[:400])
print("REPLY_TAIL:", (env.get("reply") or "")[-500:]); print("CHIPS:", [c.get("label") for c in (env.get("chips") or [])])
print("CONDITIONAL:", [(f.get("code"), f.get("doer"), f.get("missing")) for f in (sc.get("conditional") or [])] if isinstance(sc, dict) else None)
