PYTHON ?= python3.12
PY ?= .venv/bin/python
PIP ?= .venv/bin/pip
B := cd backend && PYTHONPATH=.

.PHONY: setup web dev run test pipeline pipeline-live validate docker up down

setup:            ## install everything for local use
	$(PYTHON) -m venv .venv
	$(PIP) install -r backend/requirements-dev.txt
	cd frontend && pnpm install --frozen-lockfile

web:              ## build the web app
	cd frontend && pnpm build

dev:              ## API on :8000 and hot-reloading web app on :5173
	($(B) ../$(PY) -m uvicorn app.main:app --reload --port 8000 &) ; cd frontend && pnpm dev

run: web          ## one process serving the built web app on :8000
	$(B) ../$(PY) -m uvicorn app.main:app --port 8000

test:             ## engine and API tests
	$(B) ../$(PY) -m pytest -q tests

pipeline:         ## headless end-to-end run with reference models, writes samples/
	$(B) ../$(PY) -m app.cli pipeline --out ../samples

pipeline-live:    ## same, plus vision models on Nebius AI Factory (needs VISWISE_NEBIUS_API_KEY)
	$(B) ../$(PY) -m app.cli pipeline --out ../samples --live --max-models 3

validate:         ## tests and pipeline, logs kept in samples/validation
	mkdir -p samples/validation
	$(B) ../$(PY) -m pytest -v tests 2>&1 | tee ../samples/validation/tests.log
	$(B) ../$(PY) -m app.cli pipeline --out ../samples 2>&1 | tee ../samples/validation/pipeline.log

docker:           ## build the image
	docker build -t viswise .

up:               ## app, two workers and Postgres
	docker compose up --build -d && echo "Open http://localhost:8000"

down:
	docker compose down
