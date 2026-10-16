# DriveLegal v3 — how a turn is answered

v3 rebuilt the conversation pipeline after the Oct-2026 adversarial audit (43 probes: 10 passed,
21 failed; every LLM rewrite made the answer worse). The rule it follows: **code decides every fact
and every rupee; the LLM may only propose additions, and a verifier decides.**

## The turn pipeline

| Stage | File | What it does | LLM? |
|---|---|---|---|
| Gateway | `api.py`, `auth.py` | per-install JWT secret, session ownership check on every session route, per-device rate limit, per-session lock | no |
| Guardrails | `scenario/guards.py` `respond` | bribery → refusal + legal route; off-topic asks inside a story → declined | no |
| Case follow-ups | `scenario/guards.py` `followup` | total (s.199A counted once), "what if I don't pay", "why am I charged", "this happened in X, not Y" | no |
| Premise check | `scenario/guards.py` `premise_lead` | corrects false claims (waivers, "reduced to ₹100", "helmets are optional") before answering | no |
| Patches | `scenario/engine.py` | answers to our question, corrections (`_apply_edit`), added facts ("and he also…") | no |
| Rules extraction | `scenario/extract_rules.py` + `scenario/lexicon.py` | people, vehicles, events; the lexicon layer adds/drops/marks offences and records what the Act doesn't cover | no |
| Reasoner | `scenario/reasoner.py` | roles, s.199A, s.180, implied offences, totals | no |
| Pricing | `graph_engine.get_fine` | strict vehicle class; the Act's verified figure wins over a local one that is higher or for a non-compoundable offence; lawful lower compounding amounts kept with a note | no |
| Composer | `scenario/compose.py` | person cards, notes, assumptions, provenance labels | no |
| LLM gap fill | `scenario/extract_llm.extract_gaps` | only for clauses the rules left unexplained, or ambiguous "one / the other" stories; ~420–470 prompt tokens | yes, background |
| Verifier | `scenario/verifier.py` | people locked; evidence in the user's words; cue words for serious codes; no derived codes; no removals; caps | no |

Every story with a definite offence goes through this one engine; the older single-offence path is
only a fallback for messages with nothing to analyse. The case (people, vehicles, events, facts) is
saved with the session summary and restored after a restart.

## Measured (golden suite, `scripts/golden/`)

| | Audit (v2) | v3 |
|---|---|---|
| Rules engine | 10–12 of 43 | **43 / 43** (+1 follow-up case) |
| With the org LLM refining | 5 of 5 rewrites made answers worse | **43 / 43**, no regressions |
| LLM calls for 43 conversations | ~1–2 per story turn | **2** |
| Prompt tokens per call | 1,449–1,655 | **414–472** |
| Output tokens per call | 181–372 | 106–132 |
| Wall time per call (org server, CPU) | 26–49 s | ~20 s, in the background |

```bash
python3 scripts/golden/run_golden.py          # rules engine, < 1 s
python3 scripts/golden/run_golden.py --ai     # with the org LLM; logs tokens to /tmp/golden_llm_calls.jsonl
bash scripts/verify.sh                        # everything, golden suite gated at 43/43
```

## Legal points encoded as rules (confirm with a lawyer)

- s.199A: the guardian **or** the owner — both are shown, the total counts the amount once, and the answer says so.
- s.194D pillion: the rider is charged for a pillion without a helmet.
- Forgot papers ≠ no papers: failure to produce (s.130), DigiLocker / mParivahan accepted.
- E-scooters under 250 W / 25 km/h: may not be motor vehicles (CMVR rule 2(u)) — flagged, amounts marked "may apply".
- One act of speeding is one charge: >50% over the limit in a school zone is not charged twice.
