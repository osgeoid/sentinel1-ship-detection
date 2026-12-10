# Inputs

Small data that every run uses. Nothing here is downloaded by the workflow; only `history/` is written by it.

## `land_osm.geojson`: land mask

OpenStreetMap land polygons cut to the sea box of the tutorial with a margin of 0.05 degrees
(100.20 to 101.20 E, 2.30 to 3.05 N). 28 polygons, WGS 84, GeoJSON (RFC 7946).

- **Source:** `land-polygons-split-4326.zip` from <https://osmdata.openstreetmap.de/data/land-polygons.html>,
  OpenStreetMap data of 2026-12-06 12:00 UTC (the date in the zip's `README.txt`).
- **Made with** (from the folder that holds the zip):

  ```
  ogr2ogr -f GeoJSON -lco RFC7946=YES -lco COORDINATE_PRECISION=7 land_osm.geojson \
    /vsizip/land-polygons-split-4326.zip/land-polygons-split-4326/land_polygons.shp \
    -nlt PROMOTE_TO_MULTI -spat 100.20 2.30 101.20 3.05 -clipsrc 100.20 2.30 101.20 3.05
  ```

- **Why this dataset:** against the coast in the radar image of 2026-12-07 it lies a median of 10 m away, against
  hundreds of metres for Natural Earth 1:10m (`ledger.md`, L13 and L15).
- **To update it:** download the zip again (about 930 MB) and run the line above. Check it with
  `tools/check_coast.py` before replacing this file.

### Licence

© OpenStreetMap contributors. This file is a derived database of OpenStreetMap and is available under the
[Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/). See
<https://www.openstreetmap.org/copyright>. Every map made with it carries the credit "© OpenStreetMap contributors".

The rest of this repository has its own licence; the ODbL applies to this file.

## `history/`: the scenes processed so far, and their points

Two CSV files that the scheduled workflow appends to after each new scene and commits to `main` (decision D5, ledger
L50). They are the memory of the daily runs: which scenes are done, and where earlier points were, for the
recurring-place flag (decisions.md D7).

- `scenes.csv`: one row per scene taken: `scene` (catalogue id), `datetime` (acquisition, UTC), `orbit_state`
  (`ascending` or `descending`, from the catalogue's `sat:orbit_state`), `relative_orbit`, `status` (`processed`, or
  why the scene was not), `points`, `added` (UTC).
- `points.csv`: one row per point of step 9: `scene`, `x` and `y` (metres, UTM zone 47N, EPSG:32647, on the grid of
  the box), `lon` and `lat` (WGS 84), `max_z`, `peak_vv_db`, `peak_vh_db`.
- **Started** 2026-12-09 from the seven scenes processed by the frozen pipeline in M1, M2 and M3 (526 points), moved
  from the GeoPackage used in M3 without a change to any value (ledger L51).
- Rows are only appended; nothing is rewritten. `python tools/history.py show` lists the scenes.
- Derived from Copernicus Sentinel data: "Contains modified Copernicus Sentinel data [2026]".
