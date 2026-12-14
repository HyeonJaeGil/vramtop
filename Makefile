.PHONY: lint test

lint:
	ruff check .
	ruff format --check .

test:
	python3 -m pytest -q
