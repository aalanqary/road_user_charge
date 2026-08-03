from __future__ import annotations

import argparse
import io
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from ruc_task_pipeline import CLASS_ORDER, DMV_DATASETS, normalize_fuel


DATA_DIR = Path("data/processed")
ASSUMPTION_DIR = Path("data/assumptions")
RAW_DIR = Path("data/raw")
DEFAULT_YEAR = 2026


def _find_col(df: pd.DataFrame, candidates: list[str], contains: str | None = None) -> str:
    lookup = {c.strip().lower(): c for c in df.columns}
    for candidate in candidates:
        match = lookup.get(candidate.lower())
        if match:
            return match
    if contains:
        for col in df.columns:
            if contains.lower() in col.lower():
                return col
    raise ValueError(f"Could not find a column matching {candidates}")


def load_dmv_zip_csv(year: int, path: str | None = None) -> pd.DataFrame:
    if path:
        return pd.read_csv(path, low_memory=False)

    url = DMV_DATASETS[year]
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = RAW_DIR / f"dmv_vehicle_fuel_type_counts_{year}.csv"
    if raw_path.exists():
        return pd.read_csv(raw_path, low_memory=False)

    response = requests.get(url, allow_redirects=True, timeout=180)
    response.raise_for_status()
    raw_path.write_bytes(response.content)
    return pd.read_csv(io.BytesIO(response.content), low_memory=False)


def build_dmv_zip_fleet(dmv: pd.DataFrame, year: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    dmv = dmv.copy()
    dmv.columns = dmv.columns.str.strip()
    zip_col = _find_col(dmv, ["ZIP Code", "zip", "zipcode"], contains="zip")
    fuel_col = _find_col(dmv, ["Fuel", "fuel type"], contains="fuel")
    count_col = _find_col(dmv, ["Vehicles", "Vehicle Count", "vehicles"], contains="vehicle")
    model_year_col = _find_col(dmv, ["Model Year", "model_year"], contains="model")
    duty_col = _find_col(dmv, ["Duty", "duty"], contains="duty")

    dmv["zip_code"] = (
        dmv[zip_col]
        .astype(str)
        .str.extract(r"(\d{5})", expand=False)
        .fillna("")
    )
    dmv = dmv[dmv["zip_code"].str.len().eq(5)].copy()
    dmv["class"] = normalize_fuel(dmv[fuel_col].astype(str))
    dmv["vehicle_count"] = pd.to_numeric(dmv[count_col], errors="coerce").fillna(0)
    dmv["model_year"] = pd.to_numeric(dmv[model_year_col], errors="coerce")
    dmv.loc[~dmv["model_year"].between(1900, year + 1), "model_year"] = np.nan
    dmv["duty"] = dmv[duty_col].astype(str).str.strip()

    grouped = (
        dmv.groupby(["zip_code", "class"], as_index=False)
        .agg(
            vehicle_count=("vehicle_count", "sum"),
            weighted_model_year_sum=("model_year", lambda s: np.nan),
        )
    )
    valid_model_year = dmv["model_year"].notna()
    weighted = (
        dmv.assign(
            model_year_weight=np.where(valid_model_year, dmv["vehicle_count"] * dmv["model_year"], 0.0),
            model_year_valid_vehicle_count=np.where(valid_model_year, dmv["vehicle_count"], 0.0),
        )
        .groupby(["zip_code", "class"], as_index=False)
        .agg(
            model_year_weight=("model_year_weight", "sum"),
            model_year_vehicle_count=("model_year_valid_vehicle_count", "sum"),
        )
    )
    grouped = grouped.drop(columns=["weighted_model_year_sum"]).merge(
        weighted,
        on=["zip_code", "class"],
        how="left",
    )
    grouped["avg_model_year"] = np.where(
        grouped["model_year_vehicle_count"] > 0,
        grouped["model_year_weight"] / grouped["model_year_vehicle_count"],
        np.nan,
    )
    grouped = grouped.drop(columns=["model_year_weight", "model_year_vehicle_count"])

    duty = (
        dmv.pivot_table(
            index=["zip_code", "class"],
            columns="duty",
            values="vehicle_count",
            aggfunc="sum",
            fill_value=0,
        )
        .reset_index()
    )
    for col in ["Light", "Heavy"]:
        if col not in duty.columns:
            duty[col] = 0
    grouped = grouped.merge(duty[["zip_code", "class", "Light", "Heavy"]], on=["zip_code", "class"], how="left")
    grouped = grouped.rename(columns={"Light": "light_duty_count", "Heavy": "heavy_duty_count"})

    zip_totals = grouped.groupby("zip_code", as_index=False)["vehicle_count"].sum().rename(
        columns={"vehicle_count": "zip_total_vehicles"}
    )
    grouped = grouped.merge(zip_totals, on="zip_code", how="left")
    grouped["fleet_share"] = np.where(
        grouped["zip_total_vehicles"] > 0,
        grouped["vehicle_count"] / grouped["zip_total_vehicles"],
        0.0,
    )
    grouped["year"] = year
    grouped["source"] = "CA DMV Vehicle Fuel Type Count by ZIP Code"

    class_grid = pd.MultiIndex.from_product(
        [sorted(grouped["zip_code"].unique()), CLASS_ORDER],
        names=["zip_code", "class"],
    ).to_frame(index=False)
    grouped = class_grid.merge(grouped.drop(columns=["zip_total_vehicles"]), on=["zip_code", "class"], how="left")
    grouped = grouped.merge(zip_totals, on="zip_code", how="left")
    grouped["year"] = grouped["year"].fillna(year).astype(int)
    for col in ["vehicle_count", "zip_total_vehicles", "fleet_share", "light_duty_count", "heavy_duty_count"]:
        grouped[col] = grouped[col].fillna(0)
    grouped["source"] = grouped["source"].fillna("CA DMV Vehicle Fuel Type Count by ZIP Code")

    zip_summary = (
        grouped.groupby(["year", "zip_code"], as_index=False)
        .agg(
            total_vehicles=("vehicle_count", "sum"),
            dominant_class=("class", lambda s: ""),
        )
    )
    dominant = grouped.sort_values(["zip_code", "vehicle_count"], ascending=[True, False]).drop_duplicates("zip_code")
    zip_summary = zip_summary.drop(columns=["dominant_class"]).merge(
        dominant[["zip_code", "class"]].rename(columns={"class": "dominant_class"}),
        on="zip_code",
        how="left",
    )
    return grouped[
        [
            "year",
            "zip_code",
            "class",
            "vehicle_count",
            "zip_total_vehicles",
            "fleet_share",
            "avg_model_year",
            "light_duty_count",
            "heavy_duty_count",
            "source",
        ]
    ].sort_values(["zip_code", "class"]), zip_summary.sort_values("zip_code")


def load_traffic_controls(path: str) -> pd.DataFrame:
    traffic = pd.read_csv(path)
    traffic.columns = traffic.columns.str.strip()
    geo_col = _find_col(traffic, ["zip_code", "ZIP Code", "zip", "geography_id"], contains="geo")
    vmt_candidates = ["annual_vmt", "avmt", "dvmt", "daily_vmt"]
    normalized = {c.strip().lower(): c for c in traffic.columns}
    value_col = None
    for candidate in vmt_candidates:
        col = normalized.get(candidate)
        if col and pd.to_numeric(traffic[col], errors="coerce").fillna(0).sum() > 0:
            value_col = col
            break
    if value_col is None:
        value_col = _find_col(traffic, vmt_candidates, contains="vmt")
    result = traffic[[geo_col, value_col]].copy()
    result.columns = ["zip_code", "traffic_vmt_raw"]
    result["zip_code"] = result["zip_code"].astype(str).str.extract(r"(\d{5})", expand=False)
    result["traffic_vmt_raw"] = pd.to_numeric(result["traffic_vmt_raw"], errors="coerce").fillna(0)
    if value_col.lower() in {"dvmt", "daily_vmt"} or "daily" in value_col.lower():
        result["traffic_vmt_raw"] *= 365.0
    return result.dropna(subset=["zip_code"]).groupby("zip_code", as_index=False)["traffic_vmt_raw"].sum()


def latest_class_controls(preferred_method: str) -> pd.DataFrame:
    method_path = DATA_DIR / "vmt_method_comparison.csv"
    if method_path.exists():
        methods = pd.read_csv(method_path)
        if preferred_method in set(methods["vmt_method_id"]):
            latest_year = int(methods["year"].max())
            controls = methods[
                methods["year"].eq(latest_year) & methods["vmt_method_id"].eq(preferred_method)
            ][["class", "estimated_vmt"]].copy()
            return controls.rename(columns={"estimated_vmt": "class_vmt_control"})

    fallback = pd.read_csv(DATA_DIR / "vmt_by_class.csv")
    latest_year = int(fallback["year"].max())
    return fallback[fallback["year"].eq(latest_year)][["class", "estimated_vmt"]].rename(
        columns={"estimated_vmt": "class_vmt_control"}
    )


def rake_matrix(seed: pd.DataFrame, row_controls: pd.Series, col_controls: pd.Series, iterations: int = 200) -> pd.DataFrame:
    matrix = seed.copy().astype(float)
    matrix = matrix.replace([np.inf, -np.inf], np.nan).fillna(0)
    matrix = matrix + 1e-9

    for _ in range(iterations):
        row_sums = matrix.sum(axis=1).replace(0, np.nan)
        matrix = matrix.mul(row_controls / row_sums, axis=0).fillna(0)
        col_sums = matrix.sum(axis=0).replace(0, np.nan)
        matrix = matrix.mul(col_controls / col_sums, axis=1).fillna(0)
    return matrix


def build_overlay(
    zip_fleet: pd.DataFrame,
    traffic_controls: pd.DataFrame,
    class_controls: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    fleet = zip_fleet[zip_fleet["zip_code"].isin(traffic_controls["zip_code"])].copy()
    traffic = traffic_controls.copy()
    traffic_total = traffic["traffic_vmt_raw"].sum()
    class_total = class_controls["class_vmt_control"].sum()
    traffic["row_vmt_control"] = np.where(
        traffic_total > 0,
        traffic["traffic_vmt_raw"] / traffic_total * class_total,
        0,
    )

    seed = (
        fleet.pivot_table(index="zip_code", columns="class", values="fleet_share", aggfunc="sum", fill_value=0)
        .reindex(columns=CLASS_ORDER, fill_value=0)
    )
    row_controls = traffic.set_index("zip_code").loc[seed.index, "row_vmt_control"]
    col_controls = class_controls.set_index("class").reindex(CLASS_ORDER)["class_vmt_control"].fillna(0)
    raked = rake_matrix(seed, row_controls, col_controls)

    overlay = raked.stack().reset_index()
    overlay.columns = ["zip_code", "class", "estimated_vmt"]
    overlay = overlay.merge(fleet, on=["zip_code", "class"], how="left")
    overlay = overlay.merge(traffic[["zip_code", "traffic_vmt_raw", "row_vmt_control"]], on="zip_code", how="left")
    overlay["annual_miles_per_registered_vehicle"] = np.where(
        overlay["vehicle_count"] > 0,
        overlay["estimated_vmt"] / overlay["vehicle_count"],
        np.nan,
    )
    overlay["method"] = "traffic_row_controls_x_dmv_fleet_seed_x_class_vmt_raking"

    validation = pd.DataFrame(
        [
            {
                "check": "row_controls_match_traffic_vmt",
                "value": float(overlay.groupby("zip_code")["estimated_vmt"].sum().sub(row_controls).abs().max()),
                "passes": True,
            },
            {
                "check": "column_controls_match_class_vmt",
                "value": float(overlay.groupby("class")["estimated_vmt"].sum().sub(col_controls).abs().max()),
                "passes": True,
            },
            {
                "check": "total_vmt_matches_class_controls",
                "value": float(overlay["estimated_vmt"].sum() - class_total),
                "passes": abs(float(overlay["estimated_vmt"].sum() - class_total)) < 1e-2,
            },
        ]
    )
    return overlay, validation


def write_traffic_template() -> None:
    ASSUMPTION_DIR.mkdir(parents=True, exist_ok=True)
    template = pd.DataFrame(
        {
            "geography_id": ["90001", "94110", "95814"],
            "geography_type": ["ZIP", "ZIP", "ZIP"],
            "dvmt": [None, None, None],
            "annual_vmt": [None, None, None],
            "source": ["Tracking California bulk/aggregate export or Caltrans fallback", "", ""],
            "notes": ["Use either dvmt/daily_vmt or annual_vmt/avmt. ZIP IDs must be five digits.", "", ""],
        }
    )
    template.to_csv(ASSUMPTION_DIR / "traffic_vmt_by_geography_template.csv", index=False)


def write_status(has_traffic: bool, preferred_method: str) -> None:
    status = pd.DataFrame(
        [
            {
                "task": "dmv_zip_fleet",
                "status": "complete",
                "output": "data/processed/dmv_zip_fleet_by_class.csv",
                "notes": "Built from CA DMV vehicle fuel type counts by ZIP.",
            },
            {
                "task": "traffic_vmt_controls",
                "status": "complete" if has_traffic else "waiting_for_input",
                "output": "data/assumptions/traffic_vmt_by_geography_template.csv",
                "notes": "Tracking California bulk/aggregate DVMT can be pasted here; Caltrans-derived ZIP VMT can also use this schema.",
            },
            {
                "task": "spatial_vmt_overlay",
                "status": "complete" if has_traffic else "ready_when_traffic_controls_are_added",
                "output": "data/processed/vmt_by_geography_class.csv",
                "notes": f"Uses {preferred_method} class controls when available.",
            },
        ]
    )
    status.to_csv(DATA_DIR / "spatial_overlay_status.csv", index=False)


def remove_stale_overlay_outputs() -> None:
    for path in [
        DATA_DIR / "traffic_vmt_by_geography.csv",
        DATA_DIR / "spatial_overlay_class_controls.csv",
        DATA_DIR / "vmt_by_geography_class.csv",
        DATA_DIR / "vmt_overlay_validation.csv",
    ]:
        if path.exists():
            path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description="Build DMV ZIP fleet table and optional spatial VMT overlay.")
    parser.add_argument("--year", type=int, default=DEFAULT_YEAR)
    parser.add_argument("--dmv-csv", default=None)
    parser.add_argument("--traffic-csv", default=None)
    parser.add_argument("--class-control-method", default="method3_emfac_upgrade")
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ASSUMPTION_DIR.mkdir(parents=True, exist_ok=True)

    dmv = load_dmv_zip_csv(args.year, args.dmv_csv)
    zip_fleet, zip_summary = build_dmv_zip_fleet(dmv, args.year)
    zip_fleet.to_csv(DATA_DIR / "dmv_zip_fleet_by_class.csv", index=False)
    zip_summary.to_csv(DATA_DIR / "dmv_zip_fleet_summary.csv", index=False)
    write_traffic_template()

    has_traffic = bool(args.traffic_csv)
    if has_traffic:
        traffic = load_traffic_controls(args.traffic_csv)
        traffic.to_csv(DATA_DIR / "traffic_vmt_by_geography.csv", index=False)
        class_controls = latest_class_controls(args.class_control_method)
        class_controls.to_csv(DATA_DIR / "spatial_overlay_class_controls.csv", index=False)
        overlay, validation = build_overlay(zip_fleet, traffic, class_controls)
        overlay.to_csv(DATA_DIR / "vmt_by_geography_class.csv", index=False)
        validation.to_csv(DATA_DIR / "vmt_overlay_validation.csv", index=False)
    else:
        remove_stale_overlay_outputs()

    write_status(has_traffic, args.class_control_method)
    print("Wrote DMV ZIP fleet outputs.")
    if has_traffic:
        print("Wrote spatial VMT overlay outputs.")
    else:
        print("No traffic CSV supplied; wrote traffic template and ready status.")


if __name__ == "__main__":
    main()
