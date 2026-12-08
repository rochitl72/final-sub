# DriveLegal — architecture audit & migration blueprint
Target stack: PostgreSQL (+pgvector if warranted) · FastAPI (async-first) · React (TS)

Audited against the working tree at `~/drivelegal-app` (backend 18,462 LOC incl. `scenario/`
and `dictionary/`; PWA 3,568 LOC). README/docs/comments were treated as untrusted and every
claim below is from code or from the committed measurement logs in `scripts/golden/results/`.

---

## 0. Two corrections to the brief

**(a) The React migration is ~80% already done.** `apps/` contains exactly one app: `apps/pwa`
— React 19, TypeScript, Vite 6, Tailwind 3, Zustand 5, react-router 6. The React Native/Expo
app is gone. Section 3C is therefore an *upgrade* (server-state layer + stream consumption +
a new primary surface), not a migration.

**(b) The PostgreSQL migration is a dialect port, not a schema design.** `backend/legal_db.py`
already holds a normalized, foreign-keyed, CHECK-constrained relational schema — 20 tables,
`provision`/`violation`/`penalty`/`liable_party`/`fact`/`violation_condition`/
`violation_relation`/`source`/`geo_node`/`edge` plus the v4 `dict_*` tables. Live row counts:

| table | rows | table | rows |
|---|---|---|---|
| `geo_node` | 1,550 | `violation` | 131 |
| `penalty` | 706 | `violation_pattern` | 131 |
| `edge` | 4,663 | `liable_party` | 172 |
| `alias` | 530 | `example` | 139 |
| `dict_lexeme` | 456 | `violation_relation` | 88 |
| `dict_atom` | 97 | `dict_term` | 70 |
| `dict_predicate` | 41 | `violation_condition` | 31 |
| `provision` | 19 | `fact` | 12 |

Most of this ports with a search-and-replace. The genuinely hard part is **session state**,
which lives in process memory, not in SQLite at all.

---

## 1. AI & LLM engineering audit (current state)

### 1.1 The headline measurement

From the committed blind hold-out logs (`scripts/golden/results/`), hold-out 5, 50 unseen cases:

| path | cases passed | total wall time | per case |
|---|---|---|---|
| rules only | **32 / 50** | **0.7 s** | 14 ms |
| rules + org LLM | **35 / 50** | **239.0 s** | 4.8 s |

**The LLM buys +3 cases (+6 pp) for a 341× increase in wall time.** Every architectural
recommendation in this document follows from that single row. The deterministic engine is not
a fallback — on this evidence it is the product, and the LLM is a tail-case refinement that
should never sit on the critical path.

### 1.2 Token efficiency & context management

**Two complete generations of the pipeline are live simultaneously.** The v4 path
(`scenario/` + `dictionary/`) and the v3 path (`dynamic_chatbot.py` 2,508 LOC +
`dialog_manager.py` 1,928 + `llm_chatbot.py` 579 + `offline_engine.py` 548 +
`clarification_engine.py` 485 ≈ **6,048 LOC**) are both wired in at `api.py:221-223`:

```python
get_dialog_manager(
    freeform_fn = lambda s, t: handle_freeform(s, t),       # v3 llm_chatbot
    dynamic_fn  = lambda s, t: dynamic_extract_and_reply(s, t),  # v3 dynamic_chatbot
)
```

and `dialog_manager.py` still lazily imports `dynamic_chatbot` at lines 900, 1228, 1406, 1421.
The cost difference is measured, not estimated:

| path | mean prompt tokens | median | max | calls / 50 cases | mean latency |
|---|---|---|---|---|---|
| v3 legacy (`holdout2_llm_calls_legacy_on`) | **1,158** | 1,787 | 1,942 | 25 | **15.95 s** (max 42.5 s) |
| v4 (`holdout5_llm_calls`) | **301** | 354 | 602 | 32 | **7.73 s** (max 18.8 s) |
| v4 (`holdout4_llm_calls`) | 393 | 406 | 419 | **8** | 9.09 s |

So the same product is paying either ~300 or ~1,800 prompt tokens per call depending on which
generation of code a turn happens to route through. **This is the single biggest token finding,
and the fix is a deletion, not an optimization.**

Specifics on the expensive path — `_build_narrate_system_prompt()` (`dynamic_chatbot.py:1200`)
assembles, on every turn: persona block + context lines + `subgraph_for_llm(..., limit=12)` +
a verbatim "COHERENCE RULES (always enforce)" block + an "ADDITIONAL INSTRUCTIONS" block +
a trailing `<<SLOTS>>` protocol. The subgraph has an `lru_cache(maxsize=256)`
(`graph_engine.py:750`) but **the assembled prompt is not cached** — the string is rebuilt and
re-sent every turn.

Other context findings:
- **No provider-side prefix/prompt caching.** `llm_provider.ollama_chat()` sends `system` +
  `prompt` fresh on each call. `keep_alive=30m` keeps the *model* resident, not the KV prefix.
- **No conversation summarization anywhere.** `llm_provider._render()` flattens the entire
  conversation into `"Conversation so far:\n…"`; v3 `handle_freeform` takes a fixed
  `history[-6:]` window. There is no token budget and no summarize-on-overflow.
- **Genuinely good:** `nlu.py` removes whole categories of traffic from the LLM entirely —
  `smalltalk_reply()`, 15 `_FAQ` regex entries (DigiLocker, e-challan, contesting, compounding,
  §207 seizure, Good Samaritan, towing…), `meta_reply()` for recall/recap/location. These are
  instant, free, and were added because evals showed the LLM answering them *wrongly*. That is
  the right instinct, applied in the right place.

### 1.3 Pipeline & orchestration

This is the strongest part of the system and it deserves to be said plainly.

- **Provider is config-driven, not hard-coded.** `llm_provider.provider()` resolves
  `LLM_PROVIDER` → ollama | groq, with `OLLAMA_PREFERENCE` (16 models, biggest-first) picking
  from `/api/tags` when `OLLAMA_MODEL` is unset. Switching models is an env change.
- **The LLM has exactly four jobs** and the docstring's claim is actually true in code:
  story→JSON extraction, a one-line human lead, open questions that are then grounded, and
  translation when Sarvam can't. It never decides an amount.
- **Schema-constrained decoding**, not JSON-mode-and-hope: `payload["format"] = schema`
  (`llm_provider.py:231`) uses Ollama's constrained decoding so enum values and shape are
  guaranteed. This is the correct mechanism and most teams don't use it.
- **Gating is strict and layered.** `llm_allowed()` (`scenario/engine.py:87`) refuses prompt
  injection (`_INJECTION`), off-topic asks (`_OFFTOPIC_ASK`), false legal premises
  (`_PREMISE`), and anything under 6 words. `needs_llm()` (`scenario/extract_llm.py`) requires
  genuine unexplained gap clauses or ≥2 ambiguous third parties. `_llm_worth_it()` requires
  ≥18 words **and** (≥2 clauses or a collision). Result: 8 LLM calls across 50 cases in
  hold-out 4 — 0.16 calls per case.
- **Resilience primitives already present:** circuit breaker (3 consecutive failures → skip
  the LLM for 30 s, `_BREAK_AFTER`/`_BREAK_FOR`), bounded concurrency
  (`threading.BoundedSemaphore`, `OLLAMA_MAX_PARALLEL` default 2), thinking-token stripping
  (`_THINK_RE`), 400-retry without `think` for older servers, timing capture.

Where it is over-relying on the LLM: **nowhere on the facts — but everywhere on parsing.**
The model's main remaining job is turning a free-text story back into the structured scene the
user could have entered directly. That is a *UI* problem being solved with tokens, which is
section 2.

What is missing: **no cache of any kind on LLM results** — not semantic, not even exact-match.
Two users asking the identical question in the same city both pay full price.

### 1.4 RAG / retrieval / grounding

**There is no RAG, no embeddings, and no vector store anywhere in the backend** (grepped:
the only hit is an unrelated dataset tool). This is a defensible design choice, and I would
not reverse it.

The grounding mechanism is a **dictionary + pattern matcher over a normalized DB**: 70 terms,
41 predicates, 456 lexemes across many languages/scripts, 97 atoms, and one pattern for each
of the 131 offences (`violation_pattern`, 131 rows). Clauses are resolved to a doer and a
modality (happened / hypothetical / reported / question / denied), patterns generate offences,
specific beats general, and non-motor vehicles and non-happened scenes are never charged. For
statutory work this is *more* precise than nearest-neighbour retrieval, and it is auditable —
you can explain why an offence was charged. Embeddings would trade that away.

The retrieval analogue is `subgraph_for_llm(bucket, state, city, vehicle, limit=12)`, and
critically it is **provenance-gated**: only sourced/verified amounts enter the model's context,
so "never invent an amount" is enforced at the data layer, not just asked for in the prompt.

**Hallucination guardrails are the best-engineered part of the codebase.** Three independent
layers:
1. `llm_reply_problems(reply, allowed_amounts, allowed_sections, session)` (`nlu.py`) rejects
   any ₹ amount not in the allowed set, any section that doesn't prefix-match an allowed one,
   and any leaked internal code (`_CODE_RE`).
2. `sanitize_lead()` (`nlu.py`) is stronger still — it splits the LLM's reply into sentences
   and **drops every sentence containing a number, a section, a fine/penalty/jail word, or a
   slot question** (`_LEAD_DROP_RE`), keeping at most two fact-free sentences. The LLM
   contributes tone; the grounded template contributes every fact.
3. `verify_merge()` / `scenario/verifier.py` gates LLM extraction patches before they can
   change the case.

**Where pgvector would genuinely earn its place** (narrow, phase 4, not now):
- FAQ matching beyond 15 hand-written regexes — embeddings scale, regexes don't.
- A nearest-neighbour pass over the 456 lexemes / 139 examples *before* paying ~300 tokens for
  the translation call on an unmatched message.
- A semantic answer cache (see 4.3).
It is not needed for grounding and should not be put on the critical path.

### 1.5 Latency & throughput

**The critical production bug: every route is `async def`, and every network call is
synchronous `httpx`.**

`session_turn` (`api.py:623`) is declared `async def`, and inside it calls `dm.turn()`, which
synchronously reaches `llm_provider.ollama_chat()` → `httpx.post(..., timeout=60s)`. Because
the handler is a coroutine, **that blocking call blocks the entire event loop**: one slow turn
stalls every other concurrent request, including `/api/health`. Every network call in the
backend is sync — `llm_provider.py:231,234,281`, `llm_chatbot.py:70,269`,
`sarvam_service.py:130,195,241,292`, `gov_scraper.py:301`, `update_orchestrator.py:144`.

Note the irony: declaring these handlers `async def` is **worse** than leaving them `def`. A
plain `def` handler runs in Starlette's threadpool and would concurrently serve other users.
As written, effective concurrency for LLM-bearing turns is ~1 per worker.

Compounding it:
- `threading.BoundedSemaphore` (`llm_provider.py:92`) is thread-based and invisible to the
  event loop, so it cannot shed load correctly for async callers.
- `_cloud_status_checker()` (`api.py:117`) is a daemon thread with `time.sleep(60)` — a
  sensible workaround for a real problem (health checks were timing out the client's 5 s
  budget) but it is a thread-based patch on an async server.
- **Zero streaming.** No `StreamingResponse`, no `text/event-stream`, no `EventSource`, no
  `ReadableStream` in either the backend or the PWA (grepped — nothing). TTFT equals total
  latency. The user stares at a spinner for a measured mean of 7.73 s (max 18.8 s) on the v4
  path, 15.95 s (max 42.5 s) on the legacy path.
- Progressive refinement *does* exist — `_start_refinement()` (`scenario/engine.py:509`) spawns
  a daemon thread, guards against staleness with `_turn_seq`, and pushes to `session["_updates"]`
  which the client **polls** at `GET /api/session/{id}/updates`. The semantics are right; the
  transport is a polling loop that should be SSE.
- Startup cost: `json.loads(path.read_text())` of `data/compiled/drivelegal_graph.json`
  (1.4 MB; the v5 serving variant is 6.3 MB) — **per worker process**.

### 1.6 Observability, evaluation & reliability

**The evaluation discipline here is better than most production teams have, and it should be
preserved through the migration rather than rebuilt.** Hold-out sets are written and committed
*before* the code they measure (`491ac1a` commits 50 unseen conversations "unrun"), run once
blind, then join a regression gate. `scripts/verify.sh` runs every gate. Per-call prompt
tokens, output tokens and wall seconds are logged to `*_llm_calls.jsonl`. That is how the
numbers in this document exist at all.

Current state: audit probes 43/43 · hold-out 1 49/50 · hold-out 4 27→29 · hold-out 5 32 rules
/ 35 AI (blind).

The gaps are all in *production* observability, not in evaluation:
- **No per-turn token/cost accounting in production.** It exists only in the eval harness.
  `last_stats()` (`llm_provider.py:124`) is a single module-level dict overwritten by every
  call — under any concurrency it reports someone else's request.
- No correlation/request IDs, no structured logging, no metrics endpoint, no tracing, no
  alerting. Failures are visible only as log lines.
- **No feedback capture at all** — no thumbs, no "was this right", no table for it. For a
  government legal service this is also an accountability gap.
- Rate limiting is in-process: `_RATE = defaultdict(deque)` (`api.py:453`), 40 turns/min keyed
  on user id or client IP. Correct algorithm, but it silently multiplies by worker count.
- `_SESSION_LOCKS: dict = {}` (`scenario/engine.py:494`) is **never evicted** — an unbounded
  per-session RLock dict, i.e. a slow memory leak keyed on session id.
- Auth: JWT HS256, secret from `SESSION_SECRET` env with a generated-and-chmod-600 file
  fallback, and it explicitly refuses the shipped default (`auth.py:41-53`) — good. But
  `JWT_EXPIRY_SEC = 30 * 24 * 3600` (**30 days**) with no refresh token and no revocation list
  is too long for a government service.
- `_authorize_session` (`api.py:444`) ties a session to its owner, and unauthenticated sessions
  are 128-bit capability URLs. Reasonable, but worth an explicit decision for a public service.
- CORS defaults to `*` (`api.py:135`), overridable by `DRIVELEGAL_CORS_ORIGINS`.

---

## 2. Is a chatbot even the right form?

**Largely no — and the codebase has already half-admitted it.**

### 2.1 What the product actually does

It resolves a described situation to: the offence(s), the correct amount for a specific
state/city, who is liable, and what to do next — with provenance. That is a **structured
lookup with jurisdiction and liability resolution** over 131 offences, 706 penalties, 12 gating
facts and 1,550 geo nodes. It is not an open-ended conversation, and the answer has a fixed
shape every time.

### 2.2 Where free-form chat actively hurts

- **The LLM's main job is undoing the ambiguity the chat box created.** Extraction exists to
  turn prose back into (actor, vehicle, offence, place, facts) — fields the user could have
  supplied in three taps. We pay ~300 tokens and ~7.7 s to recover structure that a form
  captures in zero tokens and 14 ms.
- **Chat hides the question the system actually needs answered.** `fact` has 12 rows and the
  table itself carries `question` and `chips_json` columns — the schema is explicitly designed
  to *ask* with chips. Burying that in prose turns one tap into a multi-turn exchange.
- **Chat invites exactly the inputs that must be refused.** `_INJECTION`, `_OFFTOPIC_ASK`,
  `_PREMISE` and `UNSAFE_RE` exist because an open text box attracts jailbreaks, "write me a
  script", false premises ("helmets are optional now") and bribery questions. A structured
  surface removes most of that attack surface by construction.
- **Free text is where the 18 remaining hold-out failures live.** 32/50 on rules means the
  parsing of prose is the bottleneck — not the law, not the pricing.

### 2.3 Where free text is genuinely the right input

Keep it, deliberately, for two things it is uniquely good at:
1. **The opening description, in the user's own language.** For a citizen who was just stopped,
   "bike pe helmet nahi tha aur DL ghar pe reh gaya" is far easier than navigating a taxonomy.
   The 456-lexeme multilingual dictionary is built precisely for this.
2. **The long tail** — multi-party collisions, borrowed/stolen vehicles, third-party liability.
   This is where the LLM's +3 cases actually come from.

### 2.4 The reform: invert the default

**Case Builder as the primary surface; chat as one of its entry paths.**

```
┌─ What happened ──────────────────────────────┐   searchable offence picker, 131 items
│  [ no helmet ×] [ no licence ×]   + add      │   grouped by `grp`; 530 aliases power search
├─ Where ──────────────────────────────────────┤   map / state+city (LocationModal exists)
├─ Vehicle ────────────────────────────────────┤   26 vehicle_class rows as chips
├─ Who was involved ──────────────────────────┤   you / someone else / owner / pillion
└─ [ facts asked as chips from fact.chips_json ]┘   only the facts that gate the matched offences
```
Deterministic, 14 ms, zero tokens, fully auditable — and it is the *same* engine, just fed
structured input instead of prose.

**Free text becomes a fast path into that form, not a replacement for it.** The user types or
speaks their story; extraction runs; and the result is presented as an **editable case file** —
chips the user can correct — rather than silently committed. This is the key move: it turns the
LLM from an oracle into a form-filler whose work the citizen verifies. For a government service
that posture is not just cheaper, it is the defensible one.

**The answer becomes a structured artifact, not a paragraph.** Much of this exists already —
`FineCard.tsx`, `Provenance.tsx`, `ScenarioCards.tsx`, `MultiSelect.tsx`, and `chip_ids` in
`TurnBody`. Compose them into one panel: offence card(s) · amount with provenance badge ·
liability per person · what to do next · contest-letter template (already built, per `d70a4b6`)
· a citable case reference the user can print or take to a magistrate.

**Expected effect.** If the builder handles the common path, LLM calls drop from 32/50 toward
the genuinely ambiguous tail, and the 0.7 s route becomes the default rather than the fallback.
Streaming then matters far less, because most answers are instant.

### 2.5 What *not* to do

Do not make the answer "generative UI" in the sense of letting a model choose the layout. The
answer shape is fixed and legally consequential; a model picking components introduces variance
where the product needs none.

---

## 3. Migration blueprint

### 3A. PostgreSQL

**Port, don't redesign.** `legal_db.SCHEMA` → Postgres is mostly mechanical:

| SQLite today | Postgres |
|---|---|
| `INTEGER PRIMARY KEY` | `GENERATED ALWAYS AS IDENTITY` |
| `TEXT` holding JSON (`vehicle_applicability`, `values_json`, `chips_json`, `condition_json`, `road_buckets`, `geo_node.data`) | `JSONB` |
| `CHECK (x IN (...))` | native `ENUM` types (`penalty_scope`, `liable_role`, `relation_type`, `verify_status`) |
| `INTEGER` as bool (`compoundable`, `bailable`, `permit_required`) | `BOOLEAN` |
| implicit nullability | explicit `NOT NULL` + defaults |

Split into two schemas in one database:
- **`law`** — read-mostly, migrated from `data/drivelegal.db`: `source`, `provision`,
  `violation`, `violation_provision`, `alias`, `example`, `vehicle_class`, `penalty`,
  `liable_party`, `fact`, `violation_condition`, `violation_relation`, `geo_node`, `edge`,
  `dict_term`, `dict_predicate`, `dict_lexeme`, `dict_atom`, `violation_pattern`, `meta`.
- **`app`** — read-write, from `backend/data/chats.db`: `users`, `sessions`, `messages`.

**New tables the system needs and does not have:**

```sql
-- the thing that is currently only in process memory
CREATE TABLE app.session_state (
  session_id   TEXT PRIMARY KEY REFERENCES app.sessions(id) ON DELETE CASCADE,
  turn_seq     BIGINT NOT NULL DEFAULT 0,      -- promotes session["_turn_seq"]
  case_file    JSONB  NOT NULL DEFAULT '{}',   -- the scenario dict
  slots        JSONB  NOT NULL DEFAULT '{}',   -- state/city/vehicle/facts
  version      BIGINT NOT NULL DEFAULT 0,      -- optimistic concurrency
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- production token/cost/latency accounting (today: eval logs only)
CREATE TABLE app.turn_telemetry (
  id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  session_id    TEXT NOT NULL,
  turn_seq      BIGINT NOT NULL,
  route         TEXT NOT NULL,          -- 'rules' | 'faq' | 'llm_extract' | 'translate' | 'refine'
  llm_used      BOOLEAN NOT NULL,
  prompt_tokens INT, output_tokens INT,
  model         TEXT, provider TEXT,
  cache_hit     BOOLEAN NOT NULL DEFAULT false,
  wall_ms       INT NOT NULL,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
) PARTITION BY RANGE (created_at);

-- accountability: which amount, with what provenance, was shown to whom
CREATE TABLE app.answer_audit (
  id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  session_id     TEXT NOT NULL,
  violation_code TEXT NOT NULL,
  penalty_id     INT,
  amount         INT,
  verify_status  law.verify_status,
  citation_url   TEXT,
  shown_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE app.feedback (            -- does not exist today at all
  id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  session_id TEXT NOT NULL, turn_seq BIGINT,
  verdict    SMALLINT NOT NULL CHECK (verdict IN (-1, 1)),
  note       TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE app.review_queue (        -- patch_engine proposals + human verdict
  id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  proposed    JSONB NOT NULL,
  source_url  TEXT,
  status      TEXT NOT NULL DEFAULT 'pending'
              CHECK (status IN ('pending','approved','rejected')),
  reviewer    TEXT, reviewed_at TIMESTAMPTZ,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

**What should NOT move into Postgres:** the compiled graph. `graph_engine` loads
`drivelegal_graph.json` and serves `subgraph_for_llm` / `quick_fine` from in-memory dicts in
microseconds. Postgres is the *source of truth* (it already is, via `legal_db.export_graph()`);
the in-memory artifact stays the *serving* form. Rebuild it on law-version change and keep the
existing compile step. Moving hot graph traversal into SQL would be a straight regression.

**Indexing:**
- B-tree: `messages(session_id, id)` (exists), `sessions(user_id, updated_at DESC)`,
  `penalty(violation_code, scope, state_code, city_code)` composite — this is the hot pricing
  lookup, `turn_telemetry(created_at)` per partition.
- **`pg_trgm` + GIN on `alias.phrase` and `example.text`** — this is the high-value index. It
  replaces part of `violation_resolver`'s fuzzy matching with indexed trigram similarity and
  directly attacks the 18/50 parsing failures, at zero token cost.
- GIN on `geo_node.data`, `session_state.case_file`, `review_queue.proposed` (JSONB containment).
- HNSW/IVFFlat: **only in phase 4**, and only on the three narrow uses in §1.4. HNSW for
  `faq_embedding` (tiny, read-heavy, build cost irrelevant); IVFFlat only if a table ever grows
  past ~100k rows, which on this data it will not.

**Pooling:** SQLAlchemy 2.0 async + `asyncpg`. Size it explicitly —
`workers × (pool_size + max_overflow) ≤ max_connections − admin headroom`. Two pools: a small
read-only one for `law` (long-lived, cacheable) and the main one for `app`. See §4.1 for the
streaming-specific pooling trap.

### 3B. FastAPI (async-first)

```
backend/
  core/        config.py  logging.py  security.py  deps.py  errors.py
  db/          engine.py  models/  migrations/        # SQLAlchemy 2.0 + Alembic
  schemas/     turn.py  session.py  fine.py  events.py # Pydantic v2, incl. SSE event union
  routers/     sessions.py  turns.py  catalogs.py  auth.py  admin.py  health.py
  llm/         provider.py  gating.py  prompts.py  cache.py
  engine/      dictionary/  scenario/  graph/          # UNCHANGED, stays sync
  services/    turn_service.py  pricing.py  telemetry.py  review.py
  workers/     tasks.py                                # ARQ/Dramatiq
```

**The async conversion rule: `async def` only when the body is awaitable end to end.**

1. **I/O → truly async.** Replace every `httpx.post/get` with one shared
   `httpx.AsyncClient` (connection reuse, which the current code also lacks). Replace
   `threading.BoundedSemaphore` with `asyncio.Semaphore`. The circuit breaker's module-level
   `_fail` dict moves to Redis (or stays per-worker with that documented as intended).
2. **CPU-bound → stays sync, dispatched to a thread.** `scenario/`, `dictionary/` and
   `graph_engine` are pure-Python matching. Do **not** async-ify them. Call them via
   `await anyio.to_thread.run_sync(...)`, and keep a bounded thread pool so 131-pattern
   matching under load can't starve the loop.
3. **Health/catalogs** become genuinely async and cheap; `_cloud_status_checker`'s daemon
   thread becomes an `asyncio` task on a repeating interval.

**SSE design — and one product-specific constraint that changes the usual answer.**

The standard advice is "stream the model's tokens". **Here you must not.** `sanitize_lead()`
and `llm_reply_problems()` validate the *complete* reply before it is allowed on screen —
streaming raw tokens would put an unvalidated ₹ amount in front of a citizen, which is exactly
the failure mode the whole architecture is built to prevent.

So **stream stages, not tokens**:

```
event: status   {"stage":"matching",  "detail":"reading what happened"}
event: status   {"stage":"jurisdiction","detail":"Chennai, Tamil Nadu"}
event: case     {"offences":[...], "actors":[...]}          # editable case file
event: answer   {"cards":[...], "provenance":[...]}         # validated, final
event: refined  {"replace_last":true, "cards":[...]}        # background refinement
event: done     {"turn_seq":41,"tokens":{"prompt":301,"output":62}}
event: error    {"code":"llm_offline","fallback":"rules"}
```

This replaces the `/api/session/{id}/updates` polling loop with identical semantics — the
existing `replace_last` flag and `_turn_seq` staleness guard map onto it directly — and it gives
the user motion during the 7.7 s instead of a spinner. Use SSE, not WebSockets: the traffic is
one-way server→client, SSE survives proxies better, and it reconnects natively.

**Background work:** `asyncio.create_task` for fire-and-forget telemetry and audit writes; a
real queue (ARQ — asyncio-native, Redis-backed) for `gov_scraper`/`update_orchestrator` runs,
patch generation, chat-title summarization, trigram/embedding backfill, and the scenario
refinement that is currently a raw daemon thread.

### 3C. React (upgrade, not rewrite)

Keep: React 19, Vite, Tailwind, Zustand, the existing offline engine
(`apps/pwa/src/offline/`), and all the presentational components.

**Add a server-state layer.** `apps/pwa/src/lib/api.ts` currently hand-rolls a 7-day
localStorage catalog cache (`CACHE_TTL_MS`, `CACHE_VERSION`) and a one-shot retry interceptor.
Replace both with **TanStack Query** (`staleTime` for catalogs, `persistQueryClient` to
localStorage for offline, built-in retry/backoff/dedupe). Zustand keeps only true client state:
draft message, selected offences, UI.

**Consume SSE with `fetch` + `ReadableStream`, not `EventSource`.** This matters: every request
attaches a device JWT via an axios interceptor, and **`EventSource` cannot set an
`Authorization` header.** Use `fetch` with the header and read the stream, or move to a
short-lived query-token — the former is cleaner.

```tsx
// useTurnStream.ts — one hook owns the whole turn lifecycle
export function useTurnStream(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ message, turnId }: { message: string; turnId: string }) => {
      const res = await fetch(`/api/session/${sessionId}/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ message, turn_id: turnId }),
      });
      if (!res.body) throw new Error('no stream');
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      for (let buf = ''; ;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += value;
        let i;
        while ((i = buf.indexOf('\n\n')) !== -1) {
          const frame = buf.slice(0, i); buf = buf.slice(i + 2);
          const ev = parseSse(frame);                 // {event, data}
          useChat.getState().applyEvent(turnId, ev);  // single reducer, see §4.2
        }
      }
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['sessions'] }),
  });
}
```

**Component hierarchy:**
```
App
└─ SessionLayout            TanStack Query: sessions, history
   ├─ SessionList
   └─ CaseWorkspace
      ├─ CaseBuilder        ← new primary surface (§2.4)
      │  ├─ OffencePicker   searchable over 530 aliases
      │  ├─ JurisdictionPicker  (LocationModal + IndiaMap, exist)
      │  ├─ VehiclePicker
      │  └─ FactChips       driven by fact.chips_json
      ├─ CaseFile           editable extraction result, chips the user corrects
      ├─ AnswerPanel        FineCard · Provenance · Liability · NextSteps · ContestLetter
      └─ ChatPanel          free-text / voice entry → feeds CaseBuilder
```

**Optimistic UI & interruption:** generate `turn_id` client-side, render the user's message
immediately, apply stream events into that turn slot, reconcile on `done`. On disconnect,
reconnect with `Last-Event-ID`; if the network is gone, fall through to the existing offline
engine behind the *same* store actions so the UI is identical online and offline. Render
Markdown with `react-markdown` + `rehype-sanitize` (the current `ChatBubble` should not trust
server HTML).

---

## 4. Pitfalls of the target stack, and how to pre-empt them

### 4.1 Concurrency & async

- **Connection exhaustion during streaming.** A connection held for the life of an SSE response
  will exhaust the pool at modest concurrency. Rule: **acquire → query → release → then
  stream.** Never hold a session across `yield`. Load everything the stream needs before the
  first event, or re-acquire briefly per event.
- **Event-loop starvation by the matcher.** The deterministic engine is fast (14 ms/case) but
  it is pure CPU. At 200 concurrent turns that is real loop time. Dispatch through
  `anyio.to_thread.run_sync` with a bounded pool, and keep the 14 ms figure as a regression
  assertion so it never silently becomes 140 ms.
- **Workers.** `gunicorn -k uvicorn.workers.UvicornWorker -w (2×cores)+1`, but the ceiling is
  really memory: each worker loads the 1.4 MB graph (6.3 MB for the v5 serving artifact) plus
  the dictionary. Measure RSS per worker before choosing `-w`. Use `--preload` carefully — it
  can share the loaded graph via copy-on-write, which is a meaningful saving here.
- **Per-worker state that silently breaks on `-w > 1`** — enumerate and decide for each:
  `_RATE` rate limiter (→ Redis), `_fail` circuit breaker (→ Redis or accept), `_SESSION_LOCKS`
  (→ advisory locks or Redis; **and bound it, it currently leaks**), `last_stats` (→ per-request
  context, it is broken under concurrency today), `_tags_cache`, `lru_cache` on subgraph
  (harmless duplication), the in-process session store (→ `app.session_state`).

### 4.2 State & memory sync

Three writers can touch one conversation: the user's turn, the background refinement, and the
React optimistic state. The codebase already has the right primitive — `_turn_seq` with a
staleness check in `_start_refinement`. **Promote it to the database and make it the contract:**

- `session_state.turn_seq` is monotonic; every write does
  `UPDATE … SET version = version + 1 WHERE session_id = $1 AND version = $2` and a zero
  rowcount means "someone else moved first — re-read and retry".
- Every SSE event carries `turn_seq`. The React reducer **drops any event whose `turn_seq` is
  older than the turn it is currently rendering** — this is the single rule that prevents a
  late background refinement overwriting a newer answer, which is exactly the bug
  `_start_refinement` guards against in-process today.
- Keep one reducer (`applyEvent`) as the only path that mutates chat state. Scattered
  `setState` calls across components is how optimistic/stream/persisted state diverges.

### 4.3 PostgreSQL scaling

- **`messages` and `turn_telemetry` growth.** Partition both by month (`pg_partman`), and set
  an explicit retention policy — a government service needs a stated one anyway, and citizens'
  stories contain vehicle numbers, locations and injuries.
- **Semantic / exact caching.** Start with an **exact-match cache in Postgres**, which costs
  nothing and will hit often: key on `hash(normalized_question, state_code, city_code,
  vehicle_class, law_version)`. `nlu._n()`-style normalization already exists. Only if measured
  hit rate justifies it, add an embedding column + HNSW for near-miss matches, with a
  similarity floor **and** a hard rule that a cached answer is invalidated by `law_version` —
  serving a stale fine amount is the worst failure this product can have.
- **Vector index trade-offs** (if you get there): HNSW gives better recall/latency but higher
  build time and memory; IVFFlat is cheaper to build but needs tuned `lists` and retraining as
  data grows. At this data scale (456 lexemes, 139 examples, a few thousand cached answers),
  HNSW with default `m=16, ef_construction=64` is fine and rebuild cost is irrelevant.

### 4.4 Security & production readiness

- **Shorten the JWT.** 30 days → 15–60 min access token + refresh token + a revocation list
  (`app.revoked_token`). Keep the existing refusal-of-default-secret logic, it is good.
- **Lock CORS** to explicit origins in deployment; `*` must not reach production.
- **Rate limiting** → Redis-backed, and add a **per-user token budget** (not just turns/min),
  since the real scarce resource is LLM tokens. `turn_telemetry` gives you the data to enforce it.
- **Prompt injection.** The regex layer (`_INJECTION`) is the weak defence; the strong one is
  structural and already built — the model cannot emit an amount, because `sanitize_lead()`
  strips every number and the template supplies facts from the DB. **Preserve that invariant
  through the migration.** It is the most valuable property the system has. Add to it: never
  interpolate user text into a system prompt (keep it in the user role), and cap input length
  (already `max_length=2000` on `TurnBody`).
- **Output sanitization**: keep `llm_reply_problems` and `sanitize_lead` as a hard gate in
  `services/turn_service.py`, with a counter in telemetry for every rejection — a rising
  rejection rate is your early warning that a model changed.
- **PII**: classify what a story contains, decide retention, and redact vehicle numbers in logs.
- **Audit**: `answer_audit` gives you "what amount, with what citation, was shown when" — for a
  government service that is a requirement, not a nice-to-have.

---

## 5. Roadmap, quick wins, and reference refactor

### 5.1 Immediate quick wins (>30% token & latency, no migration needed)

| # | Change | Measured effect | Effort |
|---|---|---|---|
| 1 | **Retire / default-off the v3 legacy path** (`dynamic_chatbot`, `llm_chatbot`, `offline_engine` narrate, `clarification_engine` — ~6,048 LOC) | prompt tokens **1,158 → 301 mean (−74%)**; LLM latency **15.95 s → 7.73 s mean (−52%)**, max 42.5 s → 18.8 s | days — it is mostly deletion |
| 2 | **Fix the async/sync boundary**: either `httpx.AsyncClient` throughout, or (one-line stopgap) change LLM-bearing handlers from `async def` to `def` so Starlette threadpools them | concurrency goes from ~1 to pool size per worker; removes head-of-line blocking of `/api/health` | stopgap: hours. Proper: ~1 week |
| 3 | **Answer instantly from rules, refine in background by default** — the mechanism already exists (`_start_refinement`, `take_updates`) | perceived latency **4.8 s → 14 ms** on the common path; accuracy cost is the 3 cases the LLM adds, which the refinement still delivers a few seconds later | days |
| 4 | **Exact-match answer cache** keyed on normalized question + jurisdiction + vehicle + law_version | 100% token saving and ~0 ms on every hit; no accuracy risk if law_version-invalidated | days |
| 5 | **Cache the assembled prompt, not just the subgraph**; drop `subgraph_for_llm(limit=12)` → measure 6/8; enable provider prefix caching | further ~20–30% off the remaining prompt tokens | days |

(1)+(3) together are the big ones, and both are *removals of work* rather than new systems.

### 5.2 Phased migration

**Phase 0 — harvest the wins (2 weeks).** Items 1–5 above. No stack change. Gate: every run of
`scripts/verify.sh` still passes 43/43 audit probes and 49/50 hold-out 1, and hold-out 5 does
not drop below 32 rules / 35 AI. Add two *new* assertions to the harness: mean prompt tokens
and p95 turn latency. From here on, **the existing blind hold-out discipline is the migration's
safety net** — that is the single most valuable thing this project already has.

**Phase 1 — PostgreSQL (3–4 weeks).** Alembic baseline; port `legal_db.SCHEMA` to the `law`
schema; port `chats.db` to `app`; lift in-process session state into `app.session_state` with
`version`; add `turn_telemetry`, `answer_audit`, `feedback`, `review_queue`; wire
`pg_trgm`/GIN on `alias`. Run dual-read (SQLite + Postgres) and diff `export_graph()` output
byte-for-byte — the function already exists and makes this verifiable. Keep the compiled
in-memory graph exactly as is.
*Milestone: `export_graph()` from Postgres is byte-identical to SQLite, and all gates pass.*

**Phase 2 — async FastAPI + SSE (3–4 weeks).** `AsyncClient`, `asyncio.Semaphore`, Redis-backed
limiter and breaker, CPU work to threadpool, the stage-based SSE endpoint, retire `/updates`
polling, ARQ for background jobs, structured logging + request IDs + real per-turn token
accounting.
*Milestone: p95 turn latency and tokens/turn visible on a dashboard; 100 concurrent turns with
no head-of-line blocking.*

**Phase 3 — React (3–4 weeks).** TanStack Query; `useTurnStream`; the single `applyEvent`
reducer with `turn_seq` ordering; **CaseBuilder as the default surface** with chat as an entry
path; editable CaseFile; AnswerPanel composition; offline parity through the same store.
*Milestone: the common path completes with zero LLM calls, and a measured drop in turns-per-
resolved-question.*

**Phase 4 — eval, caching, hardening (ongoing).** Feedback loop into the review queue; exact
then (only if justified) semantic cache; JWT/CORS/token-budget hardening; partitioning and
retention; pgvector for FAQ matching and the pre-translation nearest-neighbour pass; per-state
accuracy reporting (the known gap: amounts resolve via the central MV Act fallback far more
often than via state-specific sourced data).

### 5.3 Reference refactor — the core turn handler

**Before** (`backend/api.py:623` — async handler, sync blocking body, one JSON blob):

```python
@app.post("/api/session/{session_id}/turn",
          dependencies=[Depends(_authorize_session), Depends(_rate_limit)])
async def session_turn(session_id: str, body: TurnBody):
    s = _get_session_or_404(session_id)          # in-process dict
    s["_force_rules"] = bool(body.prefer_rules)
    dm = get_dialog_manager()
    _persist_turn_in(session_id, message=body.message, chip_id=body.chip_id)
    try:
        from scenario.engine import session_lock
        with session_lock(s):                    # threading.RLock, per-process
            out = dm.turn(s, message=body.message, chip_id=body.chip_id,
                          chip_ids=body.chip_ids, other_text=body.other_text)
            # ^ synchronous; may block the event loop up to 60s on httpx.post
    except Exception:
        log.exception("dialog_manager.turn failed")
        raise HTTPException(status_code=500, detail="Dialog engine error")
    finally:
        s.pop("_force_rules", None)
    _persist_turn_out(session_id, out, s)
    return _envelope(s, out)                     # user waited 7.7s–42s for this
```

Four problems: event loop blocked for the whole LLM call; session state is process memory;
the lock is process-local; nothing reaches the user until everything is finished.

**After** (`routers/turns.py` — async, Postgres-backed, staged SSE, validated answer):

```python
router = APIRouter()

@router.post("/api/session/{session_id}/stream")
async def stream_turn(
    session_id: str,
    body: TurnBody,
    user: User          = Depends(current_user),
    db: AsyncSession    = Depends(get_db),
    svc: TurnService    = Depends(get_turn_service),
    _rl: None           = Depends(rate_limit_redis),
):
    await svc.authorize(db, session_id, user)

    # 1. Acquire → read → RELEASE, before any streaming begins (§4.1).
    state = await svc.load_state(db, session_id)          # app.session_state row
    turn_seq = await svc.begin_turn(db, session_id, state.version, body)
    await db.commit()                                     # connection goes back to the pool

    async def events() -> AsyncIterator[ServerSentEvent]:
        def sse(ev: str, data: dict) -> ServerSentEvent:
            return ServerSentEvent(event=ev, id=str(turn_seq),
                                   data=json.dumps({**data, "turn_seq": turn_seq}))
        t0 = time.perf_counter()
        try:
            # 2. Deterministic engine: CPU-bound, stays sync, runs off the loop.
            yield sse("status", {"stage": "matching"})
            rules = await anyio.to_thread.run_sync(svc.match_rules, body.message, state)

            yield sse("status", {"stage": "jurisdiction",
                                 "detail": state.place_label})
            priced = await anyio.to_thread.run_sync(svc.price, rules, state)

            # 3. The rules answer goes out immediately — 14ms, 0 tokens (quick win #3).
            yield sse("case",   svc.case_file(rules))
            answer = svc.compose(priced)                  # grounded template, DB amounts only
            yield sse("answer", answer)

            # 4. The LLM only runs for genuine gaps, and only AFTER the user has an answer.
            if svc.llm_allowed(rules, body.message):
                yield sse("status", {"stage": "refining"})
                patch = await svc.llm_extract(body.message, rules)   # AsyncClient + asyncio.Semaphore
                merged, report = svc.verify_merge(patch, rules, body.message)
                if report["accepted"]:
                    refined = svc.compose(
                        await anyio.to_thread.run_sync(svc.price, merged, state))
                    # 5. HARD GATE — never stream raw model tokens (§3B).
                    problems = svc.validate(refined, allowed=svc.allowed_facts(merged))
                    if problems:
                        log.warning("refinement rejected: %s", problems)
                        await svc.count_rejection(problems)
                    elif svc.changed(refined, answer):
                        yield sse("refined", {**refined, "replace_last": True})
                        answer = refined

            yield sse("done", {"tokens": svc.last_tokens()})
        except LLMOfflineError as exc:
            yield sse("error", {"code": "llm_offline", "fallback": "rules",
                                "detail": str(exc)})
            yield sse("done", {})
        finally:
            # 6. Durable writes + telemetry off the response path.
            asyncio.create_task(svc.persist_turn(
                session_id, turn_seq, body, answer,
                wall_ms=int((time.perf_counter() - t0) * 1000)))

    return EventSourceResponse(events())
```

What changed, and why each matters:
- the loop is never blocked — `AsyncClient` for I/O, `to_thread` for CPU;
- the user sees the grounded answer in ~14 ms and the LLM refinement arrives later, instead of
  waiting 7.7 s for both (quick win #3, using the mechanism `_start_refinement` already proved);
- session state is a Postgres row with optimistic `version`, so multiple workers are safe;
- the DB connection is released before streaming starts;
- **the amount validation gate still runs on the complete reply** — streaming stages rather than
  tokens preserves the system's single most important invariant;
- telemetry and persistence are off the critical path and finally exist in production, not just
  in the eval harness.

---

## Appendix — open issues found during the audit

1. `_SESSION_LOCKS` (`scenario/engine.py:494`) is never evicted — unbounded memory growth.
2. `last_stats()` (`llm_provider.py:124`) is a module-level dict shared across concurrent calls;
   any token/latency number read from it today may belong to a different request.
3. `JWT_EXPIRY_SEC` = 30 days, no refresh, no revocation.
4. CORS defaults to `*`.
5. `_RATE` rate limiter and the `_fail` circuit breaker are per-process; both become
   `workers ×` more permissive under gunicorn.
6. No feedback capture anywhere in the stack.
7. Known accuracy gap carried over from the dataset work: state-specific sourced amounts are
   rare, so pricing falls back to the central MV Act schedule far more often than the
   state/city cascade implies. The cascade is architecturally correct but under-exercised —
   it needs sourced state data, not code.
8. Two personas with overlapping "never invent an amount" instructions are maintained
   independently (`dynamic_chatbot` narrate persona vs the v4 compose layer); retiring the v3
   path resolves this.
9. `data/compiled/` holds three graph artifacts (1.4 MB, 6.3 MB serving, 4.3 MB quarantine);
   which one is authoritative should be explicit in config, not implied by filename.
