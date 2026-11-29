# One-dot-per-person census map: precedent

**Status:** Complete · **Date:** 2026-11-28 · **Depth:** quick (skipped: verifier packets, papers and canon searches, a gap round) · **Decision:** orientation for the user: identify the university one-dot-per-person census map and what a new dot map should take from it
**Companion to:** none · **Evidence folder:** [2026-11-28-racial-dot-map/](2026-11-28-racial-dot-map/) (`raw/search-log.md`, `sources.json`)
**Flip questions:** (1) Is the map the user remembers the UVA Racial Dot Map? Lean yes, now confirmed. (2) Is it still online? Lean no, now confirmed: removed January 2022. (3) Can a 2020 version be built the same way, one dot per person at block level? Lean "with care": 2020 block counts carry deliberate privacy noise `[?]`.
**Revisit:** when the Census Bureau publishes 2030 block-level data, or if the user starts building a dot map in this folder.


> Saved copies of every cited page, the source ledger and the search log are kept outside git, in `.agent-outputs/precedent/` beside the original report.

## Answer

The map is almost certainly the **Racial Dot Map** by Dustin Cable at the University of Virginia's Weldon Cooper Center for Public Service (Demographics Research Group), published in 2013. It drew one dot for each of the 308,745,538 people in the 2010 Census, placed at random inside the census block where each person was counted, and coloured by race and ethnicity: blue for white, green for Black, red for Asian, orange for Hispanic, brown for other ([Cooper Center, 2013](https://www.coopercenter.org/research/little-green-boxes)). It copied the method of Brandon Martin-Anderson's uncoloured Census Dotmap from the MIT Media Lab. The Cooper Center took the map offline in January 2022 and said it would not build a 2020 version. Its reasons were that 2020 data had replaced 2010 data, that colour-coded dots could not show the growth of the multiracial and "Some Other Race" groups, and that the work was beyond its money and staff ([removal notice, archived](https://web.archive.org/web/2022/https://demographics.coopercenter.org/racial-dot-map)). Independent 2020 versions exist: Census Dots, CNN's map, and Ben Schmidt's All of US. The code and method are open, so the hard part of a new map is not the pipeline. It is how to show multiracial people honestly, and how to handle the noise the 2020 Census adds to block counts.

## Already built

- The 2010 per-person dataset and tile pipeline: Cable's [RacialDotMap](https://github.com/unorthodox123/RacialDotMap) code (Python and Processing). Use it instead of writing dot generation from scratch.
- The original uncoloured method: Martin-Anderson's [methods page](https://web.archive.org/web/20150419013313/http://bmander.com/dotmap/methods.html), with a working replication in [meetar/dotmap](https://github.com/meetar/dotmap).
- A 2020 national race dot map: [Census Dots](https://www.censusdots.com/) by Luke Loreti (2025), which Harvard's Data-Smart site lists as the update of the UVA map ([Data-Smart](https://datasmart.hks.harvard.edu/solutions/racial-dot-map.md)). CNN's 2020 map and Ben Schmidt's All of US are also live as of the [Map Room, May 2022](https://www.maproomblog.com/2022/05/one-racial-dot-map-closes-several-new-ones-appear/).
- A fast modern pipeline: CNN's recipe of Mapshaper `-dots`, Tippecanoe vector tiles and Mapbox, built in about six hours on release day ([Mapbox blog](https://www.mapbox.com/blog/cnn-maps-the-most-diverse-usa-ever)).

## Still new

1. Nothing in this run was a novelty claim; this is an orientation report. A one-dot-per-person 2020 race map is not new: [Census Dots](https://www.censusdots.com/) is tagged `X`.
2. An open question, not a claim: whether anyone shows multiracial people in a dot map in a way that answers the Cooper Center's objection. All of US was named as a richer map but its page did not load, so it is untested `[?]`.

## Steal

1. **The block-level random placement method**, from [Martin-Anderson's methods page](https://web.archive.org/web/20150419013313/http://bmander.com/dotmap/methods.html) and [Cable's code](https://github.com/unorthodox123/RacialDotMap): put N random points inside each block, where N is the block's count. This is the whole idea, and it is already written.
2. **CNN's vector-tile pipeline** ([Mapbox blog](https://www.mapbox.com/blog/cnn-maps-the-most-diverse-usa-ever)): Mapshaper `-dots` and Tippecanoe replace the 17 GB CSV, the 12-hour sort and hundreds of thousands of raster tiles that Martin-Anderson needed.
3. **Cut water out of the polygons before placing dots** ([Mapbox blog](https://www.mapbox.com/blog/cnn-maps-the-most-diverse-usa-ever)): this stops dots from landing in rivers, using the Census TIGER AREAWATER files.
4. **A different number of people per dot at each zoom level**, with a legend that changes to match ([Mapbox blog](https://www.mapbox.com/blog/cnn-maps-the-most-diverse-usa-ever)): CNN used 150, 300 and 900 people per dot, because dense areas overflow vector tiles.
5. **Explain the oddities up front**, as Cable did for prisons ([Little Green Boxes](https://www.coopercenter.org/research/little-green-boxes)): inmates are counted where they are held, so prisons appear as solid boxes of colour.

## Avoid

1. **Too few colours for 2020's categories.** This is the stated reason the original was retired ([removal notice](https://web.archive.org/web/2022/https://demographics.coopercenter.org/racial-dot-map)): about 10% of people identified as multiracial in 2020, against 3% in 2010, and "Some Other Race" became the second-largest group. Any five-colour scheme repeats the problem.
2. **A map with no plan for keeping it running.** The Cooper Center said the update was beyond its financial and personnel resources ([removal notice](https://web.archive.org/web/2022/https://demographics.coopercenter.org/racial-dot-map)), and the original Martin-Anderson site is now reachable only through the Wayback Machine ([meetar/dotmap](https://github.com/meetar/dotmap)). Static vector tiles on cheap hosting lower that cost.
3. **Treating 2020 block counts as exact.** The Census Bureau added differential-privacy noise to 2020 data, and its fact sheet reportedly says block-level counts are noisy and should be combined `[?]` ([Census Bureau fact sheet](https://www.census.gov/content/dam/Census/library/factsheets/2021/protecting-the-confidentiality-of-the-2020-census-redistricting-data.pdf); the PDF's text did not extract, so the wording rests on search snippets). CNN placed dots by tract instead of by block.

## Evidence

### Here

Negative inventory: `/Users/brianmickel/Development/dotmap` was empty apart from this report; there is no project memory for it; `find-reports.ts dot map census` matched only unrelated reports in `~/.agents/.agent-outputs/`.

### The original map and its method

| Source | Kind | Finding | Means for us |
|---|---|---|---|
| [Cooper Center, Little Green Boxes](https://www.coopercenter.org/research/little-green-boxes), 2013-09-18 | documented | One dot per person in the 2010 Census, colour-coded by five groups; prisons appear as boxes | Confirms the map, its creator and its colour scheme |
| [unorthodox123/RacialDotMap](https://github.com/unorthodox123/RacialDotMap) | documented | Python and Processing code for the dataset and tiles, adapted from Martin-Anderson | The code can be reused |
| [bmander.com methods, archived](https://web.archive.org/web/20150419013313/http://bmander.com/dotmap/methods.html) | documented | Uniform random dots per block, quadkey sort, raster tiles; 17 GB CSV, about 12 hours to sort | The older pipeline is heavy |
| [meetar/dotmap](https://github.com/meetar/dotmap) | documented | Replication that fills gaps in the methods page | A working copy of the older pipeline |

### Its retirement

| Source | Kind | Finding | Means for us |
|---|---|---|---|
| [Removal notice, Wayback](https://web.archive.org/web/2022/https://demographics.coopercenter.org/racial-dot-map), 2022 | documented | Taken offline because 2020 data replaced it, colour dots could not show multiracial growth, and an update was beyond its resources | Verdict: confirmed. Source of Avoid items 1 and 2 |
| [Mirror of the notice](https://hn.jakechampion.name/reader/http://racialdotmap.demographics.coopercenter.org) | documented | Heading "Removed January 2022" | Dates the removal |
| [The Map Room](https://www.maproomblog.com/2022/05/one-racial-dot-map-closes-several-new-ones-appear/), 2022-05-05 | documented | Reports the closure; CNN's map and All of US carried on | Others kept the format going |

### 2020 successors

| Source | Kind | Finding | Means for us |
|---|---|---|---|
| [Census Dots](https://www.censusdots.com/) | documented | A live 2020 dot map with pages per state | The direct replacement to visit |
| [Harvard Data-Smart](https://datasmart.hks.harvard.edu/solutions/racial-dot-map.md), 2025-07 | documented | Luke Loreti built the 2020 update in 2025 from NHGIS data | Names who made the replacement |
| [Mapbox blog on CNN](https://www.mapbox.com/blog/cnn-maps-the-most-diverse-usa-ever) | documented | Tract-level dots, water removed, three dot scales, built in about six hours | Source of Steal items 2 to 4 |
| [Census Bureau fact sheet](https://www.census.gov/content/dam/Census/library/factsheets/2021/protecting-the-confidentiality-of-the-2020-census-redistricting-data.pdf), 2021 | documented | Block-level noise from differential privacy `[?]` | Avoid item 3 is unverified |

## Coverage

| Source | Status | Evidence or reason |
|---|---|---|
| local | nothing-found | the project folder was empty; past reports matched only unrelated topics |
| industry-oss | found | Cooper Center blog, two GitHub repos, the archived methods page, Census Dots, the CNN write-up ([search log](2026-11-28-racial-dot-map/raw/search-log.md)) |
| papers-talks | skipped | the question was which map it was, which a paper cannot settle; quick depth |
| canonical | skipped | no book principle bears on identifying a published map; quick depth |
| failure-history | found | the Cooper Center's own removal notice (Wayback copy and a mirror) and the Map Room report ([search log](2026-11-28-racial-dot-map/raw/search-log.md)) |
| standards-law | inconclusive | the Census Bureau fact sheet on 2020 privacy noise was fetched, but its text did not extract |

**Stop reason:** supported. The map was identified and its retirement was read in the Cooper Center's own words. Still open: whether All of US handles multiracial people better (its page did not load), and the exact Census Bureau wording on 2020 block accuracy.
