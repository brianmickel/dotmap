"""Source adapters. Each module turns one source into count tables for one layer, and exposes:

  fetch(st, period)            download what read and geometry need
  read(layer, st, period)      a Counts whose columns are layer.category_ids, in that order
  geometry(st, period)         area id -> polygon, for the areas read returns

Each adapter owns its source's file names, URLs and layouts, and the mapping from the layer's
category ids to source columns. The layer's id, unit and category order come from the registry.
"""
