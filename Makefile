STATE ?= 44
LAYERS ?= race_ethnicity jobs_by_sector household_income

.PHONY: fetch build test accept serve

fetch:
	uv run dotmap fetch --state $(STATE) $(LAYERS)

build:
	uv run dotmap build --state $(STATE) $(LAYERS)

test:
	uv run pytest -q

accept:
	uv run python scripts/acceptance.py

serve:
	uv run python scripts/serve.py
