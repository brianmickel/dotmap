# Dotmap data sources

**Status:** Living catalogue · **Last checked:** 2026-11-28
**Supports:** [design](design.md), section "Count table: the ingest contract" · **Evidence:** [precedent report](research/2026-11-28-animated-multi-variable-dot-map.md)

Each source below either feeds the count table (counts) or shapes where dots may fall (geometry and masks). "Checked" means the provider's own page was read on the date above. "Used" means the Rhode Island prototype ingested it.

## Counts

| Source | Periods | Finest area | Unit and layers | Access | Terms | Status |
|---|---|---|---|---|---|---|
| [PL 94-171 redistricting files](https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/) | 2000, 2010, 2020 | Block | Persons by race and Hispanic origin (P2); group quarters by type (P5) | Bulk zip per state; pipe-delimited geography (2020) or fixed-width geography with a different layout in 2000 and 2010 | Public domain (US government work) | Used, all three years |
| [NHGIS](https://www.nhgis.org/) | "1790 through the present" | Block from 1990 (and some 1970 and 1980 blocks); tract; county | Decennial tables, time series | Web extracts, API, ipumsr, ipumspy; free account | Terms and citation pages exist; not read `[?]` | Checked |
| [ACS 5-year](https://www.census.gov/data/developers/data-sets/acs-5year.html) | 2009 to 2024 (2024 release dated 2026-01-29) | Block group (detailed tables only) | Households, persons, workers: income, education, tenure, nativity, language, commute | Census Data API (key required), or the national table-based summary files (no key; 2021-2024 releases) | Public domain | Used: B19001 from the summary files |
| [LEHD LODES](https://lehd.ces.census.gov/data/) | Annual; LODES8 on 2020 blocks, LODES7 on 2010, LODES5 on 2000 | Block | Jobs by workplace (WAC) and residence (RAC); origin-destination | Gzipped CSV per state | No licence stated; citation required | Used: workplace files 2002-2024 for Rhode Island |
| [IPUMS USA full count](https://usa.ipums.org/usa/) | 1790 to 1950 | County; enumeration district from 1880 (snippet) | Individual records | Extracts; free account | "free of charge"; citation required | Partly checked |
| Brown Longitudinal Tract Database | 1970 to 2010 on 2010 tracts (snippet) | Tract | Harmonised tract tables | Brown site | Unknown | Not reachable: expired certificate |

## Geometry and harmonisation

| Source | Covers | Use | Status |
|---|---|---|---|
| [TIGER/Line blocks](https://www2.census.gov/geo/tiger/TIGER2020/TABBLOCK20/) | 2000, 2010 and 2020 blocks with land and water area; block groups for 2021-2024 | Placement regions | Used |
| [2010-2020 block relationship files](https://www2.census.gov/geo/docs/maps-data/data/rel2020/t10t20/) | Block-to-block land overlap | Change statistics; stability diagnostics | Used: finds the 12,921 Rhode Island blocks unchanged from 2010 to 2020, 10,729 of them renumbered |
| [NHGIS geographic crosswalks](https://www.nhgis.org/geographic-crosswalks) | Blocks from 1990, 2000 and 2020 to 2010; 2010 to 2020; block groups, tracts and counties for more years; target-density weighting | Change statistics across 1990 to 2020 | Checked |
| NHGIS historical boundaries | Counties back to 1790 | Historic county layer | Not yet checked |

## Placement masks

| Source | Coverage | Terms | Status |
|---|---|---|---|
| [Microsoft Global ML Building Footprints](https://github.com/microsoft/GlobalMLBuildingFootprints) | Global; imagery before 2014 excluded; the 2026-02-03 release has 603,665 buildings in Rhode Island | CDLA Permissive 2.0 | Used; the old US-only host did not resolve |
| [Google Open Buildings](https://sites.research.google/open-buildings/) | Africa, Asia, Latin America; no mainland US | CC BY 4.0 or ODbL | Checked: not usable for the US |
| [Overture addresses and buildings](https://docs.overturemaps.org/attribution/) | Addresses from many open sources, including the US National Address Database | Per-source terms | Checked; licence per theme not settled `[?]` |

## World layers (future)

| Source | Periods | Resolution | Terms | Status |
|---|---|---|---|---|
| [WorldPop](https://www.worldpop.org/methods/populations/) | 2015 to 2030 (top-down) | 100 m and 1 km | "open"; must not be used to discriminate against, exploit or surveil people | Checked |
| [GHS-POP R2023A](https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php) | 1975 to 2030 | Not stated on page | Not read `[?]` | Checked |
| Meta High Resolution Settlement Layer, Kontur | Unknown | Unknown | Unknown | Not reachable (HDX returned 403) |

## Caveats that apply to every Census source

- **2020 privacy noise.** Published 2020 block counts carry deliberate noise. An independent evaluation measured a mean absolute error of 4.9 people per block, worse for Hispanic and multiracial groups ([Kenny et al. 2024](https://arxiv.org/html/2306.07521v3)). The Bureau has said it cannot deliver "nearly perfect accuracy in block-level data" ([2021 release](https://www.census.gov/newsroom/press-releases/2021/2020-census-key-parameters.html)).
- **The 2026 ban on noise infusion.** Commerce order DAO 216-26 (June 2026) bans noise infusion in Census products. The Bureau "will rely solely on coarsening and suppression", which "can reduce the amount and detail of data published, especially for small geographic areas" ([Census director, August 2026](https://www.census.gov/newsroom/blogs/director/2026/08/understanding-the-new-disclosure-avoidance-policy.html)). Expect null counts and coarser areas in new releases.
- **Race over time.** The Bureau advises caution comparing 2010 and 2020 race data because of question and coding changes ([Census, 2021](https://www.census.gov/library/stories/2021/08/improved-race-ethnicity-measures-reveal-united-states-population-much-more-multiracial.html)).
- **Fine geography before 1990.** Nationwide tracts start in 1990; earlier blocks and tracts cover cities only. This rests on one Census history page whose saved copy did not match `[?]`.

## Add a source

1. Write an adapter that emits count-table rows ([design](design.md), section "Count table: the ingest contract").
2. Add a registry entry for its layer: categories, labels, colours, unit and periods.
3. Add a row here, with terms and status.
4. Check that its categories are mutually exclusive and sum to the source total.
