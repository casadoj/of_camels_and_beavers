"""Shrink the GeoJSON layers served by the website (``docs/index.html``).

The layers written by the notebooks keep full precision and every attribute, which
makes the web map download ~130 MB on each visit. This script produces lightweight
copies for display only:

* coordinates are rounded to ``COORDINATE_DECIMALS`` decimal degrees
  (5 decimals ~ 1 m);
* geometries are simplified (Douglas-Peucker, topology preserved) with a per-layer
  tolerance in decimal degrees (0.0001 deg ~ 9 m in longitude / 11 m in latitude
  at the latitude of Spain);
* only the attributes read by ``index.html`` are kept;
* float attributes are rounded to ``FLOAT_DECIMALS`` decimals (popups show at most
  2 decimals). Missing values (NaN/None) are kept as ``null``, never filled.

Re-run it after the website notebooks (``camels_3_website``, ``beavers_3_website``)
rewrite ``stations.geojson`` or ``reservoirs.geojson``. Re-running on an already
optimised file is safe: rounding and simplifying again changes almost nothing.

Usage
-----
    uv run python docs/layers/optimize_layers.py [-i INPUT_DIR] [-o OUTPUT_DIR]

By default it reads and writes ``docs/layers`` (in place).
"""

import argparse
import json
import math
from pathlib import Path

import geopandas as gpd

COORDINATE_DECIMALS = 5
FLOAT_DECIMALS = 4

METEO = [
    f"{var}_{src}"
    for var in ("precip_mm", "temp_degC", "pet_mm")
    for src in ("rocio", "cerra", "emo")
]
PERFORMANCE = ["NSE", "KGE", "Beta-KGE", "Alpha-NSE", "Pearson-r"]

# layer name -> (simplification tolerance [deg], attributes used by index.html)
# Keep the attribute lists in sync with the popups/symbology in docs/index.html.
LAYERS: dict[str, tuple[float, list[str]]] = {
    "stations": (
        0.0,
        ["id", "name", "river", "basin", "catch_skm", "start", "end", "regime",
         "discharge_mm", *PERFORMANCE, *METEO],
    ),
    "reservoirs": (
        0.0002,
        ["id", "name", "river", "basin", "catch_skm", "cap_mcm", "start", "end",
         "main_use", "filling", "outflow_mm", *PERFORMANCE, *METEO],
    ),
    "stations_basins_web": (0.0004, ["ID"]),
    "reservoirs_basins_web": (0.0004, ["ID"]),
    "basin_authorities": (0.001, ["NOM_DEMAR"]),
    "rivers": (0.0003, []),
    "rivers_smaller": (0.0002, []),
}


def _round_coords(coords, ndigits: int):
    """Recursively round a GeoJSON coordinate array."""
    if isinstance(coords[0], (int, float)):
        return [round(c, ndigits) for c in coords]
    return [_round_coords(c, ndigits) for c in coords]


def _clean_value(value):
    """Round floats and turn NaN into None (-> JSON null)."""
    if isinstance(value, float):
        return None if math.isnan(value) else round(value, FLOAT_DECIMALS)
    return value


def _count_vertices(coords) -> int:
    if isinstance(coords[0], (int, float)):
        return 1
    return sum(_count_vertices(c) for c in coords)


def optimize_layer(
    src: Path, dst: Path, tolerance_deg: float, keep: list[str]
) -> None:
    """Simplify, round and strip attributes of one GeoJSON layer.

    Parameters
    ----------
    src : Path
        Input GeoJSON (any CRS; reprojected to EPSG:4326 if needed).
    dst : Path
        Output GeoJSON (EPSG:4326, RFC 7946 style, no ``crs`` member).
    tolerance_deg : float
        Douglas-Peucker tolerance in decimal degrees; 0 disables simplification.
    keep : list of str
        Attributes to keep. Missing ones are reported and skipped.
    """
    gdf = gpd.read_file(src)
    if gdf.crs is not None and gdf.crs.to_epsg() != 4326:
        # EPSG:4258 (ETRS89) and 4326 differ by < 1 m; reproject anyway for
        # correctness.
        gdf = gdf.to_crs(epsg=4326)

    missing = [c for c in keep if c not in gdf.columns]
    if missing:
        print(f"  warning: attributes not found in {src.name}: {missing}")
    gdf = gdf[[c for c in keep if c in gdf.columns] + ["geometry"]]

    if tolerance_deg > 0:
        gdf["geometry"] = gdf.geometry.simplify(
            tolerance_deg, preserve_topology=True
        )

    n_empty = int((gdf.geometry.isna() | gdf.geometry.is_empty).sum())
    if n_empty:
        print(f"  warning: {n_empty} empty geometries in {src.name} (kept as null)")

    # Build the GeoJSON by hand to control rounding and keep the output compact.
    features = []
    n_vertices = 0
    # Note: iterate by row position; ``to_dict("records")`` returns an empty list
    # when there are no attribute columns (e.g. rivers), which would drop features.
    attributes = gdf.drop(columns="geometry")
    for i, geom in enumerate(gdf.geometry):
        row = attributes.iloc[i].to_dict()
        geometry = None
        if geom is not None and not geom.is_empty:
            geometry = geom.__geo_interface__
            coords = _round_coords(geometry["coordinates"], COORDINATE_DECIMALS)
            geometry = {"type": geometry["type"], "coordinates": coords}
            n_vertices += _count_vertices(coords)
        properties = {k: _clean_value(v) for k, v in row.items()}
        features.append(
            {"type": "Feature", "properties": properties, "geometry": geometry}
        )

    collection = {"type": "FeatureCollection", "features": features}
    text = json.dumps(collection, separators=(",", ":"), ensure_ascii=False)
    dst.write_text(text, encoding="utf-8")

    size_in = src.stat().st_size / 1e6
    size_out = dst.stat().st_size / 1e6
    print(
        f"  {src.name}: {len(features)} features, {n_vertices:,} vertices, "
        f"{size_in:.1f} MB -> {size_out:.1f} MB"
    )


def main() -> None:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("-i", "--input-dir", type=Path, default=here)
    parser.add_argument("-o", "--output-dir", type=Path, default=here)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    for name, (tolerance_deg, keep) in LAYERS.items():
        src = args.input_dir / f"{name}.geojson"
        if not src.exists():
            print(f"  skip {name}: {src} not found")
            continue
        optimize_layer(src, args.output_dir / f"{name}.geojson", tolerance_deg, keep)


if __name__ == "__main__":
    main()
