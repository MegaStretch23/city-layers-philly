# /// script
# requires-python = ">=3.11"
# ///
"""fetch.py - download the four Philadelphia source layers for the Old City / Penn's Landing pilot extent.

Sources: City of Philadelphia open data on ArcGIS Online (org fLeGjb7u4uXqeF9q). Each layer is queried with an
envelope (the pilot extent, WGS84) and paged 2000 at a time. Raw output goes to RAW_DIR (outside the repo):
  <RAW_DIR>/<layer>.geojson      all features returned, untouched
  <RAW_DIR>/<layer>.meta.json    query URL, fetch time (UTC), service lastEditDate, row count

Usage: python3 -I scripts/fetch.py [--raw DIR]
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request

BASE = "https://services.arcgis.com/fLeGjb7u4uXqeF9q/ArcGIS/rest/services"
# Old City to Penn's Landing pilot extent (lon_min, lat_min, lon_max, lat_max), WGS84.
EXTENT = (-75.150, 39.935, -75.128, 39.955)
LAYERS = {
    "parcels": "DOR_Parcel/FeatureServer/0",
    "zoning": "zoning_basedistricts_122025/FeatureServer/0",
    "flood": "fema_floodplain_2023/FeatureServer/0",
    "canopy": "hex_tree_canopy/FeatureServer/0",
}
PAGE = 2000


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=120) as r:
        d = json.loads(r.read().decode("utf-8"))
    if "error" in d:
        raise RuntimeError(f"ArcGIS error for {url[:120]}: {d['error']}")
    return d


def envelope_params() -> dict:
    x0, y0, x1, y1 = EXTENT
    return {
        "geometry": f"{x0},{y0},{x1},{y1}",
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "outSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "where": "1=1",
        "outFields": "*",
        "returnGeometry": "true",
        "f": "geojson",
    }


def fetch_layer(name: str, path: str, raw: str) -> dict:
    meta_svc = get_json(f"{BASE}/{path}?f=json")
    edit_ms = (meta_svc.get("editingInfo") or {}).get("lastEditDate")
    edit = (dt.datetime.fromtimestamp(edit_ms / 1000, dt.timezone.utc).date().isoformat()
            if edit_ms else None)
    count = get_json(f"{BASE}/{path}/query?" + urllib.parse.urlencode(
        {**envelope_params(), "returnCountOnly": "true", "f": "json"}))["count"]
    features, offset = [], 0
    while True:
        params = {**envelope_params(), "orderByFields": "OBJECTID", "resultOffset": offset,
                  "resultRecordCount": PAGE}
        page = get_json(f"{BASE}/{path}/query?" + urllib.parse.urlencode(params))
        got = page.get("features", [])
        features.extend(got)
        print(f"  {name}: {len(features)}/{count}", flush=True)
        if len(got) < PAGE:
            break
        offset += PAGE
    if len(features) != count:
        raise RuntimeError(f"{name}: fetched {len(features)} but the count query said {count}")
    out = {"type": "FeatureCollection", "features": features}
    with open(os.path.join(raw, f"{name}.geojson"), "w", encoding="utf-8") as f:
        json.dump(out, f)
    meta = {
        "layer": name,
        "service": f"{BASE}/{path}",
        "extent_wgs84": EXTENT,
        "rows": len(features),
        "source_last_edit": edit,
        "source_fields": [{"name": f["name"], "type": f["type"].replace("esriFieldType", "")}
                          for f in meta_svc.get("fields", [])],
        "fetched_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    with open(os.path.join(raw, f"{name}.meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    return meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="/mnt/jarvis-data/cache/city-layers-philly-raw")
    ap.add_argument("--only", default="", help="comma list of layer names")
    a = ap.parse_args()
    os.makedirs(a.raw, exist_ok=True)
    want = [x for x in a.only.split(",") if x] or list(LAYERS)
    for name in want:
        print(f"fetch {name} <- {LAYERS[name]}", flush=True)
        m = fetch_layer(name, LAYERS[name], a.raw)
        print(json.dumps(m), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
