# DriveLegal chatbot — hand-over

    frontend/   React PWA. Build: `npm install && npm run build`  → dist/
    backend/    FastAPI. Run:  `pip install -r requirements.txt && uvicorn api:app --port 8003`
                The ONLY database config file: backend/config/db.config
    database/   law_graph/ (audited, read-only)  ·  dump/ (Postgres schema + data)  ·  load.sh / dump.sh

The backend serves the built frontend at `/` (it looks for ../frontend/dist or apps/pwa/dist).
External services: the org Ollama (OLLAMA_URL) and the Bhashini/OneMT translator (DL_TRANSLATOR_*), see backend/.env.example.
