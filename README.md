# AI-BMS

AI-powered business management system for Bangladeshi SMEs.

## First-time setup
1. `cp .env.example .env` (Windows: `Copy-Item .env.example .env`) and set a local password
2. `docker compose up -d` (starts PostgreSQL on port 5433)
3. Create the test database:
   `docker compose exec db psql -U aibms -d aibms -c "CREATE DATABASE aibms_test;"`
4. `cd backend && python -m venv .venv`
5. Activate: `source .venv/bin/activate` (Windows: `.venv\Scripts\Activate.ps1`)
6. `python -m pip install -r requirements.txt`
7. Build the tables in both databases:
   - `alembic upgrade head`
   - Windows: `$env:POSTGRES_DB = "aibms_test"; alembic upgrade head; Remove-Item Env:POSTGRES_DB`
   - macOS/Linux: `POSTGRES_DB=aibms_test alembic upgrade head`

## Run
From `backend`: `uvicorn app.main:app --reload`, then open http://localhost:8000/docs

## Test
From `backend`: `pytest -v`

Tests use the separate `aibms_test` database and empty it before each test.
They refuse to run against any database whose name doesn't end in `_test`.

## Where commands run
- Docker and Git commands: from the `ai-bms` folder
- Python commands (`uvicorn`, `pytest`, `alembic`): from `backend`, with the venv active