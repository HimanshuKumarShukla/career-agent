.PHONY: install run test lint format eval migrate

install:
	python -m pip install -e ".[dev]"

run:
	uvicorn app.main:app --reload

test:
	pytest

lint:
	ruff check .
	ruff format --check .

format:
	ruff check --fix .
	ruff format .

eval:
	python -m evaluation.run

migrate:
	alembic upgrade head
