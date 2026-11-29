# Dotmap decisions

**Status:** Living log; each decision is frozen once accepted, and changed only by a later one that supersedes it · **Date:** 2026-11-28
**Supports:** [design](design.md)

Each entry gives the context, the decision, the options that lost, and the evidence. "Proposed" means awaiting the owner's acceptance.

## Decision index

| # | Decision | Status |
|---|---|---|
| D1 | Every source becomes rows in one count table | Proposed |
| D2 | Place dots from one shared random field, in each year's own boundaries | Proposed; measured |
| D3 | Store each distinct dot once, with a year mask | Proposed; measured |
| D4 | One layer per variable family; no dot carries two families | Proposed |
| D5 | Serve static PMTiles from R2 through a Worker; no per-load vendor | Proposed |
| D6 | Start the viewer on MapLibre circle layers; deck.gl is the upgrade | Proposed; prototyped |
| D7 | Mask placement with building footprints when they have room | Proposed; measured |
| D8 | Show before 1990 as a separate county layer | Proposed |

## D1: Every source becomes rows in one count table

**Context.** The map must take many sources (decennial tables, ACS, LODES, later global grids) and keep placement, tiling and the viewer unchanged when one is added.

**Decision.** Adapters convert each source to rows of *(layer, unit, period, geo_vintage, geo_id, category, count, moe, source)*. Categories within a layer are mutually exclusive and exhaustive, and suppressed counts are null.

**Lost.**
- Source-specific code paths through placement: every new source would touch everything.
- A wide table per source: it cannot carry margins of error or nulls uniformly.

**Evidence.** Every source checked fits the shape ([data sources](data-sources.md)). The prototype's PL 94-171 adapter asserts that categories sum to the published total for all 50,830 blocks across both years.

## D2: Place dots from one shared random field

**Context.** Animation is only meaningful if a dot that exists in two years stays put. Block boundaries change every decade.

**Decision.** Use bottom-*k* sampling over a fixed, hash-generated field of ranked candidate points: each region takes its *N* lowest-ranked candidates per category. Place each year in its own boundaries; crosswalks are used only for change statistics.

**Lost.**
- Reseeding each year: it measured 1 of 1,097,379 dots stable.
- Harmonising counts to one geography first: it adds interpolation error, and stability does not need it.
- Matching dots between years by optimal transport: costly, and it invents movement.

**Evidence.** In Rhode Island, 2010 to 2020, 74.9% of 2020 dots keep a 2010 position, which is 87.8% of the ceiling ([prototype](spike-rhode-island.md#stability-results)). No prior art for stable dots across years was found ([precedent](research/2026-11-28-animated-multi-variable-dot-map.md), Still new 1). The idea matches permanent random numbers in coordinated survey sampling.

## D3: Store each distinct dot once, with a year mask

**Context.** Time can be encoded as one tileset per period, one feature per dot per period, or one feature per distinct dot.

**Decision.** One feature per distinct dot, with `c` (category) and `m` (a 32-bit mask of the periods it exists in). The period list lives in the tile file's metadata.

**Lost.**
- One feature per period (26% larger at zoom 14 with two periods, and more with four).
- One tileset per period (duplicates dots and needs two live sources during a fade).

**Evidence.** Measured at 6.67 MB against 8.98 MB at zoom 14 ([prototype](spike-rhode-island.md#tile-results)). The projected national saving with four periods is about 45% at zoom 14 ([cost model](cost-model.md)).

## D4: One layer per variable family; no dot carries two families

**Context.** Users want race "and other things".

**Decision.** Each variable family (race and ethnicity, household income, jobs) is its own layer, with its own unit. The viewer switches layers; it never combines two families into one dot.

**Lost.**
- A person-dot with race, income and education attributes. Block and block-group tables do not cross-tabulate these, so any joint assignment invents a correlation.

**Evidence.**
- Stacked univariate dot layers are the practitioner norm, with a warning to limit variables because colours blend ([Stamen](https://stamen.com/some-thoughts-on-multivariate-maps-ffe364342415/)).
- The prototype shows that even eight categories of one family strain a palette ([screenshots](spike-rhode-island.md#screenshots)).

## D5: Serve static PMTiles from R2 through a Worker; no per-load vendor

**Context.** The original map died partly for lack of money and staff; cost must be near zero and nothing must need a server.

**Decision.** One PMTiles file per layer on Cloudflare R2, read through the Protomaps Worker on a custom domain. A static viewer page and an OpenFreeMap basemap complete the stack.

**Lost.**
- **Mapbox:** billed per map load, about $3,050 a month at 1 million sessions, and proprietary since v2.
- **Directory-of-tiles hosting on Pages:** capped at 20,000 files on the free plan.
- **GitHub Pages:** 1 GB site limit.

**Evidence.** [Cost model](cost-model.md). R2 charges no egress, and the Worker reads from R2 only on cache misses.

## D6: Start the viewer on MapLibre circle layers; deck.gl is the upgrade

**Context.** The viewer must draw hundreds of thousands of dots in view and fade them by year.

**Decision.** MapLibre GL JS 6 circle layers with an opacity expression driven by the year mask. Move to deck.gl with `DataFilterExtension` only if measured frame rates are too low.

**Lost for now.** deepscatter: built-in GPU transitions, but licensed for non-commercial use only. Revisit only if the project is certain to stay non-commercial.

**Evidence.** The prototype renders 255,019 features at zoom 13 with no errors in Chrome 158. Frame rate during playback is not yet measured. MapLibre 6 needs WebGL2, and the default headless test browser lacks it.

## D7: Mask placement with building footprints when they have room

**Context.** Uniform random placement puts dots in parking lots and parks, and readers take dots as real locations.

**Decision.** The placement region is block ∩ buildings when that area is at least 5 m² per person, and the whole block otherwise. Use Microsoft's footprints (CDLA Permissive 2.0), one vintage for all years.

**Lost.**
- No mask: 3.4 times faster to place, but 3.5 points less stable, and dots fall in streets.
- Address points: finer, but licensing differs by source (future direction).

**Evidence.** With the mask, stability is 74.9%; without it, 71.4% ([prototype](spike-rhode-island.md#stability-results)). The screenshots show dots on buildings.

## D8: Show before 1990 as a separate county layer

**Context.** Fine national geography starts in 1990; counties go back to 1790.

**Decision.** A separate `race_ethnicity_historic` layer at county level, with a low maximum zoom and a visible regime switch at 1990. County dots are never animated into block dots as if they were the same people.

**Lost.**
- One continuous 1790 to 2020 animation: it would imply county-era dots are located like block-era dots.

**Evidence.** The Cooper Center's own 1790 to 2010 county animation used 5,000 people per dot ([precedent](research/2026-11-28-animated-multi-variable-dot-map.md)). NHGIS crosswalks start at 1990 ([data sources](data-sources.md)).
