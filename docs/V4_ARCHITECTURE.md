# DriveLegal v4 — scene equations over a schema dictionary

v4 keeps v3's gateway, case file, verifier, reasoner and pricing, and changes how a message becomes
offences: every offence is defined in a shared vocabulary, and messages are matched against those
definitions instead of against example wording.

## Pipeline

| Stage | Where | What it does | LLM? |
|---|---|---|---|
| Guards | `scenario/guards.py` | bribery, forging, evasion → refusal with the legal route; exemption claims (s.210B) and false premises corrected; contest-letter template | no |
| Case follow-ups | `scenario/guards.py` | total, why, don't pay, who to call, towing, shorter, owner liability, compare places, relocation | no |
| Entities | `scenario/extract_rules.py` + `scenario/lexicon.py` | people (incl. role- or vehicle-named third parties, buyers, thieves), vehicles, place named in the story, facts | no |
| Scenes | `dictionary/match.py` | clauses → doer + modality (happened / hypothetical / reported / question / denied); atoms per doer (clause and single-person sentence) | no |
| Dictionary | `dictionary/vocab.py`, `dictionary/patterns.py` → `data/drivelegal.db` (`dict_*`, `violation_pattern`) | 70 terms, 41 predicates, 456 lexemes in many languages and scripts, 97 atoms, a pattern for all 131 offences (with alternatives) | no |
| Match | `dictionary/match.py` | patterns generate offences; first-pass near-misses are replaced by the pattern that fully explains the words; vehicle- or fact-decided offences are asked, not guessed; specific beats general; non-motor vehicles and non-happened scenes are never charged | no |
| Translation | `scenario/translate.py` | when nothing matched (unknown script, slang, odd phrasing): one schema-constrained call rewrites the message as plain English, checked for faithfulness (length), and the whole pipeline re-runs; the answer says "I read this as: …" | yes, ~300 tokens |
| Gap fill | `scenario/extract_llm.extract_gaps` | clauses the rules left unexplained → schema-constrained patch (people and candidate codes as enums) → verifier | yes, ~400 tokens, background |
| Reasoner, pricing, answer | unchanged from v3 | liability, s.199A, verified amounts, provenance labels, trace-based explanations | no |

## Test discipline

Each hold-out set is written and committed before the code it measures, run once blind, and then
joins the regression gate. Results: `scripts/golden/results/`.

| Set | Status | Rules | With org LLM |
|---|---|---|---|
| Audit probes (43) | regression gate | 43 | 43 |
| Hold-out 1 (50) | regression gate | 49 | — |
| Hold-out 4 (50) | blind for phase 2 | 27 | 29 |
| Hold-out 5 (50) | **blind for phase 4** | **32** | **35** (before the translation faithfulness fix) |

```bash
python3 scripts/dictionary_check.py --load       # validate the dictionary and write it into the DB
python3 scripts/golden/run_golden.py --cases holdout5 [--ai]
bash scripts/verify.sh                           # every gate
```
