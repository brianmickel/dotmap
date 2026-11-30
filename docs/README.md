# Dotmap design documents

Dotmap is a one-dot-per-person census map that covers many variables and animates across census years, served as static files. These documents describe its design and the evidence behind it.

## Documents

1. [Design](design.md): what to build and how, with open issues first.
2. [Rhode Island prototype](spike-rhode-island.md): what was built and measured on real 2010 and 2020 data.
3. [Decisions](decisions.md): each design choice, the options that lost, and the evidence.
4. [Cost model](cost-model.md): storage, serving and build estimates from measured inputs.
5. [Data sources](data-sources.md): every source checked, with periods, geography, terms and status.

## Background research

- [The original map](research/2026-11-28-racial-dot-map.md): UVA's 2010 Racial Dot Map, and why it was retired.
- [The bigger build](research/2026-11-28-animated-multi-variable-dot-map.md): prior art, adjacent projects and failures, with saved sources.

## Code

The pipeline is in `dotmap/` and the site (viewer and Worker) in `site/`; the root [README](../README.md) says how to build and view them. The first prototype is in git history at commit be1f087, described in the [prototype report](spike-rhode-island.md).
