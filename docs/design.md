# Dotmap: an animated, multi-variable census dot map

**Status:** Draft · **Date:** 2026-11-28 · **Owner:** the user · **Approvers:** none named yet
**Built on:** [precedent: the original map](research/2026-11-28-racial-dot-map.md) · [precedent: the bigger build](research/2026-11-28-animated-multi-variable-dot-map.md) · [Rhode Island prototype](spike-rhode-island.md)
**Supporting docs:** [data sources](data-sources.md) · [decisions](decisions.md) · [cost model](cost-model.md)

## Summary

Dotmap draws one dot per person, household or job, places each dot inside the smallest area the data allows, and animates the map across every year the data covers. It is a successor to UVA's 2010 Racial Dot Map, which was retired in 2022. Race is one layer among many, not the whole map.

Three parts are new; the rest is assembled from existing tools.

- **Stable placement.** Every possible dot location comes from one fixed random field shared by all years, so a dot that exists in two years sits in the same place in both. In the Rhode Island prototype, 75% of 2020 dots sit exactly where a 2010 dot of the same group sat. That is 88% of the most that could, given how the counts changed. Reseeding each year, the usual approach, keeps 1 dot in 1.1 million.
- **One count table for every source.** Every dataset is reduced to rows of *(place, period, variable, category, count)*. Dots, tiles and the legend are all derived from it.
- **One tile file per layer, with a year mask on each dot.** Each distinct dot is stored once with a bit for each year it appears in. The browser fades dots in and out as the year changes, from a single static file.

Serving is static files on object storage. At the prototype's measured density, the race layer for four census years should fit in roughly 5 to 10 GB nationally; storage costs under $1 a month, and serving costs single-digit dollars a month at modest traffic ([cost model](cost-model.md)).

## Open issues

1. **Multiracial and "some other race" colours.** The prototype's light blue for "two or more races" is hard to tell from the blue for "White" ([prototype screenshots](spike-rhode-island.md#screenshots)). This is the failure that retired the original map. Needs a palette, and probably a "highlight one group" mode, before any public release.
2. **Where the last 12% of stability goes.** 74.9% of 2020 dots keep a 2010 position, against a ceiling of 85% to 88% by our yardstick. The building mask is not the cause: without it, stability falls to 71.4% ([prototype](spike-rhode-island.md#stability-results)), because buildings stay put when block lines move. The likely causes are changed block boundaries and a yardstick that overstates the ceiling. Untested `[?]`: measure stability separately for blocks the 2010-2020 relationship file marks as unchanged.
3. **National tile build time.** Tippecanoe took 111 s for 1.33 million dots on one core. Scaled up, a single national build of the race layer takes 12 to 15 hours. A per-state build merged with `tile-join` needs its low zooms rebuilt from a national sample ([cost model](cost-model.md#build-time)).
4. **Future Census data.** Commerce order DAO 216-26 (June 2026) bans noise infusion, and the Bureau will rely on coarsening and suppression. 2030 block data may be coarser or partly withheld. The count table must accept suppressed cells, and the map must show them as unknown, not as zero.
5. **ACS estimates as dots.** ACS block-group figures are estimates with margins of error. Open: show them only from a minimum zoom, merge high-error categories, or both.
6. **The licence for the renderer upgrade.** deepscatter, the best fit for GPU transitions, is licensed for non-commercial use only. Decide whether the project will ever be commercial before adopting it.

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
| Adapters | Raw source files | `counts/<layer>/<period>.parquet` | A source releases new data |
| Geometry | TIGER/Line, NHGIS boundaries, building footprints | `geo/<vintage>.parquet` with one placement region per unit | New boundaries or new footprints |
| Placement | Counts and geometry | `dots/<layer>.parquet` | Counts or geometry change |
| Tiling | Dots | `tiles/<layer>.pmtiles` | Dots change |
| Publish | Tiles and a manifest | R2 objects | Tiles change |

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

Measured in Rhode Island, 2010 to 2020 ([prototype](spike-rhode-island.md#stability-results)):

| Method | 2020 dots at a 2010 position | Share of the possible maximum |
|---|---|---|
| Reseed each year (usual) | 1 of 1,097,379 | 0.0% |
| Shared random field (this design) | 822,068 of 1,097,379 (74.9%) | 87.8% |

The "possible maximum" is the sum, over 0.005° grid squares and groups, of the smaller of the two years' counts.

### Layers, categories and units

A layer is one variable family with one unit. The first layers:

| Layer | Unit | Categories | Source and table | Periods | Finest area |
|---|---|---|---|---|---|
| `race_ethnicity` | person | Hispanic; non-Hispanic White, Black, AIAN, Asian, NHPI, other, two or more | PL 94-171 P2, NHGIS for 1990 and 2000 | 1990, 2000, 2010, 2020 | block |
| `race_ethnicity_historic` | person | As far as each census allows | NHGIS county tables | 1790 to 1980 | county |
| `group_quarters` | person | Institutional, non-institutional | PL 94-171 P5 | 2010, 2020 | block |
| `household_income` | household | ACS income bands | ACS 5-year B19001 | 2009 to 2024 | block group |
| `jobs_by_sector` | job | LODES industry groups | LODES WAC | per LODES version | block |

Notes:

- `group_quarters` lets the map explain prisons and dormitories (the original map's "little green boxes") instead of leaving readers to guess.
- The two race layers meet at 1990. The viewer switches between them with a visible change of regime, because county dots cannot be compared with block dots.
- Category lists come from a registry file per layer: id, label, colour, source column, and the period range each category exists in. Census race categories changed over the decades, and the registry records that.

### Tiles and time encoding

Each layer becomes one PMTiles file with one vector layer named `dots`. Each feature is a distinct dot with two properties:

- `c`: category index into the layer registry;
- `m`: a 32-bit mask, where bit *i* means the dot exists in the *i*-th period listed in the file's metadata.

32 bits cover 4 decennial periods, or 16 ACS vintages, with room to spare.

Measured on the Rhode Island race layer (two periods):

| Encoding | Features | z14 bytes | Total bytes |
|---|---|---|---|
| One feature per dot, with a year mask (chosen) | 1,327,878 | 6.67 MB | 19.6 MB |
| One feature per dot per year | 2,149,946 | 8.98 MB | 21.5 MB |

At zoom 14 the mask saves 26%. Below zoom 14, both encodings hit Tippecanoe's tile-size cap and are thinned to about the same size, so the overall saving is 9%. The gain grows with the number of periods, because a dot present in four years is stored once instead of four times.

Tippecanoe settings: zoom 4 to 14, `-r1 --drop-fraction-as-needed --extend-zooms-if-still-dropping`. Below full zoom, a uniform fraction of dots is dropped, so colour proportions hold; a legend note must say that low zooms show a sample.

### Viewer

The first viewer is plain MapLibre GL JS 6 with the PMTiles protocol, verified in Chrome 158:

- A circle layer coloured by `c`, with an OpenFreeMap basemap (free, no request limits).
- Animation drives `circle-opacity` from a time value *t* between two periods. Dots present in both stay opaque; dots in only the earlier period fade out as *t* rises; dots in only the later one fade in. This follows the change-blindness finding that in-between frames help readers notice change.
- Controls: a period slider with play and pause, a layer switcher, a legend that shows only the categories that exist in the current period, and a "highlight one category" mode that greys out the others.
- Always-visible notes: dots are randomly placed within an area; 2020 counts include privacy noise; low zooms show a sample.

Upgrade path, if per-frame expression updates prove too slow on dense views: deck.gl with `DataFilterExtension`, which filters on the GPU and accepts Arrow columns in 9.4. deepscatter is the alternative but is licensed for non-commercial use only (open issue 6).

### Hosting

- One PMTiles file per layer in a Cloudflare R2 bucket, served through the Protomaps Worker on a custom domain, so tiles are cached at Cloudflare's edge.
- R2 has no egress fees; reads are billed only on cache misses.
- The viewer is a static page (Cloudflare Pages).
- No Mapbox: it bills per map load.

Costs are in the [cost model](cost-model.md).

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

1. **Rhode Island, race, 2010 and 2020.** Done: the [prototype](spike-rhode-island.md).
2. **Fix the mask and the palette** (open issues 1 and 2), and add 1990 and 2000 for Rhode Island from NHGIS.
3. **Add the ACS and LODES adapters** for one state, proving the count table holds three unit types.
4. **National race layer, 1990 to 2020**, with the parallel build, published on R2.
5. **Historic county layer (1790 to 1980)** and the regime switch in the viewer.
6. **Public release**, once open issue 1 is resolved.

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
