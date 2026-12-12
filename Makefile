.PHONY: setup test lint format

setup:  ## Install dependencies and switch on the git hooks
	uv sync
	uv run pre-commit install

test:  ## Run the tests
	uv run pytest

lint:  ## Check style, formatting and types (changes nothing)
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

format:  ## Fix style and formatting
	uv run ruff check --fix .
	uv run ruff format .
