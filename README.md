# city-layers-philly

A static deck.gl map of Philadelphia's parcels, zoning, FEMA flood hazard areas and tree canopy change, for one pilot
extent: **Old City to Penn's Landing**. The map is a free view. The dated export (GeoJSON + field table + manifest) is
sold as a Gumroad product: see *Export* below.

## Run the view locally

No build step. The page loads deck.gl from unpkg.

```bash
python3 -m http.server 8000
# open http://localhost:8000
```

## Layers (pilot extent, build 2026-12-11)

| layer | rows | source |
|---|---|---|
| Parcels (DOR) | 5,078 | City of Philadelphia DOR parcel layer |
| Zoning base districts | 268 | City of Philadelphia zoning base districts (source last edit 2026-03-06) |
| FEMA flood hazard areas | 13 | fema_floodplain_2023 (source last edit 2025-04-15) |
| Tree canopy change (hex grid, 2008 vs 2018) | 34 | hex_tree_canopy (source last edit 2025-01-28) |

Row counts come from `data/manifest.json`, which `scripts/build.py` writes from the downloaded files. The page shows the
build date and the data-fetch time.

All four services are hosted on the City of Philadelphia ArcGIS organisation (fLeGjb7u4uXqeF9q). The flood layer's attribute
fields (for example `fld_zone`, `sfha_tf`) follow the FEMA flood hazard schema, so it is labelled FEMA flood hazard areas; the
City hosts the copy used here.

## Rebuild

```bash
python3 -I scripts/fetch.py                 # downloads the four layers to /mnt/jarvis-data/cache/city-layers-philly-raw (--raw DIR to change)
python3 -I scripts/build.py                 # writes data/ and dist/city-layers-philly-<date>/ + the .zip
```

`fetch.py` checks each download's row count against the service's own count query and fails on a mismatch.
`build.py` counts every number from the raw files; it does not contain typed-in figures.

## Export (paid)

`dist/city-layers-philly-<date>.zip` contains:

- `parcels.geojson`, `zoning.geojson`, `flood.geojson`, `canopy.geojson`: every source attribute, 7-decimal coordinates
- `fields.csv`: one row per attribute (layer, column, source type, non-null rows, row count, min, max)
- `manifest.json`: build date (UTC), data-fetch time, extent, row counts, source services, source last-edit dates, sha256 of each file
- `README.txt`: the files, the sources, and what the snapshot does and does not say

Gumroad product: https://vedovino.gumroad.com/l/bhbyxj?utm_source=github&utm_medium=readme&utm_campaign=city-layers-philly ($9, published 2026-12-11)

## Limits

- Pilot extent only. Not citywide, and no other city.
- A dated snapshot, not a live feed. Nothing here says the data is current beyond the build date and source last-edit dates.
- No street basemap: the view draws the four layers on a plain background.
- City of Philadelphia and FEMA open data. Check each source's own terms before commercial reuse.

## Files

- `index.html`: the map (deck.gl standalone bundle, no build)
- `data/`: web layers + `manifest.json` (written by `build.py`)
- `scripts/fetch.py`: downloads the four layers for the pilot extent
- `scripts/build.py`: builds the web data and the export
