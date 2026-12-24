# RAG operations

All commands are PowerShell, from the repository root.

## Setup (once)

    cd backend
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    cd ..\frontend
    npm ci
    cd ..

Create `backend\.env` from `backend\.env.example`. Never commit it.

## Ingestion (from `backend`, server stopped)

    python scripts\ingest_kb.py --check   # offline; exit 0 current, 2 out of date, 1 error
    python scripts\ingest_kb.py           # initial and incremental sync (Gemini)

Only `kb\policies_en.md` and `kb\policies_ar.md` are loaded. Unchanged vectors are reused.
A running server keeps the old index in memory, and loading it during a sync can interfere
with the sync, so stop the server first.

## Demo (mock LLM)

    .\scripts\Start-PayFlow-Demo.ps1            # Gemini embeddings + persistent index
    .\scripts\Start-PayFlow-Demo.ps1 -Offline   # mock embeddings, no key or network
    .\scripts\Stop-PayFlow-Demo.ps1

The demo quotes the best matching policy block using keyword overlap. It is not ALLaM and
says little about answer quality.

## Production (Gemini + FAISS + Groq `allam-2-7b`), from `backend`

    uvicorn app.main:app --host 127.0.0.1 --port 8000
    python scripts\rag_smoke_test.py --mode live   # live end-to-end check

## Tests

    cd backend;  python -m pytest -q
    cd frontend; npm test; npm run typecheck; npm run build
