# AI-BMS

## Run locally
1. `cp .env.example .env` and set a local password
2. `docker compose up -d` (starts PostgreSQL)
3. `cd backend && python -m venv .venv`
4. Activate: `source .venv/bin/activate` (Windows: `.venv\Scripts\activate`)
5. `pip install -r requirements.txt`
6. `uvicorn app.main:app --reload`
7. Open http://localhost:8000/docs

## Test
`cd backend && pytest -v`
