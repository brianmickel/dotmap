# Dotmap cost model: storage, serving and build

**Status:** Draft · **Date:** 2026-11-28 · **Prices read:** 2026-11-28
**Supports:** [design](design.md) · **Measured inputs:** [Rhode Island prototype](spike-rhode-island.md)

## Bottom line

| Item | Estimate | Confidence |
|---|---|---|
| National race layer, 1990 to 2020, all zooms | 4 to 7 GB | Extrapolated from one state |
| Five layers (race, historic counties, income, jobs, group quarters) | 15 to 30 GB | Rough; only race was measured |
| Storage on R2 | $0.08 to $0.30 a month (first 10 GB free) | Documented price |
| Serving 100,000 sessions a month | about $10 to $15 a month | Documented prices, assumed usage |
| Serving 1,000,000 sessions a month | about $80 to $165 a month | Documented prices, assumed usage |
| The same 1,000,000 sessions on Mapbox map loads | about $3,050 a month | Documented price |
| National race build on one laptop | about 31 core-hours to place, 13 hours to tile | Extrapolated; tiling needs the parallel plan |

## Measured inputs

From the [prototype](spike-rhode-island.md), Rhode Island race layer, 2010 and 2020:

| Measure | Value |
|---|---|
| Dot-years (people summed over both years) | 2,149,946 |
| Distinct dots (with the year mask) | 1,327,878, or 61.8% of dot-years |
| Share of 2020 dots at a 2010 position | 74.9% |
| Bytes at zoom 14 | 6.67 MB, 5.0 bytes per distinct dot |
| Bytes at zooms 4 to 13 | 12.97 MB, with tiles near Tippecanoe's size cap |
| Placement time | 96 µs per dot-year, single-threaded Python with buildings |
| Tiling time | 84 µs per feature (111 s for 1.33 million) |

## Storage

Storage is dominated by the dot tiles; the viewer and manifests are negligible.

### Race layer, 1990 to 2020

Assumptions:

- US totals, as published by the Census Bureau: 248.7 million (1990), 281.4 million (2000), 308.7 million (2010) and 331.4 million (2020). That is 1,170 million dot-years.
- Each decade keeps 75% of the earlier decade's dots in place, as measured in Rhode Island, and adds the rest as new dots. Distinct dots are then:
  248.7 + (281.4 − 0.75 × 248.7) + (308.7 − 0.75 × 281.4) + (331.4 − 0.75 × 308.7) ≈ **541 million**.
  Rhode Island grew slowly, so the national churn may be higher; use 500 to 650 million.
- Zoom 14 holds every dot at 5.0 bytes each: **2.5 to 3.3 GB**.
- Zooms 4 to 13 are capped per tile. Scaling Rhode Island's 13 MB by population (×302) gives an upper bound of **3.9 GB**. Rhode Island is the second-densest state, so the real figure should be lower.

Total: about **4 to 7 GB**. Without the year mask, zoom 14 alone would be 1,170 million × 4.2 bytes ≈ 4.9 GB. With four periods the mask saves about 45% there; with two it saved 26%.

### Other layers

Rough, unmeasured:

- **Household income:** about 127 million households `[?]` over 16 ACS vintages. Overlapping five-year windows change slowly, so distinct dots are perhaps 2 to 3 times households: **3 to 6 GB**.
- **Jobs (LODES):** about 150 million jobs `[?]` over about 20 annual vintages: **3 to 6 GB**.
- **Historic counties and group quarters:** small, under 2 GB together. Counties are capped at a low maximum zoom; group quarters are about 8 million people `[?]`.

Five layers: **15 to 30 GB**.

### Storage price

[Cloudflare R2](https://developers.cloudflare.com/r2/pricing/) charges $0.015 per GB-month on Standard storage, with 10 GB-month free. That makes 15 to 30 GB cost **$0.08 to $0.30 a month**. Uploads are a handful of Class A operations ($4.50 per million), so they are negligible.

## Traffic costs

Serving cost depends on tile requests, not on bytes, because R2 has no egress fees.

### Price inputs

| Item | Price | Source |
|---|---|---|
| R2 egress | none | [R2 pricing](https://developers.cloudflare.com/r2/pricing/) |
| R2 reads (Class B) | $0.36 per million, 10 million free a month | [R2 pricing](https://developers.cloudflare.com/r2/pricing/) |
| Workers Paid | $5 a month including 10 million requests, then $0.30 per million | [Protomaps Cloudflare guide](https://docs.protomaps.com/deploy/cloudflare) |
| R2 reads through the Protomaps Worker | only on edge-cache misses | [Protomaps Cloudflare guide](https://docs.protomaps.com/deploy/cloudflare) |
| Basemap | free, no request limits | [OpenFreeMap](https://openfreemap.org/) |
| Mapbox GL JS, for comparison | 50,000 map loads free, then $5.00 to $2.50 per 1,000 by tier | [Mapbox pricing](https://www.mapbox.com/pricing) |

### Usage assumption

A session loads about **250 dot tiles**. At 1440 × 900 with 512-pixel tiles, a view needs about 12 tiles, and a few minutes of panning, zooming and playing adds about 20 views. This is unmeasured `[?]`; logging real sessions is the first thing to check after launch.

### Scenarios

R2 reads are shown at the worst case (every request misses the cache) and at a 90% cache hit rate.

| Sessions a month | Tile requests | Workers | R2 reads, worst | R2 reads, 90% hits | Total |
|---|---|---|---|---|---|
| 10,000 | 2.5 M | $5.00 | $0 (free tier) | $0 | **$5** |
| 100,000 | 25 M | $9.50 | $5.40 | $0 | **$9.50 to $15** |
| 1,000,000 | 250 M | $77.00 | $86.40 | $5.40 | **$82 to $163** |

The Mapbox comparison at 1,000,000 sessions counts map loads only:

- 50,000 are free;
- 50,000 at $5.00 per 1,000 cost $250;
- 100,000 at $4.00 per 1,000 cost $400;
- 800,000 at $3.00 per 1,000 cost $2,400.

That totals **$3,050 a month**. Mapbox says a map load "includes unlimited Vector Tiles API and Raster Tiles API requests". Hosting our own tilesets there may be billed separately, which was not checked `[?]`.

### Ways to cut traffic costs further

- **Longer cache lifetimes.** Tiles change only on rebuild, so `Cache-Control` can be a year if the file name carries a version. The Protomaps Worker defaults to one day.
- **Skip the Worker** and let the browser read PMTiles from a public R2 custom domain by range requests. This saves the Worker's request fee, but how well Cloudflare caches range requests there is untested `[?]`.

## Build time

The build has two slow steps, placement and tiling, and they scale differently.

### Placement

- National race layer: 1,170 million dot-years × 96 µs = **31 core-hours** in single-threaded Python.
- Placement is independent per area and runs one census tract per job, so 10 cores finish in about 3 hours.
- Without building masks it runs about 3.4 times faster (61 s against 207 s in Rhode Island), at a cost of 3.5 points of stability.

### Tile build

One Tippecanoe run over 541 million features at 84 µs each takes **about 13 hours**, and a run uses about one core. The pipeline splits it instead (`dotmap build --workers N`, [design](design.md#national-build)):

1. Thinning is decided before tiling, from all dots at once ([D9](decisions.md#d9-thin-dots-below-full-zoom-by-each-dots-own-random-value-one-fraction-per-zoom)), so every part thins identically.
2. Zooms 8 and up are tiled per zoom-8 tile, about 1,000 parts for the lower 48 states. Parts never share a tile.
3. Zooms 4 to 7 are tiled once from the few dots shown there.
4. `tile-join` (Tippecanoe 2.79) reads and writes PMTiles directly and merges the parts.

Both open questions from the first draft are settled: `tile-join` handles PMTiles, and no tile address is shared between parts. In Rhode Island the split build matches the single build tile for tile.

Measured in Rhode Island with 6 workers on an M4 Max: race placement took 63 s and tiling 27 s, against about 150 s and 62 s in one process. At that rate the national race layer's tiling takes roughly 13 hours divided by the cores used. This is an extrapolation from one small state `[?]`.

### Tile sizes after thinning

| Layer (Rhode Island) | Periods | Distinct dots | Tile file | Largest tile |
|---|---|---|---|---|
| Race and ethnicity | 3 | 1,492,867 | 15.0 MB | 244 KB |
| Household income | 4 | 565,683 | 10.4 MB | 247 KB |
| Jobs by sector | 23 | 1,384,449 | 17.4 MB | 385 KB |

Thinning cut the race layer from 21.8 MB to 15.0 MB, so the national storage estimates above are on the high side.

## Revisit

Recheck the prices on the pages linked above before any launch, and replace the usage assumption with logged sessions within a month of launch.
