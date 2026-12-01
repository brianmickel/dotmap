# Dotmap

One dot per person, household or job, placed inside the smallest area the data allows, and animated across every year the data covers. A successor to the University of Virginia's 2010 Racial Dot Map, retired in 2022 ([why](docs/research/2026-11-28-racial-dot-map.md)).

Rhode Island is built end to end from public data:

| Layer | One dot per | Periods | Finest area | Source |
|---|---|---|---|---|
| Race and ethnicity | person | 2000, 2010, 2020 | block | PL 94-171 redistricting files, table P2 |
| Household income | household | 2017-2021 to 2020-2024 (four ACS 5-year releases) | block group | ACS table B19001 summary files |
| Jobs by sector | job | every year 2002 to 2024 | block | LEHD LODES 8 workplace files |

## What is different about it

- **Dots stay put across years.** Every dot is drawn from one fixed random field, so the same people in the same place land on the same spot in every census. 75% of Rhode Island's 2020 dots sit exactly where a 2010 dot of the same group sat. In blocks whose boundaries did not change, that is 99.9% of the most possible. See [stability](docs/design.md#stable-placement-with-a-shared-random-field).
- **Any source that counts things in areas fits.** Every adapter emits rows of *(area, period, category, count)*; placement, tiles and the viewer never change. The jobs and income layers each needed only an adapter and a registry file.
- **One static file per layer.** Each distinct dot is stored once with a bit for every period it exists in, and the browser fades dots in and out between periods. Serving needs object storage and nothing else ([cost model](docs/cost-model.md)).

## Build it

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), [Tippecanoe](https://github.com/felt/tippecanoe) (`brew install tippecanoe`), Node 24 for the site, and Google Chrome (installed normally; Playwright finds it) for the browser checks.

```bash
make fetch          # download census, LODES, ACS and building-footprint files into data/raw (about 500 MB; a build adds about 200 MB of cache)
make build          # place dots and build data/build/<state>/<layer>/{dots-<hash>.pmtiles,manifest.json}
make serve          # run the site locally (viewer and Worker) on the build, at http://127.0.0.1:8787/
make test           # unit tests
make accept         # the acceptance gate (Rhode Island): totals, stability, tile sizes, palette, browser render
```

`make build LAYERS=race_ethnicity` builds one layer, and `make build STATE=RI WORKERS=6` places and tiles in six processes; the dots and tiles are the same for any number of workers ([national build](docs/design.md#national-build)). `--state` takes a FIPS or postal code. Years a source does not publish for a state (LODES skips some) are left out of that state's layer.

### The whole country

Fetch every state (`dotmap fetch --state <fips> race_ethnicity` for the 50 states and DC: about 45 GB, mostly building footprints), then run `uv run python scripts/national.py race_ethnicity`. It places each state, largest first, with as many workers as fit a memory budget (`--memory-gb`, default 60), resumes where a stopped run left off, and tiles every state's dots together into `data/build/us/race_ethnicity/`. `uv run python scripts/acceptance.py --only national` checks the country's totals against the published populations. Publish with `make publish STATE=us`.

## View it

Open `http://127.0.0.1:8787/` after `make serve` (it needs Node 24 and runs the same Worker as dotmap.org); with no view in the address, the map fits the state. The address keeps the layer, the time position and the highlighted group, for example `?layer=jobs_by_sector&t=0.5&focus=health#13/41.82/-71.41`.

## Publish it

The site is a Cloudflare Worker on dotmap.org (`site/`): it serves the viewer and reads each state's build from a private R2 bucket at the same paths the local server uses.

- `make publish STATE=44` uploads a state's tiles, manifests and layer index (`STATE=us` for the country) through R2's S3 API with the AWS CLI. It needs an R2 API token (Object Read & Write on the dotmap-build bucket) and the account ID in git-ignored files: `data/r2-access-key-id`, `data/r2-secret-access-key` and `data/cloudflare-account-id`.
- Changes to `site/` deploy when they reach `main`, through the Deploy workflow; `make deploy` does the same by hand.

## Repository layout

| Path | Holds |
|---|---|
| `dotmap/` | the pipeline, in the order a build runs: `registry/` (layers), `adapters/` (one per source), `tiger` (census geometry), `counts`, `regions` (building footprints), `field` and `place` (the shared random field), `dots` (placing a layer, tract by tract), `tiles`, `stability`, `build`, `cli`; plus `data` (folders and downloads) and `mercator` |
| `dotmap/registry/` | one JSON file per layer: unit, periods, adapter, categories, colours, notes |
| `dotmap/contract/` | the build contract: one JSON Schema for every manifest and layer index; the pipeline validates against it and the site's types and checks are generated from it |
| `site/` | the site, in strict TypeScript: `viewer/` (MapLibre, Pico CSS, built by Vite) and `worker/` (the Cloudflare Worker that serves the viewer and each tile from the published build) |
| `scripts/` | the acceptance gate, the local server, publishing, the frame-rate and merge checks |
| `tests/` | unit tests; tests that need downloaded data skip without it |
| `docs/` | design, decisions, cost model, data sources, performance, research |

## Documents

Start with the [design](docs/design.md). The [decisions](docs/decisions.md) log says why each choice was made, and [data sources](docs/data-sources.md) lists every source checked.

## Licence

The code is MIT-licensed ([LICENSE](LICENSE)). The data it downloads keeps its own terms: Census Bureau files are public domain, and Microsoft's building footprints are under the Community Data License Agreement Permissive 2.0 ([data sources](docs/data-sources.md)).
