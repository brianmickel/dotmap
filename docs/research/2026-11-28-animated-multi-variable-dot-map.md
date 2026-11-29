# Comprehensive, animated, multi-variable dot map: precedent

**Status:** Complete · **Date:** 2026-11-28 · **Depth:** full (four channels, one gap round of two channels, quotes checked against saved pages by the parent; no independent verifier agents) · **Decision:** how to build a one-dot-per-unit map that covers many variables (race and beyond), animates across time, ingests many data sources, and is served cheaply: what to adopt, what to build, what to avoid
**Companion to:** [2026-11-28-racial-dot-map.md](2026-11-28-racial-dot-map.md) (which map the user remembered, and why it was retired) · **Evidence folder:** [2026-11-28-animated-multi-variable-dot-map/](2026-11-28-animated-multi-variable-dot-map/) (`raw/search-log.md`, `sources.json`)
**Flip questions:**
1. How far back can a national, fine-grained, animated map go? Lean was "back to 1940". Now: blocks harmonised from 1990 on; before that, counties (1790 on) and city tracts only.
2. Can one dot carry several variables (race, income, age) at once? Lean was yes. Now: no for most pairs, because blocks publish each variable as its own table, not as a cross-tabulation (inference, see Still new 3).
3. Is a static-file stack cheap enough at about 330 million points per year? Lean was yes. Now confirmed on documented prices; no measured project cost was found.
4. Does a flexible, animated, multi-variable dot map already exist that we would rebuild? Lean was partly. Now partly: pieces exist (Census Dots, CNN, All of US, Social Explorer, the Cooper Center's county animation), but no one tool combines them.
5. Will future Census data still support block-level dots? Lean was yes. Now at risk: a June 2026 Commerce order bans noise infusion, and the Bureau says it will rely on coarsening and suppression instead.

**Revisit:** when the Census Bureau publishes its implementation guidance for the Commerce noise-infusion order, or its planned 2027 demonstration data for the 2030 Census; otherwise on 2027-06-01.


> Saved copies of every cited page, the source ledger and the search log are kept outside git, in `.agent-outputs/precedent/` beside the original report.

## Answer

Build it as a pipeline that turns any count table into dots, not as a race map with extras. Every source reduces to rows of *(place, year, variable, category, count)*. Dots are generated from those rows by a seeded random placement, so every variable and year flows through one path. The national, fine-grained spine is 1990, 2000, 2010 and 2020 census blocks, harmonised to one geography with [NHGIS block crosswalks](https://www.nhgis.org/geographic-crosswalks). Earlier years drop to counties, which go back to 1790, as the Cooper Center's own [1790-2010 county dot animation](https://www.coopercenter.org/research/animating-historical-county-boundaries-and-census-data) did. Non-race variables come from ACS block groups and jobs from LODES blocks. Each variable is its own dot layer, because block data do not say which people share which traits. The stack can be entirely static: Tippecanoe to PMTiles on [Cloudflare R2](https://developers.cloudflare.com/r2/pricing/), with no egress fees, plus MapLibre with deck.gl, or deepscatter, in the browser. That costs single-digit dollars a month on documented prices. Three things are genuinely unsolved and worth the build effort:

- keeping dots stable across years, so the animation shows change rather than reshuffled noise;
- showing multiracial and "Some Other Race" people, the failure that retired the original map;
- coping with census data that is deliberately noisy for 2020 and will be coarsened or suppressed from now on.

## Already built

- **One dot per person for 2020, coloured by race:** [Census Dots](https://www.censusdots.com/), CNN's map, and Ben Schmidt's All of US exist (see the companion report). Do not build "the 2020 version" as the goal; it is done.
- **Dot generation:** [Mapshaper `-dots`](https://mapshaper.org/docs/reference.html) takes several fields with one colour each, plus an `evenness` setting from purely random to evenly spaced. [tidycensus `as_dot_density`](https://walker-data.com/tidycensus/reference/as_dot_density.html) does the same in R, with optional water removal. Use these instead of writing a point-in-polygon sampler, unless the seed and stability needs below force it.
- **Harmonised geography across years:** [NHGIS crosswalks](https://www.nhgis.org/geographic-crosswalks) for blocks from 1990, 2000 and 2020 to 2010 blocks, and from 2010 to 2020 blocks, using target-density weighting. Use them instead of interpolating boundaries yourself.
- **Historical tables in one place:** [NHGIS](https://www.nhgis.org/), "1790 through the present", with an API. Social Explorer covers [610,000+ variables from 29 publishers](https://www.socialexplorer.com/about) behind paid tiers, but as shaded maps, not dots.
- **Static tile hosting:** [PMTiles](https://github.com/protomaps/PMTiles), one file on object storage, with a [Protomaps Worker for Cloudflare](https://docs.protomaps.com/deploy/cloudflare). Free basemaps are available from [OpenFreeMap](https://openfreemap.org/) or as a self-hosted [Protomaps build](https://docs.protomaps.com/basemaps/downloads).
- **Rendering many points with transitions:** [deepscatter](https://github.com/nomic-ai/deepscatter), which uses Arrow quadtree tiles and GPU-interpolated transitions between plot states. Its licence is non-commercial. Also [deck.gl DataFilterExtension](https://deck.gl/docs/api-reference/extensions/data-filter-extension), which filters on the GPU by a numeric value such as year.

## Still new

1. **Dots that keep their identity across years.** We searched for seeded or matched placement across census years and for "dot identity" write-ups ([search log](2026-11-28-animated-multi-variable-dot-map/raw/search-log.md), gap round 2). Nothing was found. Closest prior art:
   - [deepscatter](https://github.com/nomic-ai/deepscatter) interpolates between `x0` and `x` on the GPU. Tagged `A`: it animates positions but says nothing about which person-dot persists.
   - [Mapshaper `evenness`](https://mapshaper.org/docs/reference.html), tagged `A`. Its reference lists no seed option in the part that was read.
   - The [per-timestep PMTiles layers demo](https://dev.to/u11d/faster-geospatial-animations-with-pmtiles-multi-layer-mvt-time-series-in-openlayers-30d6), tagged `A`. It is a toy with no point counts.
   - No `X` was found. The claim stands, but the search was thin.
2. **One timeline that switches geography as data allows (counties 1790-1980, blocks 1990-2020) with consistent dot meaning.** Two `Y` sources defeat it only together: the [Cooper Center county animation](https://www.coopercenter.org/research/animating-historical-county-boundaries-and-census-data) (counties only, 5,000 people per dot) and [NHGIS crosswalks](https://www.nhgis.org/geographic-crosswalks) (harmonised blocks from 1990, no viewer). Partly anticipated: the novelty is the joining, not either part.
3. **Many switchable variables on one dot map.** [Stamen's essay](https://stamen.com/some-thoughts-on-multivariate-maps-ffe364342415/) shows stacked univariate dot layers, tagged `A`. Kyle Walker's [immigrant map](https://personal.tcu.edu/kylewalker/immigrant-america/about.html) covers one ACS variable family, tagged `A`. Our own inference: a single dot cannot honestly carry race and income together at block level. Those cross-tabulations are not published there, so a joint dot would invent a correlation. This is reasoning, not a sourced finding `[?]`.

## Steal

1. **The long count table as the ingest contract**, *(geo id, year, variable, category, count, margin of error)*. Every source checked fits it: decennial tables via [NHGIS](https://www.nhgis.org/), [ACS 5-year](https://www.census.gov/data/developers/data-sets/acs-5year.html) block groups for 2009-2024, and [LODES](https://lehd.ces.census.gov/data/) jobs by block, in versions for 2000, 2010 and 2020 blocks. It saves one bespoke pipeline per source. The shape is our synthesis; the sources only show that each fits it.
2. **NHGIS block crosswalks to put 1990-2020 on 2010 blocks** ([NHGIS](https://www.nhgis.org/geographic-crosswalks)). This is the only checked way to make block-level animation compare like with like, and it saves building areal interpolation.
3. **PMTiles on R2 behind the Protomaps Worker.** R2 charges $0.015 per GB-month, $0.36 per million reads and no egress ([R2 pricing](https://developers.cloudflare.com/r2/pricing/)). The Worker caches tiles, so R2 is billed "only on tile cache misses", and Workers cost $5 a month with 10 million requests included ([Protomaps](https://docs.protomaps.com/deploy/cloudflare)). For scale, Martin-Anderson's 2010 points were a 17 GB CSV (companion report). Our estimate is that a few such years of tiles cost a few dollars a month to store.
4. **Mapshaper `-dots` for generation** ([reference](https://mapshaper.org/docs/reference.html)): it takes several fields with per-field colours and has an `evenness` control. CNN went from release to a national map in about six hours with it (companion report).
5. **Stacked univariate layers, one per variable, with a capped number of categories shown at once** ([Stamen](https://stamen.com/some-thoughts-on-multivariate-maps-ffe364342415/)). It warns that dense dots blend colours and that the best blend mode is unclear.
6. **deck.gl DataFilterExtension with year as the filter value** ([deck.gl](https://deck.gl/docs/api-reference/extensions/data-filter-extension)). Changing the range during animation has "very little cost", on 32-bit floats. Or use **deepscatter's built-in transitions** ([repo](https://github.com/nomic-ai/deepscatter)) if a non-commercial licence is acceptable.
7. **Tweened transitions between years.** [Fish (2010)](https://d.lib.msu.edu/etd/17458/FULL_TEXT/view) measured change blindness in animated maps and found tweening influenced change detection. That argues for interpolated transitions, not hard cuts between years.
8. **Mask placement with water and building footprints.** [Microsoft footprints](https://github.com/microsoft/GlobalMLBuildingFootprints) are CDLA Permissive 2.0. [Google Open Buildings](https://sites.research.google/open-buildings/) lists no mainland US. The [Axis Maps guide](https://www.axismaps.com/guide/dot-density) says to place dots only where the phenomenon exists.

## Avoid

1. **A fixed palette that cannot show the categories people now use.** The Cooper Center retired its map because colour-coded dots could not show multiracial growth: 10% in 2020 against 3% in 2010 ([removal notice](https://web.archive.org/web/2022/https://demographics.coopercenter.org/racial-dot-map); Census Bureau: [2.9% to 10.2%](https://www.census.gov/library/stories/2021/08/improved-race-ethnicity-measures-reveal-united-states-population-much-more-multiracial.html)). The Bureau also says 2010-2020 race comparisons "should be made with caution", which matters for an animation.
2. **A map that depends on one person's or one office's upkeep.** The checked events:
   - The Cooper Center said an update was beyond its "financial and personnel resources" ([notice](https://web.archive.org/web/2022/https://demographics.coopercenter.org/racial-dot-map)).
   - Martin-Anderson's original site survives only in the Wayback Machine (companion report).
   - All of US failed to load today with an expired certificate ([channel D](2026-11-28-animated-multi-variable-dot-map/raw/channel-d-adjacent-failures.md)).
   - The Census Bureau retired its own Data Mapper on 2024-10-08 and American FactFinder on 2020-03-31 ([decommissioned list](https://www.census.gov/mobile/?cid=PQ); [AFF FAQ](https://www.census.gov/help/topics/faq.why-was-american-factfinder-retired.html)).

   Static files and a rebuild script that anyone can rerun are the defence.
3. **Treating block counts as exact, or assuming future releases will have them.**
   - 2020 block counts carry privacy noise. An independent evaluation measured a mean absolute error of 4.9 people per block in the published counts, and found the noisy file unusable without modelling "especially for Hispanic and multiracial populations" ([Kenny et al. 2024](https://arxiv.org/html/2306.07521v3)).
   - Commerce order DAO 216-26 now bans noise infusion. The Bureau "will rely solely on coarsening and suppression", which "can reduce the amount and detail of data published, especially for small geographic areas" ([Census director, Aug 2026](https://www.census.gov/newsroom/blogs/director/2026/08/understanding-the-new-disclosure-avoidance-policy.html)). Its own privacy page is marked "no longer current" ([Census](https://www.census.gov/programs-surveys/decennial-census/decade/2020/planning-management/process/disclosure-avoidance/differential-privacy.html)).
   - Design for suppressed cells and coarser geography in 2030 data.
4. **A renderer or plugin whose licence or runtime can be pulled.** Flash's end broke the NYT's 2010 block map ([channel D](2026-11-28-animated-multi-variable-dot-map/raw/channel-d-adjacent-failures.md), snippet-level evidence `[?]`). Mapbox GL JS v2 went proprietary in December 2020 and MapLibre forked from it (secondary source `[?]`). deepscatter is "NC-CC-BY-SA ... for all noncommercial use" ([repo](https://github.com/nomic-ai/deepscatter)), so check that before building on it.
5. **Reading dot positions as real addresses.** Prisons show as solid boxes because inmates are counted at the facility (companion report). The [Axis Maps guide](https://www.axismaps.com/guide/dot-density) warns that readers "infer dot locations as precise locations". Say on the map that dots are randomly placed within an area.

## Evidence

### Here

Negative inventory: `/Users/brianmickel/Development/dotmap` holds only `.agent-outputs/`, created by this run; there is no project memory; the companion report `2026-11-28-racial-dot-map.md` is the only prior report on this topic (`find-reports.ts dot map census` matched only unrelated reports).

### Data sources and time depth

| Source | Kind | Finding | Means for us |
|---|---|---|---|
| [NHGIS](https://www.nhgis.org/) | documented | Tables "1790 through the present", blocks included; API, ipumsr, ipumspy | Main ingest source for decennial history |
| [NHGIS crosswalks](https://www.nhgis.org/geographic-crosswalks) | documented | Block crosswalks 1990, 2000 and 2020 to 2010 blocks; 2010 to 2020 blocks; target-density weighting | National block animation starts in 1990 |
| [Census tract history](https://www.census.gov/history/www/programs/geography/tracts_and_block_numbering_areas.html), revised 2024-09-03 per channel | documented | Tracts in 8 cities in 1910, city blocks from 1940, national coverage in 1990 `[?]` (the saved copy served other text) | Pre-1990 below county is city-only |
| [ACS 5-year API](https://www.census.gov/data/developers/data-sets/acs-5year.html) | documented | 2009-2024; block groups in Detailed Tables only; estimates; API key required | Non-race variables at block-group level, with margins of error |
| [LODES](https://lehd.ces.census.gov/data/) | documented | Jobs by workplace and residence block; LODES8 on 2020 blocks, LODES7 on 2010, LODES5 on 2000 | Daytime "where people work" dots |
| [Microsoft footprints](https://github.com/microsoft/GlobalMLBuildingFootprints), entry 2026-11-12 | documented | CDLA Permissive 2.0; imagery before 2014 excluded | Placement mask |
| [Google Open Buildings](https://sites.research.google/open-buildings/) | documented | Country list excludes the mainland US | Not usable for the US |
| [Overture attribution](https://docs.overturemaps.org/attribution/) | documented | Addresses from many open sources including the US National Address Database, each with its own terms | Optional finer placement; check terms per source |
| [WorldPop methods](https://www.worldpop.org/methods/populations/) | documented | 100 m and 1 km grids for 2015-2030 | Path to a world version, gridded rather than per person |
| [GHS-POP R2023A](https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php) | documented | "multitemporal (1975-2030)"; resolution and licence not on page | Global time series; licence unchecked `[?]` |

### Representation and animation

| Source | Kind | Finding | Means for us |
|---|---|---|---|
| [tidycensus as_dot_density](https://walker-data.com/tidycensus/reference/as_dot_density.html) | documented | "Dots are placed randomly within polygons"; optional water erase | Reference implementation |
| [Mapshaper -dots](https://mapshaper.org/docs/reference.html) | documented | Several fields and colours; `evenness` from 0 (random) to 1 (even) | Generator; no seed seen |
| [Stamen, Kelleher](https://stamen.com/some-thoughts-on-multivariate-maps-ffe364342415/), 2021-03-23, updated 2022-09-20 | practitioner | Stacked univariate dot maps; blend mode unclear; limit the variables | Caps categories shown at once |
| [Axis Maps guide](https://www.axismaps.com/guide/dot-density) | documented | Readers take random dots as precise; keep dots out of lakes; raise the dot value until white space shows | Legend copy and dot-value rule |
| [Census multiracial story](https://www.census.gov/library/stories/2021/08/improved-race-ethnicity-measures-reveal-united-states-population-much-more-multiracial.html), 2021-08-12 | documented | Two or More Races rose from 2.9% to 10.2%; compare 2010 and 2020 "with caution" | Category design and animation caveat |
| [Kenny et al.](https://arxiv.org/html/2306.07521v3), v3 2024-02-10 | measured | Block mean absolute error 4.9 (published counts) and 39.1 (noisy file); worst for Hispanic and multiracial groups | Show uncertainty, or aggregate when zoomed in |
| [Fish 2010 thesis](https://d.lib.msu.edu/etd/17458/FULL_TEXT/view) | measured | Readers miss changes between animation frames; tweening influenced detection | Interpolate between years |
| [Slocum et al., 5th ed., contents](https://www.routledge.com/Thematic-Cartography-and-Geovisualization/Slocum-McMaster-Kessler-Howard/p/book/9781003623588) | canonical (table of contents only) | Chapters 15 Dasymetric, 18 Dot Mapping, 21 Multivariate, 23 Spatiotemporal, 26 Uncertainty | The reading list for design; chapters not read |

### Frontend and serving

| Source | Kind | Finding | Means for us |
|---|---|---|---|
| [deepscatter](https://github.com/nomic-ai/deepscatter) | documented and marketing | Claims "scales over a billion points"; examples are 5.5M and 20M; GPU transitions; non-commercial licence | Strong fit for animation; licence and scale are unproven at 330M |
| [deck.gl DataFilterExtension](https://deck.gl/docs/api-reference/extensions/data-filter-extension) | documented | GPU filter on 1-4 numeric values; cheap to update during animation | Year slider without re-uploading data |
| [Lonboard performance](https://developmentseed.org/lonboard/latest/performance/) | measured (vendor) | "a few million points with minimal lag" on an M2 laptop | Raw points in one view must stay in the millions, so tiling and dropping are required |
| [Tippecanoe](https://github.com/felt/tippecanoe) | documented | Drops points below max zoom; 500K bytes and 200,000 features per tile by default; one layer per input file | Per-year layers or per-year attributes are both possible |
| [Per-timestep PMTiles demo](https://dev.to/u11d/faster-geospatial-animations-with-pmtiles-multi-layer-mvt-time-series-in-openlayers-30d6), "Jul 8" (year not shown) | documented (toy) | One archive, one layer per timestep | Time-encoding pattern, unmeasured at scale |
| [PMTiles](https://github.com/protomaps/PMTiles) and [cloud storage notes](https://docs.protomaps.com/pmtiles/cloud-storage) | documented | Single file on S3-like storage; needs range requests; R2 recommended for "no bandwidth fees" | Hosting format |
| [Protomaps on Cloudflare](https://docs.protomaps.com/deploy/cloudflare) | documented | Worker plus R2; caching only on a custom domain; $5 a month includes 10M requests | Serving layer |
| [R2 pricing](https://developers.cloudflare.com/r2/pricing/) | pricing | $0.015/GB-month; Class A $4.50/M; Class B $0.36/M; no egress | Cost floor |
| [Cloudflare Pages limits](https://developers.cloudflare.com/pages/platform/limits/) | documented | 25 MiB per file; 20,000 files on Free | Tiles go on R2, not Pages |
| [Mapbox map-load pricing](https://docs.mapbox.com/mapbox-gl-js/guides/pricing) | pricing | A map load is billed each time a Map object initialises | Cost grows with visits; use MapLibre with a free basemap |
| [OpenFreeMap](https://openfreemap.org/) | documented | No limits on map views or requests | Free basemap |
| [Protomaps basemap builds](https://docs.protomaps.com/basemaps/downloads) | documented | Planet about 120 GB at zoom 0-15, ODbL, daily builds | Self-hosted basemap option |

### Adjacent projects and failure history

| Source | Kind | Finding | Means for us |
|---|---|---|---|
| [Cooper Center removal notice](https://web.archive.org/web/2022/https://demographics.coopercenter.org/racial-dot-map) | documented | Retired in January 2022 over 2020 data, multiracial growth and resources | Avoid 1 and 2 |
| [Cooper Center county animation](https://www.coopercenter.org/research/animating-historical-county-boundaries-and-census-data), 2013-03-11 | documented | Animated 1790-2010 county density, "every dot represents 5,000 people" | Precedent for the pre-1990 regime |
| [Kyle Walker, Mapping Immigrant America](https://personal.tcu.edu/kylewalker/immigrant-america/about.html) | documented | ACS 2009-2013 tracts, about 20 immigrants per dot, Mapbox | A non-race variable as dots |
| [Census decommissioned tools](https://www.census.gov/mobile/?cid=PQ) | documented | 2010 Interactive Population Map retired 2018-08-21; Data Mapper 2024-10-08; AFF 2020-03-31 | Avoid 2 |
| [AFF retirement FAQ](https://www.census.gov/help/topics/faq.why-was-american-factfinder-retired.html) | documented | "Resources needed to maintain an old system duplicate efforts" | Avoid 2 |
| [Social Explorer](https://www.socialexplorer.com/about) | marketing | 610,000+ variables; Premium and Platinum tiers; no dot maps mentioned | Paid adjacent tool, not a dot map |
| [Census director on DAO 216-26](https://www.census.gov/newsroom/blogs/director/2026/08/understanding-the-new-disclosure-avoidance-policy.html), 2026-08 | documented | Coarsening and suppression only from now on; 2030 research redirected | Avoid 3 |
| [Carolina Demography](https://carolinademography.cpc.unc.edu/2026/09/02/federal-policy-will-limit-the-public-data-available-to-nc-communities/), 2026-09-02 | analysis | Expects "much less" small-area data; 2030 demonstration data planned for 2027 | Revisit trigger |

## Coverage

| Source | Status | Evidence or reason |
|---|---|---|
| local | nothing-found | the project folder is empty apart from this run's outputs; the companion report is the only prior report |
| industry-oss | found | channels A, C and D plus gap rounds 1 and 2: NHGIS, ACS, LODES, Mapshaper, tidycensus, Tippecanoe, PMTiles, Protomaps, deck.gl, deepscatter, MapLibre releases, Mapbox, OpenFreeMap, R2 ([search log](2026-11-28-animated-multi-variable-dot-map/raw/search-log.md)) |
| papers-talks | found | Kenny et al. 2024 on privacy noise (read); Fish 2010 on change blindness (read); Roth 2010 and Archambault 2011 were snippet-only ([search log](2026-11-28-animated-multi-variable-dot-map/raw/search-log.md)) |
| canonical | inconclusive | Slocum et al. 5th edition contents name the relevant chapters (15, 18, 21, 23, 26), but no chapter text was read |
| failure-history | found | Cooper Center retirement, Census tool retirements, the expired All of US certificate, Flash and Mapbox licence events (the last two secondary) ([channel D](2026-11-28-animated-multi-variable-dot-map/raw/channel-d-adjacent-failures.md)) |
| data-benchmarks | found | Lonboard's "few million points" figure, deepscatter's examples and its billion-point claim; no measured benchmark at 330M points in a browser was found |
| standards-law | found | Census key-parameters release, the privacy page marked no longer current, DAO 216-26 as described by the Census director; licences for Microsoft footprints (CDLA Permissive 2.0), deepscatter (non-commercial) and Protomaps (ODbL) |
| community | skipped | forums would tune tile settings but cannot change the stack or the data limits, which docs and pricing settle; a build-time question for later |

**Stop reason:** supported. The gap round added two decisive facts: block crosswalks start in 1990, and the 2026 noise-infusion ban. Both changed the answer, so a second gap round would have been justified only for the open items below, none of which changes the stack choice. Still open:

- no measured cost or performance for a 330M-point-per-year PMTiles or deepscatter build;
- no prior art on keeping dot identity across years (a thin search);
- licences for GHS-POP, WorldPop and Overture buildings;
- the exact tract and block coverage by year before 1990;
- whether All of US is down for good or only has a lapsed certificate.
