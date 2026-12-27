.DEFAULT_GOAL := help
.PHONY: help up down logs demo-reset install services migrate seed api worker web docs format lint types test test-backend test-frontend e2e build check

BACKEND := cd backend &&
FRONTEND := cd frontend &&

help: ## Show this list
	@grep -hE '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-15s %s\n", $$1, $$2}'

up: ## Build and start everything in Docker
	docker compose up --build --detach --wait

down: ## Stop everything and keep the data
	docker compose down

logs: ## Follow the logs
	docker compose logs --follow api worker frontend

demo-reset: ## Restore the demo workspace in Docker
	docker compose run --rm migrate python -m scripts.seed_demo

install: ## Install dependencies for local development
	$(BACKEND) uv sync --all-extras
	$(FRONTEND) npm ci

services: ## Start only PostgreSQL and Redis
	docker compose up --detach --wait postgres redis

migrate: ## Apply migrations to the local database
	$(BACKEND) uv run alembic upgrade head

seed: ## Create or restore the demo workspace locally
	$(BACKEND) uv run python -m scripts.seed_demo

api: ## Run the API with reload
	$(BACKEND) AGENTEVAL_DEMO_MODE=true uv run uvicorn app.main:app --reload --port 8000 --no-access-log

worker: ## Run the worker
	$(BACKEND) AGENTEVAL_DEMO_MODE=true uv run arq app.workers.main.WorkerSettings

web: ## Run the frontend with reload
	$(FRONTEND) npm run dev

docs: ## Regenerate the API schema, its frontend types and the metric reference
	$(BACKEND) uv run python -m scripts.export_docs
	$(FRONTEND) npm run api:types

format: ## Format the code
	$(BACKEND) uv run ruff format . && uv run ruff check --fix .
	$(FRONTEND) npm run format

lint: ## Lint
	$(BACKEND) uv run ruff format --check . && uv run ruff check .
	$(FRONTEND) npm run lint

types: ## Check types
	$(BACKEND) uv run mypy app scripts
	$(FRONTEND) npm run typecheck

test-backend: ## Backend tests. Needs `make services`
	$(BACKEND) uv run pytest -n 4

test-frontend: ## Frontend tests
	$(FRONTEND) npm test

test: test-backend test-frontend ## All tests except end-to-end

e2e: ## End-to-end test against the running app
	$(FRONTEND) npm run e2e

build: ## Build the Docker images
	docker compose build

check: lint types test ## Everything CI checks, except images and end-to-end
