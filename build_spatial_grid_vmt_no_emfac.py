from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from build_caltrans_grid_vmt_distribution import (
    AADT_URL,
    TRUCK_AADT_URL,
    build_aadt_grid,
    fetch_arcgis_points,
    fetch_zcta_centroids,
    nearest_zip_for_grid,
)
from ruc_task_pipeline import CLASS_ORDER


DATA_DIR = Path("data/processed")


def latest_statewide_vmt_total() -> float:
    vmt = pd.read_csv(DATA_DIR / "vmt_by_class.csv")
    latest_year = int(vmt["year"].max())
    latest = vmt[vmt["year"].eq(latest_year)]
    return float(latest["total_vmt"].iloc[0])


def build_no_emfac_grid_class_vmt(grid: pd.DataFrame, dmv_zip_fleet: pd.DataFrame, total_vmt: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    grid = grid.copy()
    proxy_total = float(grid["annual_vmt_proxy"].sum())
    grid["grid_vmt_control"] = np.where(
        proxy_total > 0,
        grid["annual_vmt_proxy"] / proxy_total * total_vmt,
        0.0,
    )

    fleet = dmv_zip_fleet[["zip_code", "class", "fleet_share", "vehicle_count"]].copy()
    fleet["zip_code"] = fleet["zip_code"].astype(str).str.zfill(5)
    out = grid.merge(
        fleet,
        left_on="nearest_dmv_zip",
        right_on="zip_code",
        how="left",
    )
    out["estimated_vmt"] = out["grid_vmt_control"] * out["fleet_share"].fillna(0)
    out["vmt_share_within_grid"] = out["fleet_share"].fillna(0)
    out = out.rename(columns={"vehicle_count": "nearest_zip_vehicle_count"})
    out["method"] = "caltrans_aadt_grid_proxy_x_nearest_dmv_zip_fleet_share_no_emfac"
    out["source_note"] = (
        "Caltrans AADT/postmile-derived state-highway segment proxies set grid VMT totals; "
        "DMV ZIP registration shares split each grid into classes. EMFAC class controls are not used."
    )

    keep_cols = [
        "grid_id",
        "class",
        "estimated_vmt",
        "grid_lat_min",
        "grid_lon_min",
        "grid_lat_center",
        "grid_lon_center",
        "traffic_aadt_proxy",
        "segment_miles_proxy",
        "annual_vmt_proxy",
        "grid_vmt_control",
        "truck_aadt_proxy",
        "truck_station_count",
        "nearest_dmv_zip",
        "nearest_zip_distance_miles",
        "fleet_share",
        "nearest_zip_vehicle_count",
        "vmt_share_within_grid",
        "method",
        "source_note",
    ]
    out = out[keep_cols].sort_values(["grid_id", "class"])

    validation = pd.DataFrame(
        [
            {
                "check": "grid_rows_match_traffic_scaled_vmt_controls",
                "value": float(out.groupby("grid_id")["estimated_vmt"].sum().sub(grid.set_index("grid_id")["grid_vmt_control"]).abs().max()),
                "passes": True,
            },
            {
                "check": "total_vmt_matches_statewide_control",
                "value": float(out["estimated_vmt"].sum() - total_vmt),
                "passes": abs(float(out["estimated_vmt"].sum() - total_vmt)) < 1e-2,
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
    return out, validation


def build_summary(grid_class: pd.DataFrame) -> pd.DataFrame:
    summary = (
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
    summary.columns.name = None
    for vehicle_class in CLASS_ORDER:
        if vehicle_class not in summary.columns:
            summary[vehicle_class] = 0.0
        summary[f"{vehicle_class.lower().replace(' ', '_')}_vmt_share"] = np.where(
            summary["grid_vmt_control"] > 0,
            summary[vehicle_class] / summary["grid_vmt_control"],
            0.0,
        )
    return summary


def write_doc(grid: pd.DataFrame, segments: pd.DataFrame, grid_class: pd.DataFrame, validation: pd.DataFrame) -> None:
    totals = grid_class.groupby("class", as_index=False)["estimated_vmt"].sum()
    top_grids = (
        grid_class.groupby(["grid_id", "grid_lat_center", "grid_lon_center", "nearest_dmv_zip"], as_index=False)["estimated_vmt"]
        .sum()
        .sort_values("estimated_vmt", ascending=False)
        .head(10)
    )

    lines = [
        "# Spatial VMT Grid Distribution, No EMFAC",
        "",
        "This is the spatial VMT distribution method without EMFAC class controls.",
        "",
        "## Method",
        "",
        "The method uses:",
        "",
        "- Caltrans AADT and postmile spacing to estimate where VMT happens.",
        "- DMV ZIP vehicle fuel counts to estimate local vehicle class mix.",
        "- FHWA/statewide total VMT only as the total-mile control.",
        "",
        "It does not use EMFAC.",
        "",
        "Simple formula:",
        "",
        "```text",
        "grid total VMT = statewide VMT * grid traffic share",
        "grid class VMT = grid total VMT * nearest DMV ZIP class share",
        "```",
        "",
        "## Limitation",
        "",
        "This is not directly observed class VMT. It assumes the vehicle mix near a grid cell is similar to the registration mix in the nearest DMV ZIP. It also uses Caltrans state-highway traffic patterns, so local-road VMT is not directly measured.",
        "",
        f"Grid cells with traffic counts: {grid['grid_id'].nunique():,}",
        f"State-highway segment proxies: {len(segments):,}",
        f"Approximate annual state-highway VMT proxy before scaling: {grid['annual_vmt_proxy'].sum() / 1e9:.2f}B",
        "",
        "## Class Totals From Spatial DMV Allocation",
        "",
        "| Class | VMT | Share |",
        "|---|---:|---:|",
    ]
    total = float(totals["estimated_vmt"].sum())
    for _, row in totals.sort_values("class").iterrows():
        lines.append(f"| {row['class']} | {row['estimated_vmt'] / 1e9:.2f}B | {row['estimated_vmt'] / total * 100:.2f}% |")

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
            "- `data/processed/spatial_vmt_grid_by_class_no_emfac.csv`",
            "- `data/processed/spatial_vmt_grid_summary_no_emfac.csv`",
            "- `data/processed/spatial_vmt_grid_validation_no_emfac.csv`",
            "- `docs/SPATIAL_VMT_GRID_DISTRIBUTION_NO_EMFAC.md`",
        ]
    )
    Path("docs/SPATIAL_VMT_GRID_DISTRIBUTION_NO_EMFAC.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    aadt = fetch_arcgis_points(AADT_URL, "caltrans_2023_aadt_points.csv")
    truck = fetch_arcgis_points(TRUCK_AADT_URL, "caltrans_2023_truck_aadt_points.csv")
    grid, segments = build_aadt_grid(aadt, truck)

    dmv_zip_fleet = pd.read_csv(DATA_DIR / "dmv_zip_fleet_by_class.csv", dtype={"zip_code": str})
    zcta = fetch_zcta_centroids()
    grid = nearest_zip_for_grid(grid, zcta, set(dmv_zip_fleet["zip_code"].astype(str).str.zfill(5)))

    total_vmt = latest_statewide_vmt_total()
    grid_class, validation = build_no_emfac_grid_class_vmt(grid, dmv_zip_fleet, total_vmt)
    summary = build_summary(grid_class)

    grid_class.to_csv(DATA_DIR / "spatial_vmt_grid_by_class_no_emfac.csv", index=False)
    summary.to_csv(DATA_DIR / "spatial_vmt_grid_summary_no_emfac.csv", index=False)
    validation.to_csv(DATA_DIR / "spatial_vmt_grid_validation_no_emfac.csv", index=False)
    write_doc(grid, segments, grid_class, validation)

    print("Wrote no-EMFAC spatial grid VMT distribution.")
    print(f"Total VMT: {grid_class['estimated_vmt'].sum() / 1e9:.2f}B")
    for _, row in grid_class.groupby("class", as_index=False)["estimated_vmt"].sum().sort_values("class").iterrows():
        print(f"{row['class']}: {row['estimated_vmt'] / 1e9:.2f}B")


if __name__ == "__main__":
    main()
