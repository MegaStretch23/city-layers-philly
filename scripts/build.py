# /// script
# requires-python = ">=3.11"
# ///
"""build.py - turn the raw downloads (fetch.py) into the web data and the dated Gumroad export.

Every number written here is counted from the raw files; nothing is typed in by hand.

Outputs
  <repo>/data/<layer>.geojson         web layer (trimmed attributes, 5-decimal coordinates)
  <repo>/data/manifest.json           build date, row counts, source links (the page reads this)
  <dist>/city-layers-philly-<date>/   the export folder:
      <layer>.geojson                 full source attributes, 7-decimal coordinates
      fields.csv                      layer, column, source type, non-null rows, row count, min, max
      manifest.json                   build date (UTC), data-as-of (fetch time), extent, rows, sha256 per file, source service + last edit
      README.txt                      what the files are, sources, and the limits of the snapshot
  <dist>/city-layers-philly-<date>.zip

Usage: python3 -I scripts/build.py [--raw DIR] [--repo DIR] [--dist DIR]
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
LAYERS = ["parcels", "zoning", "flood", "canopy"]
# Web layer: the attributes the map shows. The export keeps every source attribute.
WEB_FIELDS = {
    "parcels": ["parcel", "house", "stdir", "stnam", "stdessuf", "addr_std", "pin", "stcod"],
    "zoning": ["code", "long_code", "zoninggroup", "pending"],
    "flood": ["fld_zone", "zone_subty", "sfha_tf", "static_bfe"],
    "canopy": ["grid_id", "total_2008", "total_2018", "gain", "loss", "pct_change"],
}
TITLES = {
    "parcels": "Parcels (DOR)",
    "zoning": "Zoning base districts",
    "flood": "FEMA flood hazard areas",
    "canopy": "Tree canopy change (hex grid)",
}
SOURCE_NAMES = {
    "parcels": "City of Philadelphia DOR parcel layer (ArcGIS, org fLeGjb7u4uXqeF9q)",
    "zoning": "City of Philadelphia zoning base districts, 2025-12 edition",
    "flood": "FEMA flood hazard areas, Philadelphia 2023 update (fema_floodplain_2023)",
    "canopy": "Philadelphia tree canopy change hex grid (hex_tree_canopy, 2008 vs 2018)",
}


def round_coords(obj, nd):
    if isinstance(obj, list):
        if obj and isinstance(obj[0], (int, float)):
            return [round(obj[0], nd), round(obj[1], nd)]
        return [round_coords(x, nd) for x in obj]
    return obj


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def to_date(v):
    """ArcGIS returns dates as epoch milliseconds in GeoJSON; keep ISO text otherwise."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return dt.datetime.fromtimestamp(v / 1000, dt.timezone.utc).date().isoformat()
    return v


def load(raw, layer):
    with open(os.path.join(raw, f"{layer}.geojson"), encoding="utf-8") as f:
        fc = json.load(f)
    with open(os.path.join(raw, f"{layer}.meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    if len(fc["features"]) != meta["rows"]:
        raise RuntimeError(f"{layer}: file has {len(fc['features'])} features, meta says {meta['rows']}")
    return fc, meta


def field_table(layer, fc, meta):
    """One row per source attribute: non-null count, min and max (dates shown as dates)."""
    types = {f["name"]: f["type"] for f in meta.get("source_fields", [])}
    rows = []
    n = len(fc["features"])
    names = []
    for ft in fc["features"]:
        for k in ft.get("properties", {}):
            if k not in names:
                names.append(k)
    for col in names:
        vals = []
        for ft in fc["features"]:
            v = ft.get("properties", {}).get(col)
            if v is not None and v != "":
                vals.append(v)
        stype = types.get(col, "")
        if stype == "Date":
            vals = [to_date(v) for v in vals]
        mn = min(vals, key=lambda x: (str(type(x)), x)) if vals else ""
        mx = max(vals, key=lambda x: (str(type(x)), x)) if vals else ""
        if stype == "Date" and vals:
            mn, mx = min(vals), max(vals)
        rows.append({"layer": layer, "column": col, "source_type": stype, "non_null_rows": len(vals),
                     "row_count": n, "min": mn if vals else "", "max": mx if vals else ""})
    return rows


def write_web(raw, repo, layer, fc):
    out = {"type": "FeatureCollection", "features": []}
    keep = WEB_FIELDS[layer]
    for ft in fc["features"]:
        p = ft.get("properties", {})
        out["features"].append({"type": "Feature",
                                "properties": {k: p.get(k) for k in keep},
                                "geometry": round_coords(ft["geometry"], 5) if ft.get("geometry") else None})
    path = os.path.join(repo, "data", f"{layer}.geojson")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    return path


def write_export(dist_dir, layer, fc):
    out = {"type": "FeatureCollection", "features": []}
    for ft in fc["features"]:
        out["features"].append({"type": "Feature", "properties": ft.get("properties", {}),
                                "geometry": round_coords(ft["geometry"], 7) if ft.get("geometry") else None})
    path = os.path.join(dist_dir, f"{layer}.geojson")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    return path


README = """City Layers - Philadelphia (Old City / Penn's Landing pilot extent)
=================================================================

Build date (UTC): {build_date}
Source data fetched (UTC): {fetched}
Extent (WGS84 lon/lat): {extent}

Files
  parcels.geojson  {rows[parcels]} parcel polygons (DOR parcel layer, every source attribute)
  zoning.geojson   {rows[zoning]} zoning base-district polygons
  flood.geojson    {rows[flood]} FEMA flood hazard polygons
  canopy.geojson   {rows[canopy]} tree-canopy hex cells (2008 and 2018 totals, change)
  fields.csv       one row per attribute: source type, non-null rows, row count, min, max
  manifest.json    build date, row counts, sha256 of each file, source service and last edit date

Sources
{sources}

What this is
  A dated snapshot of the source files for the extent above, counted from the files themselves.
  It is not a live feed. The source last-edit dates in manifest.json say when each city layer last changed;
  this build does not know whether anything changed after the fetch time above.
  Parcel and zoning attributes are the city's; this file adds no judgements, scores or estimates.

Licence and use
  The source data is published by the City of Philadelphia and FEMA as open data. Check each source's own
  terms before commercial reuse; this export carries the source attributes unchanged.
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="/mnt/jarvis-data/cache/city-layers-philly-raw")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--dist", default=os.path.join(REPO, "dist"))
    a = ap.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    build_date = now.date().isoformat()
    os.makedirs(os.path.join(a.repo, "data"), exist_ok=True)
    export_dir = os.path.join(a.dist, f"city-layers-philly-{build_date}")
    if os.path.exists(export_dir):
        shutil.rmtree(export_dir)
    os.makedirs(export_dir)

    fields_all, rows, metas, web_files = [], {}, {}, []
    for layer in LAYERS:
        fc, meta = load(a.raw, layer)
        rows[layer] = len(fc["features"])
        metas[layer] = meta
        web_files.append(write_web(a.raw, a.repo, layer, fc))
        write_export(export_dir, layer, fc)
        fields_all.extend(field_table(layer, fc, meta))

    with open(os.path.join(export_dir, "fields.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["layer", "column", "source_type", "non_null_rows", "row_count", "min", "max"])
        w.writeheader()
        w.writerows(fields_all)

    fetched = max(m["fetched_utc"] for m in metas.values())
    extent = metas["parcels"]["extent_wgs84"]
    manifest = {
        "product": "city-layers-philly",
        "build_date_utc": build_date,
        "built_at_utc": now.isoformat(timespec="seconds"),
        "data_fetched_utc": fetched,
        "extent_wgs84": extent,
        "rows": rows,
        "layers": {l: {"title": TITLES[l], "source": SOURCE_NAMES[l], "service": metas[l]["service"],
                       "source_last_edit": metas[l]["source_last_edit"], "rows": rows[l]} for l in LAYERS},
        "files": {},
    }
    for layer in LAYERS:
        p = os.path.join(export_dir, f"{layer}.geojson")
        manifest["files"][f"{layer}.geojson"] = {"sha256": sha256(p), "bytes": os.path.getsize(p)}
    with open(os.path.join(export_dir, "README.txt"), "w", encoding="utf-8") as f:
        f.write(README.format(
            build_date=build_date, fetched=fetched, extent=extent, rows=rows,
            sources="\n".join(f"  - {TITLES[l]}: {SOURCE_NAMES[l]} ({metas[l]['service']}, source last edit {metas[l]['source_last_edit']})"
                              for l in LAYERS)))
    with open(os.path.join(export_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    zip_path = os.path.join(a.dist, f"city-layers-philly-{build_date}.zip")
    if os.path.exists(zip_path):
        os.remove(zip_path)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(export_dir)):
            z.write(os.path.join(export_dir, name), arcname=f"city-layers-philly-{build_date}/{name}")

    # Web manifest: the page reads only what it needs.
    with open(os.path.join(a.repo, "data", "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"build_date_utc": build_date, "data_fetched_utc": fetched, "extent_wgs84": extent,
                   "rows": rows, "sources": {l: {"title": TITLES[l], "source": SOURCE_NAMES[l],
                                                 "service": metas[l]["service"],
                                                 "source_last_edit": metas[l]["source_last_edit"]} for l in LAYERS}},
                  f, indent=2)
    print(json.dumps({"build_date_utc": build_date, "rows": rows, "export_dir": export_dir,
                      "zip": zip_path, "zip_bytes": os.path.getsize(zip_path)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
