.DEFAULT_GOAL := help
TOOLS = docker compose --profile tools run --rm -T tools

help: ## List the commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | expand -t 18

up: ## Build and start everything
	docker compose up --build -d --wait

down: ## Stop everything and keep the data
	docker compose down

logs: ## Follow the logs
	docker compose logs -f backend worker beat

migrate: ## Apply database migrations
	docker compose run --rm setup python -m app.cli migrate

seed: ## Create the demo workspace if it is missing
	docker compose run --rm setup python -m app.cli seed

reset-demo: ## Recreate only the demo workspace
	docker compose run --rm setup python -m app.cli reset-demo

test: test-backend test-frontend ## Run all checks except end-to-end tests

test-backend: ## Backend lint, types and tests with coverage
	docker compose --profile tools build tools
	$(TOOLS) sh -c "ruff check app tests && mypy app && pytest -n 4 --cov=app"

test-frontend: ## Frontend types, lint and build
	cd frontend && npm ci && npm run typecheck && npm run lint && npm run build

e2e: ## End-to-end tests against the running stack
	cd frontend && npx playwright install chromium && E2E_URL=http://localhost:3080 npx playwright test

benchmark: ## Measure this machine and rewrite docs/benchmarks.md
	docker compose --profile tools build tools
	$(TOOLS) python /scripts/benchmark.py --markdown > docs/benchmarks.md

.PHONY: help up down logs migrate seed reset-demo test test-backend test-frontend e2e benchmark
