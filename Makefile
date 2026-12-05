.PHONY: up down logs migrate makemigration test test-api test-web lint format typecheck shell-api psql rebuild-web rebuild-python smoke sync-nav backfill-nav reclassify contract e2e run-sips import-fixtures embed-pending reembed seed-demo-docs doc-fixtures doc-inspect eval-fixtures eval-seed eval-retrieval eval-tools eval-selftest eval-agent eval-judge-calibration eval-calibrate eval-ci eval-baseline eval-compare prod-check prod-test backup-restore-test final-check

# Default docker compose command
DC = docker compose
EVAL_GIT_SHA := $(shell git rev-parse HEAD 2>nul || git rev-parse HEAD 2>/dev/null || echo unknown)

up:
	$(DC) up -d

down:
	$(DC) down

sync-nav:
	$(DC) exec api python -m app.cli sync-nav

backfill-nav:
	$(DC) exec api python -m app.cli backfill-nav $(CODE)

reclassify:
	$(DC) exec api python -m app.cli reclassify

rebuild-web:
	$(DC) up -d --build --no-deps -V web

rebuild-python:
	$(DC) up -d --build --no-deps -V api worker beat

smoke:
	powershell -ExecutionPolicy Bypass -File scripts/smoke.ps1

logs:
	$(DC) logs -f

migrate:
	$(DC) exec api alembic upgrade head

makemigration:
	$(DC) exec api alembic revision --autogenerate -m "$(m)"

test: test-api test-web

test-api:
	cd apps/api && pytest

test-web:
	cd apps/web && npm test

lint:
	cd apps/api && ruff check .
	cd apps/web && npm run lint

format:
	cd apps/api && ruff format .
	cd apps/web && npm run format

typecheck:
	cd apps/api && mypy app tests
	cd apps/web && npm run typecheck

shell-api:
	$(DC) exec api /bin/bash

psql:
	$(DC) exec db psql -U foliopilot -d foliopilot

contract:
	$(DC) exec api python scripts/generate_contract_fixtures.py

e2e:
	powershell -Command "$$env:PLAYWRIGHT_BROWSERS_PATH='D:\caches\playwright'; npm --prefix apps/web run e2e"

run-sips:
	$(DC) exec api python -m app.cli run-sips

import-fixtures:
	$(DC) exec api python scripts/generate_import_fixtures.py

doc-fixtures:
	$(DC) exec api python scripts/generate_doc_fixtures.py

embed-pending:
	$(DC) exec api python -m app.cli embed-pending

reembed:
	$(DC) exec api python -m app.cli reembed

seed-demo-docs:
	$(DC) exec api python -m app.cli seed-demo-docs "$(EMAIL)"

doc-inspect:
	$(DC) exec -T api python -m app.cli doc-inspect "$(FILE)"

# Phase 9 Evaluation Harness Targets
eval-fixtures:
	$(DC) exec api python scripts/generate_eval_fixtures.py

eval-seed:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals seed

eval-retrieval:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals retrieval

eval-tools:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals tools

eval-selftest:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals selftest

eval-calibrate:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals calibrate

eval-baseline:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals baseline

eval-ci:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals ci

eval-agent:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals agent

eval-judge-calibration:
	$(DC) exec -e EVAL_GIT_SHA=$(EVAL_GIT_SHA) api python -m app.evals judge-calibration

eval-compare:
	$(DC) exec api python -m app.evals compare --a "$(A)" --b "$(B)"

# Phase 14 Production Readiness Targets
prod-check:
	$(DC) exec api python -m app.cli check-config

prod-test:
	powershell -ExecutionPolicy Bypass -File scripts/prod-test.ps1

backup-restore-test:
	powershell -ExecutionPolicy Bypass -File scripts/backup-restore-test.ps1

final-check:
	powershell -ExecutionPolicy Bypass -File scripts/final-check.ps1


