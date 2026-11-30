# Dotmap: an animated, multi-variable census dot map

**Status:** Draft; built for Rhode Island (three layers) · **Date:** 2026-11-29 · **Owner:** the user · **Approvers:** none named yet
**Built on:** [precedent: the original map](research/2026-11-28-racial-dot-map.md) · [precedent: the bigger build](research/2026-11-28-animated-multi-variable-dot-map.md) · [Rhode Island prototype](spike-rhode-island.md)
**Supporting docs:** [data sources](data-sources.md) · [decisions](decisions.md) · [cost model](cost-model.md) · [performance](perf.md)

## Summary

Dotmap draws one dot per person, household or job, places each dot inside the smallest area the data allows, and animates the map across every year the data covers. It is a successor to UVA's 2010 Racial Dot Map, which was retired in 2022. Race is one layer among many, not the whole map.

Three parts are new; the rest is assembled from existing tools.

- **Stable placement.** Every possible dot location comes from one fixed random field shared by all years, so a dot that exists in two years sits in the same place in both. In Rhode Island, 75% of 2020 dots sit exactly where a 2010 dot of the same group sat, and 79% of 2010 dots where a 2000 dot sat. In blocks whose boundaries did not change, placement reaches 99.9% of the most that could stay, so the remaining loss is real change in the counts. Reseeding each year, the usual approach, keeps 1 dot in 1.1 million.
- **One count table for every source.** Every dataset is reduced to rows of *(place, period, variable, category, count)*. Dots, tiles and the legend are all derived from it.
- **One tile file per layer, with a year mask on each dot.** Each distinct dot is stored once with a bit for each year it appears in. The browser fades dots in and out as the year changes, from a single static file.

Serving is static files on object storage. At the prototype's measured density, the race layer for four census years should fit in roughly 5 to 10 GB nationally; storage costs under $1 a month, and serving costs single-digit dollars a month at modest traffic ([cost model](cost-model.md)).

## Open issues

1. **Fade is not checked by the gate.** The acceptance gate's browser check counts dots that have faded to zero opacity as rendered, so it proves each layer loads and draws, not that the fade is right. The fade has been checked by eye on screenshots. A pixel comparison between two periods would close this.
2. **Building masks for dense workplaces.** Jobs use the same rule as people (5 m² of building per unit), so a hospital with 10,000 jobs fails it and fills its whole block. The threshold should be a per-layer setting in the registry.
3. **Future Census data.** Commerce order DAO 216-26 (June 2026) bans noise infusion, and the Bureau will rely on coarsening and suppression. 2030 block data may be coarser or partly withheld. The count table already holds suppressed cells as null; the viewer does not yet draw them as unknown.
4. **ACS estimates as dots.** ACS block-group figures are estimates; the manifest records each band's median coefficient of variation, but the viewer does not yet use it (for example, to require a minimum zoom for high-error bands).
5. **1990 and the historic county layer.** Both need NHGIS extracts, which need the owner's free NHGIS account.
6. **The licence for a renderer upgrade.** MapLibre holds 60 frames per second during playback ([performance](perf.md)), so no upgrade is needed yet. If one is, deepscatter is licensed for non-commercial use only.

Resolved since the first draft:
- **The multiracial palette:** a validated palette and a highlight mode ([D10](decisions.md#d10-a-validated-eight-colour-palette-plus-a-highlight-mode-for-the-race-layer)).
- **Where the stability gap goes:** it is real change, not placement (see below).
- **Seams in a split national build:** thinning by each dot's own value ([D9](decisions.md#d9-thin-dots-below-full-zoom-by-each-dots-own-random-value-one-fraction-per-zoom)).

## Context and problem

The 2013 Racial Dot Map showed every person in the 2010 Census as a dot coloured by race, placed at random in their census block. The Cooper Center retired it in January 2022 for three reasons: 2020 data had replaced 2010, colour-coded dots could not show the growth of multiracial (2.9% to 10.2%) and "some other race" groups, and an update was beyond its resources ([precedent](research/2026-11-28-racial-dot-map.md)).

Others have rebuilt the 2020 race map (Census Dots, CNN, All of US). None of them:

- shows many variables;
- animates across many census years;
- or keeps dots stable between years, so change reads as people moving, not as noise.

## Goals and non-goals

Goals:

- One dot per unit (person, household, worker or job) for every mutually exclusive set of categories the sources publish.
- Animation across every period a layer covers. Decennial blocks run 1990 to 2020, ACS block groups run 2009 to 2024, and counties go back to 1790.
- Dots that persist across years stay in place, and transitions fade rather than jump.
- New sources added by writing one adapter to the count table, with no change to placement, tiling or viewer.
- Static hosting with no per-view vendor billing, rebuildable from public data by a script.

Non-goals:

- **Real locations of people.** Dots are randomly placed within an area, and the map says so.
- **Joint distributions the data does not publish.** A dot carries one variable family. No dot is "Black and high income", because block data do not cross-tabulate race and income.
- **Live or sub-annual data.** Periods are census and survey years.
- **Analysis tools.** No regression, no download builder; NHGIS already does that.
- **A world map in the first release.** Gridded global sources (WorldPop, GHS-POP) are a future direction.

## Proposed design

The system is a batch pipeline that writes static files, plus a static viewer. Each stage reads the previous stage's files, so any stage can be rerun alone.

### Pipeline overview

```
 sources ──adapters──▶ count table ──▶ placement ──▶ dot table ──▶ tiler ──▶ layer.pmtiles ──▶ R2 + Worker ──▶ viewer
 (NHGIS, PL 94-171,    (Parquet,        (stable       (Parquet:     (tippecanoe)  (one per layer,
  ACS, LODES, TIGER,    one schema)      field +       x, y, cat,                   year mask per dot)
  footprints)                            buildings)    year mask)
```

| Stage | Input | Output | Rerun when |
|---|---|---|---|
| Adapters | Raw source files in `data/raw/` | `data/build/<fips>/<layer>/counts/<period>.parquet` | A source releases new data |
| Geometry | TIGER/Line boundaries and building footprints | Placement regions, made per area during placement (footprints cached in `data/cache/buildings/`) | New boundaries or new footprints |
| Placement | Counts and geometry | `data/build/<fips>/<layer>/dots.parquet` | Counts or geometry change |
| Tiling | Dots | `data/build/<fips>/<layer>/dots.pmtiles`, then `manifest.json` | Dots change |
| Publish | Tiles and manifests | R2 objects (not built yet) | Tiles change |

### Count table: the ingest contract

Every adapter writes rows in one schema. Nothing downstream reads a source format.

| Column | Type | Meaning |
|---|---|---|
| `layer` | string | Variable family, such as `race_ethnicity`, `household_income` or `jobs_by_sector` |
| `unit` | enum | What one dot is: `person`, `household`, `worker` or `job` |
| `period` | string | `2020`, or `2019-2023` for ACS 5-year |
| `geo_vintage` | string | Boundary set, such as `tiger2020-block` or `nhgis1850-county` |
| `geo_id` | string | Area identifier within that vintage |
| `category` | string | One category of the layer, such as `hispanic` |
| `count` | int or null | Units in that category; null when the source suppressed it |
| `moe` | int or null | Margin of error at 90%, for estimates |
| `source` | string | Dataset and table, such as `PL94-171:P2` |

Rules:

- The categories of one layer, period and area must be **mutually exclusive and exhaustive**, so each unit is exactly one dot. Race uses table P2 (Hispanic, then non-Hispanic by single race, then two or more races). It never uses "alone or in combination", which counts multiracial people more than once.
- The adapter checks that categories sum to the source's total. The prototype asserts this for every block: 25,181 in 2010 and 25,649 in 2020.
- A suppressed count is `null`, never 0. Placement skips it, and the viewer shades the area as unknown.

### Placement regions and building masks

A placement region is the area a unit's dots may fall in. It is the census area, cut down to the part inside buildings when the buildings have room for the people:

- region = block ∩ union(buildings), if that area ≥ 5 m² × population;
- otherwise region = the whole block.

The prototype used Microsoft's building footprints (603,665 in Rhode Island, CDLA Permissive 2.0). The mask applied to 17,403 of 25,181 blocks in 2010 and 21,297 of 25,649 in 2020. Water needs no extra step at block level, since TIGER water blocks have no population. The mask also helps stability: buildings are the same in every year, so dots stay on the same roofs even when block lines move (74.9% stable with the mask, 71.4% without). One footprint vintage is used for every year, so 1990 dots can sit in buildings built later; this is accepted and stated in the legend.

### Stable placement with a shared random field

Placement must answer one question: given *N* people of category *c* in region *R* in year *y*, where do the dots go, such that the same people in another year land in the same places?

The answer is bottom-*k* sampling over a fixed random field, the same idea as permanent random numbers in coordinated survey sampling:

1. Cut the plane into fixed cells. The prototype used 0.001°, about 110 × 83 m in Rhode Island.
2. For each (cell, category), define an endless stream of candidate points in increasing rank. Chunk *k* of the stream holds 32 points, each with a uniformly random position in the cell and a rank in [*k*, *k*+1). Positions and ranks come from a counter-based hash of (seed, cell, category, chunk, index), so any chunk can be regenerated anywhere with no stored state.
3. For region *R* needing *N* dots of category *c*, read chunks 0, 1, 2, … from every cell overlapping *R*, keep candidates inside *R*, and stop once at least *N* are kept. Take the *N* lowest ranks.
4. Each dot's identity is its candidate key, a 64-bit hash. The same key in two years means the same place.

Why this is stable:

- The field does not depend on year or boundaries. If a block keeps its population, it gets exactly the same dots.
- If it grows, the old dots stay and new ones are added; if it shrinks, the highest-ranked dots leave.
- If a block splits, each half takes the lowest ranks within itself. These largely coincide with the dots the whole block had.

Because stability comes from the field, **counts do not need harmonising to place dots**. Each year is placed in its own native boundaries. Crosswalks (NHGIS) are needed only for change statistics, not for the map.

Measured in Rhode Island (`data/build/44/race_ethnicity/manifest.json`, and the [prototype](spike-rhode-island.md#stability-results) for the reseeding baseline):

| Method and periods | Later-period dots at an earlier position | Share of the grid ceiling |
|---|---|---|
| Reseed each year (usual), 2010 to 2020 | 1 of 1,097,379 | 0.0% |
| Shared random field, 2000 to 2010 | 829,918 of 1,052,567 (78.9%) | 90.4% |
| Shared random field, 2010 to 2020 | 822,155 of 1,097,379 (74.9%) | 87.9% |

The grid ceiling is the sum, over 0.005° squares and groups, of the smaller of the two periods' counts; it overstates the true maximum.

**The exact test.** The Census Bureau's relationship file identifies the 12,921 blocks that are the same land in 2010 and 2020. 10,729 of them were renumbered, so they must be joined by the file's pairs, not by GEOID. For those blocks, at most the smaller of the two years' counts per group can stay put: 77.24% of their 2020 residents. Placement keeps 77.18%, which is 99.93% of that ceiling. Where boundaries hold, the method loses nothing; the rest of the gap is real population change and 2020's privacy noise. Blocks whose boundaries changed keep 72.5%.

### Layers, categories and units

A layer is one variable family with one unit. Built and planned:

| Layer | Status | Unit | Categories | Source and table | Periods | Finest area |
|---|---|---|---|---|---|---|
| `race_ethnicity` | Built | person | Hispanic; non-Hispanic White, Black, AIAN, Asian, NHPI, other, two or more | PL 94-171 P2 | 2000, 2010, 2020 (1990 needs NHGIS) | block |
| `household_income` | Built | household | Five bands from under $25,000 to $200,000 or more | ACS 5-year B19001, table-based summary files | 2017-2021 to 2020-2024 | block group |
| `jobs_by_sector` | Built | job | Eight sector groups of the 20 NAICS sectors | LODES 8 WAC | every year 2002 to 2024 | block |
| `race_ethnicity_historic` | Planned | person | As far as each census allows | NHGIS county tables | 1790 to 1980 | county |
| `group_quarters` | Planned | person | Institutional, non-institutional | PL 94-171 P5 | 2000, 2010, 2020 | block |

Notes:

- `group_quarters` lets the map explain prisons and dormitories (the original map's "little green boxes") instead of leaving readers to guess.
- The two race layers meet at 1990. The viewer switches between them with a visible change of regime, because county dots cannot be compared with block dots.
- Category lists come from a registry file per layer: id, label, colour and notes. Which source columns sum into each category is the adapter's job, because it depends on the source's file layout; each adapter builds its columns in the registry's category order, so the two cannot disagree. Census race categories changed over the decades; a per-category period range in the registry is planned for the 1990 layer.

### Tiles and time encoding

Each layer becomes one PMTiles file with one vector layer named `dots`. Each feature is a distinct dot with two properties:

- `c`: category index into the layer registry;
- `m`: a 32-bit mask, where bit *i* means the dot exists in the *i*-th period listed in the layer's `manifest.json` ([D3](decisions.md#d3-store-each-distinct-dot-once-with-a-year-mask)).

32 bits cover 4 decennial periods, 16 ACS vintages, or the 23 LODES years.

Measured in the prototype, on the Rhode Island race layer with two periods:

| Encoding | Features | z14 bytes | Total bytes |
|---|---|---|---|
| One feature per dot, with a year mask (chosen) | 1,327,878 | 6.67 MB | 19.6 MB |
| One feature per dot per year | 2,149,946 | 8.98 MB | 21.5 MB |

At zoom 14 the mask saves 26%. Below zoom 14, both encodings hit Tippecanoe's tile-size cap and are thinned to about the same size, so the overall saving is 9%. The gain grows with the number of periods, because a dot present in four years is stored once instead of four times.

The jobs layer shows how far this goes: 23 years and 10.6 million job-years become 1.38 million distinct dots.

**Thinning below full zoom** is decided by the pipeline, not Tippecanoe ([D9](decisions.md#d9-thin-dots-below-full-zoom-by-each-dots-own-random-value-one-fraction-per-zoom)):
- every dot gets a uniform value hashed from its key;
- zoom *z* keeps the dots whose value is below a fraction chosen so the densest tile holds at most 50,000 dots;
- each dot's lowest zoom is passed to Tippecanoe as `minzoom`, with `-r1 --no-feature-limit` and no dropping of its own.
- full detail starts at zoom 14, or higher where a zoom-14 tile would hold more than 70,000 dots (about 500 KB at the measured 5 to 7 bytes a dot), up to zoom 17. Tippecanoe's own tile-size limit is off, because it meets an oversize tile by quietly coarsening its coordinates; the acceptance gate checks every tile's size instead.

Colour proportions hold at every zoom, the same dots show at a zoom in every period, and a split build gives identical tiles. On the race layer this cut the largest tile from 480 KB to 244 KB and the file from 21.8 MB to 15.0 MB. The viewer notes that low zooms show a sample.

### Viewer

The viewer (`site/viewer/`) is MapLibre GL JS 6 in strict TypeScript, styled with Pico CSS and built by Vite. It reads everything from the build's `index.json` and each layer's manifest, so it holds nothing layer-specific.

- **Contract.** Manifests and indexes follow one JSON Schema (`dotmap/contract/build.schema.json`). The pipeline validates every file against it before writing; the viewer's types and its runtime checks are generated from it, so a file that reaches the viewer's code has the shape its types claim.
- **Tiles.** The Worker serves each tile at `/tiles/<area>/<layer>/<archive>/<z>/<x>/<y>.mvt`, read from the PMTiles archive in R2 and cached at Cloudflare's edge. Archives are named by their content (`dots-<sha12>.pmtiles`), so a cached tile can never be stale and a republish cannot mix old and new tiles.

- **Fading.** Style expressions have no bitwise operators, so bit *i* of the mask is read as `floor(m / 2^i) % 2`. Between periods *i* and *i+1*, a dot's opacity is `bit_i × (1 − f) + bit_{i+1} × f`. Dots present in both stay opaque, and the rest fade in or out. One expression changes per frame and tiles never reload. This follows the change-blindness finding that in-between frames help readers notice change.
- **Controls.** A layer menu and legend (top left), and a separate timeline with play and pause (bottom centre), with period labels (ACS releases show as five-year spans). The legend shows each group's count in the period on screen; selecting a group highlights it and greys the rest.
- **Address.** The address keeps the layer, time and highlighted group, so a view can be shared.
- **Notes.** Notes from the manifest are shown, including that dots are placed at random within an area and that low zooms show a sample.
- **Errors.** A requested layer missing from the build is reported, not silently replaced.
- **Performance.** Playback holds 60 frames per second with up to 207,000 dots in view on an Apple M4 Max ([performance](perf.md)). Slower GPUs are untested.

### Hosting

- One PMTiles file per layer in a private Cloudflare R2 bucket. A Worker on dotmap.org (`site/`) serves the viewer as static assets and passes the viewer's byte-range reads to R2 at the same paths as the local build, so the viewer needs no configuration.
- R2 has no egress fees. Static assets are free; each tile is one Worker request, and an R2 read only on an edge-cache miss. The site runs on the Workers Paid plan (chosen 2026-11-30): $5 a month for 10 million requests, then $0.30 a million, because the free plan's 100,000 requests a day is roughly 1,000 to 2,000 map visits. A public bucket on a tiles subdomain would cost nothing but expose every file in it, and was turned down.
- The viewer is a static page.
- No Mapbox: it bills per map load.

Costs are in the [cost model](cost-model.md).

### National build

The build splits its work two ways, always; `dotmap build --workers N` sets how many processes run the parts, and one worker runs them in turn. `scripts/merge_check.py` checks that several workers give the same dots as one, and that the split tiles match one Tippecanoe run over all dots:

- **Placement by tract.** Each area's dots depend only on that area and the shared field, so each census tract is one job, and the jobs' dots are concatenated. Tracts, not counties, because one county holds 60% of Rhode Island's dots and would leave the other workers idle. Before the split, a whole-state build was checked against it: same keys, positions, groups and period masks.
- **Tiling by zoom-8 tile.** Every tile from zoom 8 to full zoom (14, or up to 17 in dense areas) lies inside one zoom-8 tile, so the parts never share a tile. Zooms 4 to 7 are tiled once from the few dots shown there. That run also goes to full zoom and keeps only zooms 4 to 7, because Tippecanoe rounds coordinates to the run's maximum zoom. Thinning fractions are computed once from all dots, so every part thins identically. `tile-join` merges the parts.

Nationally, the race layer for four periods would have about 540 million distinct dots, spread over roughly 1,000 zoom-8 tiles for the lower 48 states. The single-process tiling rate measured in Rhode Island (about 84 µs per dot) puts one process at about 13 hours; the parts are independent, so time falls with the number of cores. These are estimates from one state; see the [cost model](cost-model.md#build-time).

### Accuracy and honesty on the map

- **Random placement.** The legend states that dots are randomly placed within an area, and never shows a single dot's coordinates.
- **2020 privacy noise.** An independent evaluation measured a mean absolute error of 4.9 people per block in published 2020 counts, worst for Hispanic and multiracial groups. Block-level differences between 2010 and 2020 are therefore partly noise. Option: at the top zooms, label the difference as uncertain where the change is within the noise.
- **Comparing race over time.** The Census Bureau advises caution comparing 2010 and 2020 race data because the question and its coding changed. The animation shows that note when crossing 2010 to 2020.
- **Suppressed data.** Shown as unknown (hatched), never as empty.
- **Group quarters.** Distinguished by its own layer.

## Alternatives considered

- **Harmonise counts to one geography, then place once per year.** Rejected for placement: the shared random field gives stability without it and keeps each year's native accuracy. Crosswalks stay for change statistics.
- **Reseed each year, the usual approach.** Rejected: measured stability is zero, so every frame reshuffles.
- **Match dots between years after independent placement**, for example by optimal transport. Rejected: costlier, and it invents movement paths with no basis in the data.
- **Raster tiles, as in 2013.** Rejected: re-colouring or animating needs a new raster set per state of the map, while vector tiles restyle in the browser.
- **One tileset per period.** Rejected: duplicates persisting dots and needs two sources live during a transition.
- **Mapbox GL JS and hosted tiles.** Rejected: proprietary licence since v2, and billing per map load.
- **A single dot carrying several variables.** Rejected: invents joint distributions the data does not publish.

## Risks

| Risk | Likelihood | Effect | Mitigation |
|---|---|---|---|
| Palette cannot separate 8+ categories | High (seen in the prototype) | The original map's failure repeats | A highlight-one-group mode; fewer categories at once; a palette tested for colour-vision deficiency |
| 2030 data coarsened or suppressed | Medium | Block layer stops at 2020, or has gaps | Null counts in the schema; fall back to block groups |
| National build too slow on one machine | Medium | Slow iteration | Per-state placement in parallel; tiling plan in the cost model |
| deepscatter licence blocks commercial use | Low (only if that path is chosen) | Rework | Stay on MapLibre and deck.gl unless non-commercial is certain |
| Maintainer leaves | Medium (it ended the original map) | Map goes dark | Static files, public data, a single rebuild script, documented here |

## Milestones

1. **Rhode Island prototype, race, 2010 and 2020.** Done: the [prototype](spike-rhode-island.md).
2. **The pipeline for Rhode Island, three layers.** Done:
   - race 2000 to 2020, income for four ACS releases, jobs for 2002 to 2024;
   - the validated palette and highlight mode, the layer-driven viewer, and the parallel build;
   - all checked by `scripts/acceptance.py`.
3. **1990 and the historic county layer.** Needs the owner's NHGIS account.
4. **A second state, then the national race layer** on the parallel build, published on R2. Needs the owner's Cloudflare account to publish.
5. **Viewer for released data:** suppressed cells shown as unknown, ACS error-aware zoom limits, and a per-layer building threshold.
6. **Public release.**

## Future directions

- A world layer from WorldPop (100 m grids, 2015 to 2030) or GHS-POP (1975 to 2030), with gridded cells as the placement regions.
- Address points (Overture, from the US National Address Database) instead of footprints for finer placement.
- Small-multiple snapshots beside the animation, for readers who need side-by-side comparison.

## Glossary

- **Block, block group, tract:** nested Census areas, from smallest to largest; a block is often a city block.
- **Bottom-*k* sampling:** taking the *k* lowest-ranked items from a ranked random field; consistent across overlapping areas.
- **Count table:** the single schema every source is converted to (see above).
- **Crosswalk:** a table that maps one year's areas onto another's, with weights.
- **Layer:** one variable family with one unit, served as one PMTiles file.
- **PMTiles:** a single-file archive of map tiles, read by HTTP range requests.
- **Year mask (`m`):** the bit field recording which periods a dot exists in.
