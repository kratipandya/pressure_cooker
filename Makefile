.PHONY: setup start stop check migrate import test lint format

setup:  ## Install dependencies, switch on the git hooks, create config files
	uv sync
	npm --prefix frontend install
	uv run pre-commit install
	@test -f .env || cp .env.example .env
	@mkdir -p data/profile
	@test -f data/profile/profile.yaml || cp config/profile.example.yaml data/profile/profile.yaml
	@test -f data/profile/custom_foods.yaml || cp config/custom_foods.example.yaml data/profile/custom_foods.yaml

start:  ## Start Ollama, the API and the frontend
	@scripts/start.sh

stop:  ## Stop whatever `make start` started
	@scripts/stop.sh

check:  ## Check tools, models and data folders
	@scripts/check_env.sh

migrate:  ## Bring the database up to the latest version
	uv run alembic upgrade head

import: migrate  ## Load the Excel trackers into the database (safe to re-run)
	@uv run python -m pressure_cooker.ingestion.tracker_import

test:  ## Run the tests
	uv run pytest

lint:  ## Check style, formatting and types (changes nothing)
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck

format:  ## Fix Python style and formatting
	uv run ruff check --fix .
	uv run ruff format .
