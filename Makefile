STATE ?= 44
WORKERS ?= 1
# Every layer in the registry, unless LAYERS names some.
LAYERS ?= $(basename $(notdir $(wildcard dotmap/registry/*.json)))

.PHONY: fetch build test accept serve publish deploy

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

# Upload a state's build to the site's bucket (needs `npx wrangler login` in site/).
publish:
	cd site && npm ci --ignore-scripts --no-audit --no-fund --silent
	uv run python scripts/publish.py --state $(STATE)

# Deploy the viewer and the Worker to dotmap.org by hand; pushes to main deploy through GitHub Actions.
deploy:
	cd site && npm ci --ignore-scripts --no-audit --no-fund --silent && npx wrangler deploy
