PY := backend/.venv/bin/python

.PHONY: install seed reseed api worker web build test db
install:            ## create venv + install backend and frontend deps
	cd backend && uv venv -q .venv 2>/dev/null || true; uv pip install --python $(PY) -r backend/requirements.txt -r backend/requirements-dev.txt
	cd frontend && npm install
seed:               ## load demo data (no-op if already seeded)
	cd backend && .venv/bin/python -m app.seed
reseed:             ## wipe and reload demo data
	cd backend && .venv/bin/python -m app.seed --reset
api:                ## FastAPI on :8010 (docs at /docs)
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8010
worker:             ## standalone bulk-queue worker (use with RUN_WORKER=false)
	cd backend && .venv/bin/python -m app.worker
web:                ## Next.js dev server on :3010
	cd frontend && npm run dev
build:
	cd frontend && npm run build
test:
	cd backend && .venv/bin/python -m pytest -q tests
db:                 ## start PostgreSQL in Docker on :5441
	docker compose up -d db
