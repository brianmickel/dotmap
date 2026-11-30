STATE ?= 44
WORKERS ?= 1
# Every layer in the registry, unless LAYERS names some.
LAYERS ?= $(basename $(notdir $(wildcard dotmap/registry/*.json)))

.PHONY: fetch build test accept serve

fetch:
	uv run dotmap fetch --state $(STATE) $(LAYERS)

build:
	uv run dotmap build --state $(STATE) $(LAYERS) --workers $(WORKERS)

test:
	uv run pytest -q

# The acceptance gate checks Rhode Island against published totals; other states have no reference figures yet.
accept:
	@test "$(STATE)" = 44 || { echo "make accept checks Rhode Island (STATE=44) only"; exit 1; }
	uv run python scripts/acceptance.py

serve:
	uv run python scripts/serve.py
