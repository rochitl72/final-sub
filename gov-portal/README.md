# DriveLegal Data Portal ("gov-portal")

A data entry and audit portal for government transport officials to
verify, correct, and extend the traffic-fine dataset behind the DriveLegal
citizen chatbot. Lives entirely in this `gov-portal/` folder, separate from
the main app in `apps/` and `backend/`.

Full design rationale: `claude/task-c-data-portal-plan.md` in the project.

## Why this exists

Task A's audit of the chatbot's dataset found 615 of 706 state-level fine
rows unverified against any primary source, zero provenance fields
anywhere in the original graph, and a scraping effort that could not fill
the gap (9 of 44 official portals responded, none machine-readable). The
officials who actually publish these fines are the only remaining source.
This portal is the form that lets them fix and extend the dataset directly
— with a mandatory paper trail, a second official's sign-off before
anything takes effect, and a public page that shows the gaps rather than
hiding them.

## Architecture

- **Backend**: FastAPI (`backend/app/`), its own Postgres database
  (`data_audit_portal` on the project's Postgres server -- separate from
  the main chatbot's `drive_legal` database; see "Database" below), tables
  created automatically on first run. Named-official JWT auth, separate
  from the citizen app's anonymous device-ID auth (`backend/app/auth.py`
  vs. the main app's `backend/auth.py`).
- **Frontend**: React + TypeScript + Vite + Tailwind (`frontend/`), white-
  and-blue formal theme, same brand blue and logo as the citizen PWA.
- **Reference data** (`backend/reference/`): read-only copies of
  `data/drivelegal.db`, `data/audit/review_queue.csv`, and
  `data/audit/ledger.json` from the main project. **Never written to.**
  Every correction or addition an official makes lands in `gov_portal.db`
  instead, as a dated, sourced, attributed row — the same "additive
  overlay, never touch the base graph" principle the main app already uses
  in `backend/patch_engine.py`. An approved submission is mirrored into
  `approved_patches` in that same table's shape, so promoting it into the
  live chatbot is a row copy, not new code.

## Database

The portal's own tables (users, audit_log, review_items, submissions,
approved_patches) live in the `data_audit_portal` Postgres database.
`backend/reference/*` (the read-only mirror of the audited dataset) stays
local SQLite, untouched, as designed -- only the portal's own workflow
state moved to Postgres.

Connecting from a laptop needs the SSH tunnel open first:
```bash
ssh -p 2202 -N -L 5433:127.0.0.1:5432 rochit@10.24.6.128
```
Running directly on the server itself needs no tunnel (connect to
`127.0.0.1:5432` there instead). Either way, set `DATABASE_URL` in
`backend/.env` (copy `backend/.env.example` and fill in the real password
-- `.env` is gitignored, never commit it).

The first app startup runs `CREATE TABLE IF NOT EXISTS` for all five portal
tables and, if `users` is empty, seeds the 3 demo accounts and the 2,365
review-queue rows -- same seeding behavior as before, just against
Postgres now instead of a local SQLite file.

## Running it

```bash
# Backend
cd gov-portal/backend
pip install -r requirements.txt
cp .env.example .env   # then fill in the real password
uvicorn app.main:app --reload --port 8001
# First run creates the Postgres tables and seeds 3 demo accounts +
# 2,365 review items from review_queue.csv

# Frontend (separate terminal)
cd gov-portal/frontend
npm install
npm run dev -- --port 5174
# Visit http://127.0.0.1:5174
```

## Demo accounts (seeded on first run — change these before any real use)

| Username              | Password       | Role           | Jurisdiction        |
|------------------------|----------------|----------------|----------------------|
| `central.admin`        | `ChangeMe123!` | central_admin  | all of India         |
| `tn.transport.commr`   | `ChangeMe123!` | approver       | Tamil Nadu           |
| `tn.rto.chennai`       | `ChangeMe123!` | contributor    | Tamil Nadu / Chennai |

The public transparency page needs no login: `/transparency`.

## What's implemented

- Named-official auth (JWT, 8-hour sessions, roles: contributor / approver
  / central_admin), jurisdiction-scoped to a state.
- Review queue seeded from the Task A audit's own `review_queue.csv`
  (2,365 items), filterable by state, workflow status, and free text.
- A unified submission workflow for both corrections to existing review
  items and brand-new additions (missed violations, missed fines, local
  aliases, missed statutory references) — every submission requires a
  gazette/notification number and date; there is no path around this.
- **Maker-checker**: nobody can approve or reject their own submission.
- **Statutory-ceiling guardrail** (`backend/app/guardrails.py`): a proposed
  fine is checked live against the audited `provision` table's max_fine;
  a contributor is hard-blocked from exceeding it (this is the exact shape
  of the Section 177A bug Task A found — ₹1,500 charged against a
  ₹500–1,000 statutory ceiling — made impossible to re-enter through this
  form); an approver may override with a mandatory justifying note.
- Full audit log of every action by every official, with a per-user "my
  activity" view for contributors who can't see the full log.
- A national coverage dashboard (state-by-state fine-row counts and
  verified%), with Tamil Nadu marked as this project's focus state — the
  one taken all the way through with real officials, while other states
  still sit on the central fallback schedule.
- A no-login public transparency page showing the identical coverage
  numbers the authenticated dashboard shows — deliberately the same
  numbers, not a rosier public-facing version.

## What's deliberately not built (see the plan doc's open questions)

- Wiring `approved_patches` into the live chatbot's own `patch_engine.py`
  table (a row-copy sync job, not new code — left as a follow-up since it
  touches the main app).
- Email/SMS invitations for new official accounts (central_admin creates
  accounts via `POST /api/auth/users` today; no notification is sent).
- A true India outline map for the heatmap (shipped instead as a ranked,
  sortable coverage grid — every one of 36 states is legible at a glance,
  which a 36-region SVG outline is not).
- Production secrets handling: `GOV_PORTAL_JWT_SECRET` must be set via
  environment variable before any real deployment; it defaults to an
  obviously-dev value otherwise.

## Testing

`smoke_test.py` (Playwright) exercises the full stack end to end: public
transparency page, contributor login, review queue, submitting a
correction with provenance, the new-entry form, approver login,
maker-checker approval, and the audit log showing both actions. Run both
servers, then `python3 smoke_test.py` from `gov-portal/`.
