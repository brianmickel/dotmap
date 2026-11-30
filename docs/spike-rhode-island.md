# Rhode Island prototype: stable dots, 2010 to 2020

**Status:** Complete · **Date:** 2026-11-28 · **Code:** `spike/` at commit be1f087 (removed later; `git show be1f087:spike/dots.py`)
**Supports:** [design](design.md) · [cost model](cost-model.md)

> Superseded by the pipeline in `dotmap/`, which builds the same layer for 2000, 2010 and 2020 and adds two more layers. The prototype's code was removed from the working tree once the pipeline replaced it; it remains in git at commit be1f087, and this report stays as the record of the first measurements. Paths below are as they were in that commit.

## Results

The prototype places one dot per person for Rhode Island in 2010 and 2020, from public Census files, and shows them in a browser with a fade between the years.

- **Stable placement works.** 74.9% of 2020 dots sit exactly where a 2010 dot of the same group sat; reseeding each year keeps 1 dot in 1.1 million.
- **Counts are exact.** Every block's dots match its published total: 1,052,567 people in 2010 and 1,097,379 in 2020.
- **The year mask saves space.** At full zoom it is 26% smaller than one feature per year.
- **The full state's tiles are 19.6 MB.** That covers two years, zoom 4 to 14.
- **The viewer renders** about 255,000 dots over Providence at zoom 13 with no page errors in Chrome 158.
- **One design problem is visible**: the colours for "White" and "two or more races" are hard to tell apart.

## What was built

| Piece | File | Does |
|---|---|---|
| Dot generator | `spike/dots.py` | Reads PL 94-171 table P2 and TIGER blocks for both years, builds placement regions with building footprints, places dots from the shared random field, and writes the dots and the stability figures |
| Viewer | `spike/viewer/index.html` | MapLibre GL JS 6.20.0 and pmtiles 4.5.0, an OpenFreeMap basemap, a year slider with play, and fading by year mask |
| Tiles | `spike/data/tiles/union.pmtiles` | One feature per distinct dot, properties `c` (category) and `m` (year mask) |
| Comparison tiles | `spike/data/tiles/per-year.pmtiles` | One feature per dot per year, property `y` |

## Inputs

| Input | Source | Size |
|---|---|---|
| 2010 and 2020 PL 94-171 files, Rhode Island | www2.census.gov redistricting files | 2.3 MB and 4.1 MB zipped |
| 2010 and 2020 TIGER/Line blocks, Rhode Island | www2.census.gov TIGER2010 and TIGER2020 | 14 MB and 27 MB zipped |
| 2010-2020 block relationship file | www2.census.gov rel2020 | 0.4 MB, not yet used |
| Microsoft Global ML Building Footprints, six level-9 tiles | minedbuildings mirror, 2026-02-03 release | 170 MB gzipped; 603,665 buildings in the state |

The first footprint host (`usbuildingdataset.blob.core.windows.net`) did not resolve; the global release's mirror did.

## Run it

```bash
git worktree add ../dotmap-spike be1f087 && cd ../dotmap-spike/spike   # the prototype's commit
uv run python dots.py                   # stable placement; writes data/out/ and the stats
uv run python dots.py --naive           # reseed per year, for comparison
uv run python dots.py --no-buildings    # stable placement without building masks
tippecanoe -q -f -o data/tiles/union.pmtiles -l dots -Z4 -z14 -r1 \
  --drop-fraction-as-needed --extend-zooms-if-still-dropping -B 4 data/out/dots-union.geojsonseq
npx http-server viewer -p 8791 -a 127.0.0.1 -c-1 --cors   # needs range requests; python -m http.server lacks them
# open http://127.0.0.1:8791/?t=0#13/41.824/-71.413   (t=1 for 2020)
```

The raw files are in `spike/data/raw/`. The download commands are in this session's history; a download script is milestone 2 work.

## Stability results

"Same position" means the same coordinates, to about a centimetre, and the same category. The ceiling is computed per 0.005° grid square (about 550 m) and category as the smaller of the two years' counts. It overstates the true maximum, because it ignores moves between blocks within a square.

| Run | 2020 dots at a 2010 position | Share | Share of ceiling | Placement time (2010 + 2020) |
|---|---|---|---|---|
| Reseed per year | 1 | 0.0% | 0.0% | about 3.5 min |
| Shared field, no buildings | 783,429 | 71.4% | 85.2% | 28 s + 33 s |
| Shared field, buildings (chosen) | 822,068 | 74.9% | 87.8% | 130 s + 77 s |

The first reseed run reported 3.7%. That was an artifact: changing the seed made some candidate keys repeat in different cells, so matching on keys over-counted. All figures above match on position.

The building mask applied to 17,403 blocks in 2010 and 21,297 in 2020. Peak memory was 1.5 GB, and timings are single-threaded Python on an Apple-silicon laptop.

## Tile results

| Zoom | Union tiles | Union bytes | Union largest tile | Per-year bytes |
|---|---|---|---|---|
| 4 to 9 | 12 | 2.24 MB | 456 KB | 2.16 MB |
| 10 | 10 | 0.82 MB | 394 KB | 0.81 MB |
| 11 | 27 | 1.10 MB | 386 KB | 1.12 MB |
| 12 | 75 | 2.66 MB | 399 KB | 2.57 MB |
| 13 | 277 | 6.15 MB | 394 KB | 5.90 MB |
| 14 | 990 | 6.67 MB | 125 KB | 8.98 MB |
| **All** | **1,391** | **19.6 MB** | | **21.5 MB** |

- At zoom 14 no tile reaches the cap, so every dot is present: 5.0 bytes per distinct dot, gzipped.
- Zooms 13 and below sit near the cap, so Tippecanoe drops a uniform fraction of dots there.
- Tiling took 1 min 51 s for the union file (1.33 million features) and 2 min 42 s for the per-year file (2.15 million features).

## Screenshots

Captured in Chrome 158 (new headless) through the page-peek probe at zoom 13 over Providence, 1440 × 900. Both runs report `ok`, with 255,019 rendered features and no page errors; the only HTTP error was a missing favicon.

- 2010: `spike/screens/127.0.0.1-8791-t-0__body-data-idle-5fb83d.png`
- 2020: `spike/screens/127.0.0.1-8791-t-1__body-data-idle-a8fa9e.png`

What they show:

- Dots fall on buildings, not in streets or the harbour.
- Hispanic growth is visible across South Providence, Olneyville and the West End between the two frames.
- The East Side stays mostly White.
- "Two or more races" (light blue) is hard to tell from "White" (blue) at this zoom.

The default headless shell has no WebGL2, which MapLibre 6 requires; the first probe failed with `GPUInitializationError`. Full Chrome is needed for any automated check of the viewer.

## Limits of the prototype

- Two periods only; 1990 and 2000 need NHGIS extracts (an account).
- Only the race layer; the count-table schema is implied by the code, not written as Parquet.
- Animation is tested by setting the year (`?t=0`, `?t=1`), not by measuring frame rate while playing.
- One small, dense state; national figures in the [cost model](cost-model.md) are extrapolations.
- Building footprints are from 2026 for both years.
