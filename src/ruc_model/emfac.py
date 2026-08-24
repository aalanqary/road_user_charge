from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .constants import CLASS_ORDER, EV_CLASS


EMFAC_DEFAULT_CANDIDATES = [
    Path("data/raw/emfac_vmt_export.csv"),
    Path("data/raw/emfac_vmt_export_by_fuel.csv"),
]


def normalize_emfac_class(value: object) -> str:
    value_lower = str(value).strip().lower()
    if value_lower in {"bev", "battery electric", "electricity", "electric", "ev"}:
        return EV_CLASS
    if value_lower in {"phev", "plug-in hybrid", "plug in hybrid", "hybrid", "hybrid gasoline"}:
        return "Hybrid"
    if "diesel" in value_lower:
        return "Diesel"
    if "natural gas" in value_lower or "fuel cell" in value_lower or "hydrogen" in value_lower:
        return "Other"
    if "gas" in value_lower or "ice" in value_lower:
        return "Gasoline"
    return "Other"


def _normalized_col_lookup(df: pd.DataFrame) -> dict[str, str]:
    return {c.lower().strip(): c for c in df.columns}


def _find_column(normalized_cols: dict[str, str], candidates: list[str]) -> str | None:
    for candidate in candidates:
        match = normalized_cols.get(candidate)
        if match:
            return match
    return None


def _infer_emfac_vmt_unit(vmt_unit: str, vmt_col: str) -> str:
    if vmt_unit != "auto":
        return vmt_unit
    lowered = vmt_col.lower()
    if "day" in lowered or "/day" in lowered or "daily" in lowered:
        return "day"
    return "year"


def _complete_year_class_grid(df: pd.DataFrame, value_col: str) -> pd.DataFrame:
    if df.empty:
        return df
    grid = pd.MultiIndex.from_product(
        [sorted(df["year"].dropna().astype(int).unique()), CLASS_ORDER],
        names=["year", "class"],
    ).to_frame(index=False)
    result = grid.merge(df, on=["year", "class"], how="left")
    result[value_col] = result[value_col].fillna(0.0)
    return result


def load_emfac_inventory_vmt(
    path: str | Path,
    years: list[int] | None = None,
    vmt_unit: str = "auto",
) -> pd.DataFrame:
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"EMFAC VMT CSV not found: {csv_path}")

    df = pd.read_csv(csv_path)
    normalized_cols = _normalized_col_lookup(df)
    year_col = _find_column(normalized_cols, ["year", "calendar year", "calendar_year"])
    class_col = _find_column(
        normalized_cols,
        ["fuel", "fuel type", "fuel_type", "class", "vehicle class", "vehicle category"],
    )
    vmt_col = _find_column(
        normalized_cols,
        [
            "total vmt",
            "total vehicle miles traveled",
            "vmt",
            "vehicle miles traveled",
            "cvmt",
            "evmt",
        ],
    )
    if not (year_col and class_col and vmt_col):
        raise ValueError(
            "EMFAC CSV must include year, fuel/class, and a VMT activity column "
            "(Total VMT, VMT, CVMT, or EVMT)."
        )

    result = df[[year_col, class_col, vmt_col]].copy()
    result.columns = ["year", "emfac_class", "emfac_vmt_raw"]
    result["year"] = pd.to_numeric(result["year"], errors="coerce")
    result = result.dropna(subset=["year"])
    result["year"] = result["year"].astype(int)
    if years is not None:
        result = result[result["year"].isin(years)]

    result["class"] = result["emfac_class"].map(normalize_emfac_class)
    result["emfac_vmt_raw"] = pd.to_numeric(result["emfac_vmt_raw"], errors="coerce").fillna(0.0)
    inferred_unit = _infer_emfac_vmt_unit(vmt_unit, vmt_col)
    if inferred_unit == "day":
        result["emfac_vmt_raw"] *= 365.0
    elif inferred_unit != "year":
        raise ValueError("EMFAC VMT unit must be one of: auto, day, year")

    result = result.groupby(["year", "class"], as_index=False)["emfac_vmt_raw"].sum()
    result = _complete_year_class_grid(result, "emfac_vmt_raw")
    result["emfac_vmt_total"] = result.groupby("year")["emfac_vmt_raw"].transform("sum")
    result["emfac_vmt_share"] = np.where(
        result["emfac_vmt_total"] > 0,
        result["emfac_vmt_raw"] / result["emfac_vmt_total"],
        0.0,
    )
    result["emfac_source"] = f"CARB EMFAC emissions inventory export: {csv_path}"
    result["method"] = f"emfac_inventory_{inferred_unit}"
    return result


def find_default_emfac_inventory_path() -> Path | None:
    for candidate in EMFAC_DEFAULT_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def apply_emfac_inventory_distribution(
    vmt: pd.DataFrame,
    fleet: pd.DataFrame,
    emfac: pd.DataFrame,
) -> pd.DataFrame:
    if emfac.empty:
        return vmt

    total_controls = (
        vmt.groupby("year", as_index=False)["total_vmt"]
        .first()
        .rename(columns={"total_vmt": "fhwa_total_vmt"})
    )
    result = emfac.merge(total_controls, on="year", how="left")
    result["total_vmt"] = result["fhwa_total_vmt"].fillna(result["emfac_vmt_total"])
    result["estimated_vmt"] = result["emfac_vmt_share"] * result["total_vmt"]

    fleet_cols = ["year", "class", "vehicle_count", "vehicle_share"]
    result = result.merge(fleet[fleet_cols], on=["year", "class"], how="left")
    result["vehicle_count"] = result["vehicle_count"].fillna(0.0)
    result["vehicle_share"] = result["vehicle_share"].fillna(0.0)
    result["annual_miles_per_vehicle"] = np.where(
        result["vehicle_count"] > 0,
        result["estimated_vmt"] / result["vehicle_count"],
        0.0,
    )
    result["vmt_scale_factor"] = np.where(
        result["emfac_vmt_total"] > 0,
        result["total_vmt"] / result["emfac_vmt_total"],
        0.0,
    )
    result["projection_note"] = (
        "CARB EMFAC inventory class VMT shares are the main distribution model; "
        "shares are scaled to the statewide VMT control when available."
    )
    return result[
        [
            "year",
            "class",
            "vehicle_count",
            "vehicle_share",
            "estimated_vmt",
            "annual_miles_per_vehicle",
            "method",
            "vmt_scale_factor",
            "total_vmt",
            "emfac_vmt_raw",
            "emfac_vmt_share",
            "emfac_source",
            "projection_note",
        ]
    ].sort_values(["year", "class"])
