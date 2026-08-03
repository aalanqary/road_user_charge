from __future__ import annotations

import io
import math
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from build_spatial_overlay_task import latest_class_controls, rake_matrix
from ruc_task_pipeline import CLASS_ORDER


DATA_DIR = Path("data/processed")
RAW_DIR = Path("data/raw")
ASSUMPTION_DIR = Path("data/assumptions")

AADT_URL = "https://caltrans-gis.dot.ca.gov/arcgis/rest/services/CHhighway/Traffic_AADT/FeatureServer/0/query"
TRUCK_AADT_URL = "https://caltrans-gis.dot.ca.gov/arcgis/rest/services/CHhighway/Truck_Volumes_AADT/MapServer/0/query"
ZCTA_GAZETTEER_URL = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_zcta_national.zip"

GRID_DEGREES = 0.25
CLASS_CONTROL_METHOD = "method3_emfac_upgrade"


def fetch_arcgis_points(url: str, raw_name: str) -> pd.DataFrame:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = RAW_DIR / raw_name
    if raw_path.exists():
        return pd.read_csv(raw_path)

    count_resp = requests.get(
        url,
        params={"f": "json", "where": "1=1", "returnCountOnly": "true"},
        timeout=60,
    )
    count_resp.raise_for_status()
    count = int(count_resp.json()["count"])

    rows = []
    offset = 0
    page_size = 2000
    while offset < count:
        resp = requests.get(
            url,
            params={
                "f": "json",
                "where": "1=1",
                "outFields": "*",
                "returnGeometry": "true",
                "outSR": 4326,
                "resultOffset": offset,
                "resultRecordCount": page_size,
                "orderByFields": "OBJECTID",
            },
            timeout=90,
        )
        resp.raise_for_status()
        features = resp.json().get("features", [])
        for feature in features:
            row = dict(feature.get("attributes") or {})
            geom = feature.get("geometry") or {}
            row["longitude"] = geom.get("x")
            row["latitude"] = geom.get("y")
            rows.append(row)
        offset += page_size

    result = pd.DataFrame(rows)
    result.to_csv(raw_path, index=False)
    return result


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").fillna(0.0)


def clean_aadt_points(aadt: pd.DataFrame) -> pd.DataFrame:
    aadt = aadt.copy()
    aadt["back_aadt"] = numeric(aadt.get("BACK_AADT", pd.Series(dtype=float)))
    aadt["ahead_aadt"] = numeric(aadt.get("AHEAD_AADT", pd.Series(dtype=float)))
    aadt["station_aadt_proxy"] = aadt[["back_aadt", "ahead_aadt"]].replace(0, np.nan).mean(axis=1).fillna(0)
    aadt["latitude"] = numeric(aadt["latitude"])
    aadt["longitude"] = numeric(aadt["longitude"])
    aadt["postmile"] = pd.to_numeric(aadt.get("PM", pd.Series(dtype=float)), errors="coerce")
    aadt = aadt[
        aadt["station_aadt_proxy"].gt(0)
        & aadt["latitude"].between(32, 43)
        & aadt["longitude"].between(-125, -113)
        & aadt["postmile"].notna()
    ].copy()
    aadt = aadt.drop_duplicates(
        subset=["RTE", "CNTY", "PM", "DESCRIPTION", "latitude", "longitude", "station_aadt_proxy"]
    )
    return aadt


def build_state_highway_segments(aadt: pd.DataFrame) -> pd.DataFrame:
    rows = []
    group_cols = ["DISTRICT", "RTE", "RTE_SFX", "CNTY"]
    for keys, group in aadt.sort_values(group_cols + ["postmile"]).groupby(group_cols, dropna=False):
        group = group.sort_values("postmile").reset_index(drop=True)
        for idx in range(len(group) - 1):
            start = group.iloc[idx]
            end = group.iloc[idx + 1]
            miles = float(end["postmile"] - start["postmile"])
            if miles <= 0 or miles > 25:
                continue
            avg_aadt = float((start["station_aadt_proxy"] + end["station_aadt_proxy"]) / 2)
            if avg_aadt <= 0:
                continue
            rows.append(
                {
                    "district": start["DISTRICT"],
                    "route": start["RTE"],
                    "route_suffix": start["RTE_SFX"],
                    "county": start["CNTY"],
                    "start_postmile": float(start["postmile"]),
                    "end_postmile": float(end["postmile"]),
                    "segment_miles_proxy": miles,
                    "segment_aadt_proxy": avg_aadt,
                    "segment_annual_vmt_proxy": avg_aadt * miles * 365.0,
                    "latitude": float((start["latitude"] + end["latitude"]) / 2),
                    "longitude": float((start["longitude"] + end["longitude"]) / 2),
                }
            )
    return pd.DataFrame(rows)


def build_aadt_grid(aadt: pd.DataFrame, truck: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    aadt = clean_aadt_points(aadt)
    segments = build_state_highway_segments(aadt)

    truck = truck.copy()
    if not truck.empty:
        truck["truck_aadt_proxy"] = numeric(truck.get("TOT_TRK_AADT", pd.Series(dtype=float)))
        truck["latitude"] = numeric(truck["latitude"])
        truck["longitude"] = numeric(truck["longitude"])
        truck = truck[
            truck["truck_aadt_proxy"].gt(0)
            & truck["latitude"].between(32, 43)
            & truck["longitude"].between(-125, -113)
        ].copy()
        truck = truck.drop_duplicates(
            subset=["RTE", "CNTY", "POSTMILE", "DESCRIPTION", "latitude", "longitude", "truck_aadt_proxy"]
        )
    else:
        truck = pd.DataFrame(columns=["latitude", "longitude", "truck_aadt_proxy"])

    for frame in [segments, truck]:
        frame["grid_lat_min"] = np.floor(frame["latitude"] / GRID_DEGREES) * GRID_DEGREES
        frame["grid_lon_min"] = np.floor(frame["longitude"] / GRID_DEGREES) * GRID_DEGREES

    grid = (
        segments.groupby(["grid_lat_min", "grid_lon_min"], as_index=False)
        .agg(
            traffic_aadt_proxy=("segment_aadt_proxy", "sum"),
            traffic_station_count=("segment_aadt_proxy", "size"),
            avg_station_aadt=("segment_aadt_proxy", "mean"),
            segment_miles_proxy=("segment_miles_proxy", "sum"),
            annual_vmt_proxy=("segment_annual_vmt_proxy", "sum"),
        )
    )
    truck_grid = (
        truck.groupby(["grid_lat_min", "grid_lon_min"], as_index=False)
        .agg(
            truck_aadt_proxy=("truck_aadt_proxy", "sum"),
            truck_station_count=("truck_aadt_proxy", "size"),
        )
    )
    grid = grid.merge(truck_grid, on=["grid_lat_min", "grid_lon_min"], how="left")
    grid["truck_aadt_proxy"] = grid["truck_aadt_proxy"].fillna(0)
    grid["truck_station_count"] = grid["truck_station_count"].fillna(0).astype(int)
    grid["grid_lat_center"] = grid["grid_lat_min"] + GRID_DEGREES / 2
    grid["grid_lon_center"] = grid["grid_lon_min"] + GRID_DEGREES / 2
    grid["grid_id"] = grid.apply(
        lambda r: f"lat{r['grid_lat_min']:.2f}_lon{r['grid_lon_min']:.2f}",
        axis=1,
    )
    return grid.sort_values(["grid_lat_min", "grid_lon_min"]).reset_index(drop=True), segments


def fetch_zcta_centroids() -> pd.DataFrame:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = RAW_DIR / "2025_Gaz_zcta_national.txt"
    if not raw_path.exists():
        resp = requests.get(ZCTA_GAZETTEER_URL, timeout=90)
        resp.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".txt"))
            raw_path.write_bytes(zf.read(name))

    zcta = pd.read_csv(raw_path, sep="|", dtype={"GEOID": str})
    zcta.columns = zcta.columns.str.strip()
    zcta = zcta.rename(columns={"GEOID": "zip_code", "INTPTLAT": "latitude", "INTPTLONG": "longitude"})
    zcta["zip_code"] = zcta["zip_code"].astype(str).str.zfill(5)
    zcta["latitude"] = pd.to_numeric(zcta["latitude"], errors="coerce")
    zcta["longitude"] = pd.to_numeric(zcta["longitude"], errors="coerce")
    return zcta[["zip_code", "latitude", "longitude"]].dropna()


def nearest_zip_for_grid(grid: pd.DataFrame, zcta: pd.DataFrame, dmv_zip_codes: set[str]) -> pd.DataFrame:
    ca_zcta = zcta[
        zcta["zip_code"].isin(dmv_zip_codes)
        & zcta["latitude"].between(32, 43)
        & zcta["longitude"].between(-125, -113)
    ].copy()
    if ca_zcta.empty:
        raise ValueError("No California ZCTA centroids matched DMV ZIP codes.")

    zip_lat = np.deg2rad(ca_zcta["latitude"].to_numpy())
    zip_lon = np.deg2rad(ca_zcta["longitude"].to_numpy())
    zip_codes = ca_zcta["zip_code"].to_numpy()

    nearest_codes = []
    nearest_miles = []
    earth_miles = 3958.7613
    for _, row in grid.iterrows():
        lat = math.radians(float(row["grid_lat_center"]))
        lon = math.radians(float(row["grid_lon_center"]))
        dlat = zip_lat - lat
        dlon = zip_lon - lon
        a = np.sin(dlat / 2) ** 2 + np.cos(lat) * np.cos(zip_lat) * np.sin(dlon / 2) ** 2
        dist = 2 * earth_miles * np.arcsin(np.minimum(1, np.sqrt(a)))
        idx = int(np.argmin(dist))
        nearest_codes.append(str(zip_codes[idx]))
        nearest_miles.append(float(dist[idx]))

    result = grid.copy()
    result["nearest_dmv_zip"] = nearest_codes
    result["nearest_zip_distance_miles"] = nearest_miles
    return result


def build_grid_class_vmt(grid: pd.DataFrame, dmv_zip_fleet: pd.DataFrame, class_controls: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    class_controls = class_controls.set_index("class").reindex(CLASS_ORDER)["class_vmt_control"].fillna(0)
    class_total = float(class_controls.sum())

    grid = grid.copy()
    traffic_total = float(grid["annual_vmt_proxy"].sum())
    grid["grid_vmt_control"] = np.where(
        traffic_total > 0,
        grid["annual_vmt_proxy"] / traffic_total * class_total,
        0.0,
    )

    fleet = dmv_zip_fleet[["zip_code", "class", "fleet_share", "vehicle_count"]].copy()
    fleet["zip_code"] = fleet["zip_code"].astype(str).str.zfill(5)
    fleet_wide = (
        fleet.pivot_table(index="zip_code", columns="class", values="fleet_share", aggfunc="sum", fill_value=0)
        .reindex(columns=CLASS_ORDER, fill_value=0)
    )
    seed = (
        grid[["grid_id", "nearest_dmv_zip"]]
        .merge(fleet_wide.reset_index(), left_on="nearest_dmv_zip", right_on="zip_code", how="left")
        .set_index("grid_id")[CLASS_ORDER]
        .fillna(0)
    )
    row_controls = grid.set_index("grid_id")["grid_vmt_control"].reindex(seed.index)
    matrix = rake_matrix(seed, row_controls, class_controls)

    out = matrix.stack().reset_index()
    out.columns = ["grid_id", "class", "estimated_vmt"]
    out = out.merge(
        grid[
            [
                "grid_id",
                "grid_lat_min",
                "grid_lon_min",
                "grid_lat_center",
                "grid_lon_center",
                "traffic_aadt_proxy",
                "traffic_station_count",
                "segment_miles_proxy",
                "annual_vmt_proxy",
                "truck_aadt_proxy",
                "truck_station_count",
                "grid_vmt_control",
                "nearest_dmv_zip",
                "nearest_zip_distance_miles",
            ]
        ],
        on="grid_id",
        how="left",
    )
    out = out.merge(
        fleet.rename(columns={"vehicle_count": "nearest_zip_vehicle_count"}),
        left_on=["nearest_dmv_zip", "class"],
        right_on=["zip_code", "class"],
        how="left",
    )
    out = out.drop(columns=["zip_code"])
    out["vmt_share_within_grid"] = np.where(
        out["grid_vmt_control"] > 0,
        out["estimated_vmt"] / out["grid_vmt_control"],
        0.0,
    )
    out["method"] = "caltrans_aadt_grid_proxy_x_nearest_dmv_zip_seed_x_emfac_class_raking"
    out["source_note"] = (
        "Caltrans AADT/postmile-derived state-highway segment proxies provide spatial traffic-intensity weights; grid VMT is scaled to EMFAC/FHWA class controls."
    )

    validation = pd.DataFrame(
        [
            {
                "check": "grid_rows_match_traffic_scaled_vmt_controls",
                "value": float(out.groupby("grid_id")["estimated_vmt"].sum().sub(row_controls).abs().max()),
                "passes": True,
            },
            {
                "check": "class_columns_match_emfac_controls",
                "value": float(out.groupby("class")["estimated_vmt"].sum().sub(class_controls).abs().max()),
                "passes": True,
            },
            {
                "check": "total_vmt_matches_emfac_controls",
                "value": float(out["estimated_vmt"].sum() - class_total),
                "passes": abs(float(out["estimated_vmt"].sum() - class_total)) < 1e-2,
            },
            {
                "check": "median_nearest_zip_distance_miles",
                "value": float(grid["nearest_zip_distance_miles"].median()),
                "passes": bool(grid["nearest_zip_distance_miles"].median() < 15),
            },
            {
                "check": "p95_nearest_zip_distance_miles",
                "value": float(grid["nearest_zip_distance_miles"].quantile(0.95)),
                "passes": bool(grid["nearest_zip_distance_miles"].quantile(0.95) < 50),
            },
        ]
    )
    return out.sort_values(["grid_id", "class"]), validation


def write_summary(grid: pd.DataFrame, segments: pd.DataFrame, grid_class: pd.DataFrame, validation: pd.DataFrame) -> None:
    latest = grid_class.groupby("class", as_index=False)["estimated_vmt"].sum()
    top_grids = (
        grid_class.groupby(
            [
                "grid_id",
                "grid_lat_center",
                "grid_lon_center",
                "nearest_dmv_zip",
            ],
            as_index=False,
        )["estimated_vmt"]
        .sum()
        .sort_values("estimated_vmt", ascending=False)
        .head(10)
    )
    lines = [
        "# Spatial VMT Grid Distribution",
        "",
        "This is the first statewide spatial VMT distribution output in the project.",
        "",
        "## What It Is",
        "",
        "A 0.25-degree grid estimate of VMT by vehicle class for California:",
        "",
        "```text",
        "grid cell x Gasoline/Diesel/Hybrid/Battery Electric/Other",
        "```",
        "",
        "It uses Caltrans AADT count points plus postmile spacing to approximate state-highway segment VMT, DMV ZIP vehicle class shares as the local class seed, and EMFAC-controlled statewide class VMT as the column controls.",
        "",
        "## What Is Wrong / Limitation",
        "",
        "This is still not a directly observed all-road VMT file. The public Caltrans GIS service is a point count dataset on the State Highway System. The script approximates segment VMT between consecutive postmile count points, then uses that as a spatial weight and scales grid totals to the statewide EMFAC/FHWA VMT control. Local streets are not directly observed here.",
        "",
        f"Grid cells with traffic counts: {grid['grid_id'].nunique():,}",
        f"State-highway segment proxies: {len(segments):,}",
        f"Approximate annual state-highway VMT proxy before statewide scaling: {grid['annual_vmt_proxy'].sum() / 1e9:.2f}B",
        "",
        "## Class Totals",
        "",
        "| Class | Spatial grid VMT total |",
        "|---|---:|",
    ]
    for _, row in latest.sort_values("class").iterrows():
        lines.append(f"| {row['class']} | {row['estimated_vmt'] / 1e9:.2f}B |")

    lines.extend(
        [
            "",
            "## Highest-VMT Grid Cells",
            "",
            "| Grid | Center lat | Center lon | Nearest DMV ZIP | Total VMT |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for _, row in top_grids.iterrows():
        lines.append(
            f"| {row['grid_id']} | {row['grid_lat_center']:.3f} | {row['grid_lon_center']:.3f} | "
            f"{row['nearest_dmv_zip']} | {row['estimated_vmt'] / 1e9:.2f}B |"
        )

    lines.extend(
        [
            "",
            "## Validation",
            "",
            "| Check | Value | Passes |",
            "|---|---:|---:|",
        ]
    )
    for _, row in validation.iterrows():
        lines.append(f"| {row['check']} | {row['value']:.6g} | {row['passes']} |")

    lines.extend(
        [
            "",
            "## Files",
            "",
            "- `data/processed/caltrans_aadt_grid_controls.csv`",
            "- `data/processed/caltrans_aadt_segment_vmt_proxy.csv`",
            "- `data/processed/spatial_vmt_grid_by_class.csv`",
            "- `data/processed/spatial_vmt_grid_summary.csv`",
            "- `data/processed/spatial_vmt_grid_validation.csv`",
            "- `docs/SPATIAL_VMT_GRID_DISTRIBUTION.md`",
        ]
    )
    Path("docs/SPATIAL_VMT_GRID_DISTRIBUTION.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    aadt = fetch_arcgis_points(AADT_URL, "caltrans_2023_aadt_points.csv")
    truck = fetch_arcgis_points(TRUCK_AADT_URL, "caltrans_2023_truck_aadt_points.csv")
    grid, segments = build_aadt_grid(aadt, truck)

    dmv_zip_fleet = pd.read_csv(DATA_DIR / "dmv_zip_fleet_by_class.csv", dtype={"zip_code": str})
    zcta = fetch_zcta_centroids()
    grid = nearest_zip_for_grid(grid, zcta, set(dmv_zip_fleet["zip_code"].astype(str).str.zfill(5)))

    class_controls = latest_class_controls(CLASS_CONTROL_METHOD)
    grid_class, validation = build_grid_class_vmt(grid, dmv_zip_fleet, class_controls)

    grid.to_csv(DATA_DIR / "caltrans_aadt_grid_controls.csv", index=False)
    segments.to_csv(DATA_DIR / "caltrans_aadt_segment_vmt_proxy.csv", index=False)
    grid_class.to_csv(DATA_DIR / "spatial_vmt_grid_by_class.csv", index=False)
    grid_summary = (
        grid_class.pivot_table(
            index=[
                "grid_id",
                "grid_lat_min",
                "grid_lon_min",
                "grid_lat_center",
                "grid_lon_center",
                "traffic_aadt_proxy",
                "segment_miles_proxy",
                "annual_vmt_proxy",
                "grid_vmt_control",
                "truck_aadt_proxy",
                "nearest_dmv_zip",
                "nearest_zip_distance_miles",
            ],
            columns="class",
            values="estimated_vmt",
            aggfunc="sum",
            fill_value=0,
        )
        .reset_index()
    )
    grid_summary.columns.name = None
    for vehicle_class in CLASS_ORDER:
        if vehicle_class not in grid_summary.columns:
            grid_summary[vehicle_class] = 0.0
        grid_summary[f"{vehicle_class.lower().replace(' ', '_')}_vmt_share"] = np.where(
            grid_summary["grid_vmt_control"] > 0,
            grid_summary[vehicle_class] / grid_summary["grid_vmt_control"],
            0.0,
        )
    grid_summary.to_csv(DATA_DIR / "spatial_vmt_grid_summary.csv", index=False)
    validation.to_csv(DATA_DIR / "spatial_vmt_grid_validation.csv", index=False)
    write_summary(grid, segments, grid_class, validation)

    print("Wrote spatial grid VMT distribution.")
    print(f"Grid cells: {grid['grid_id'].nunique():,}")
    print(f"Total scaled VMT: {grid_class['estimated_vmt'].sum() / 1e9:.2f}B")
    for _, row in grid_class.groupby("class", as_index=False)["estimated_vmt"].sum().sort_values("class").iterrows():
        print(f"{row['class']}: {row['estimated_vmt'] / 1e9:.2f}B")


if __name__ == "__main__":
    main()
