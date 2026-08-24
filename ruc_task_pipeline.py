# -*- coding: utf-8 -*-
"""
Task-sheet data pipeline for California RUC revenue analysis.

Outputs the data products needed for:
1. all-ICE baseline revenue,
2. actual modeled gas-tax revenue,
3. revenue loss due to electrification,
4. uniform vs EV-only RUC rates needed to close the gap.

VMT by class is handled with a transparent hierarchy:
1. optional EMFAC-style CSV supplied by the user,
2. optional annual-mile multipliers supplied by the user,
3. vehicle-share fallback, scaled to FHWA statewide VMT.
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from src.ruc_model.emfac import find_default_emfac_inventory_path


OUT_DIR = Path("data/processed")
ASSUMPTION_DIR = Path("data/assumptions")
CLASS_ORDER = ["Gasoline", "Diesel", "Hybrid", "Battery Electric", "Other"]
GAS_TAX_CLASSES = {"Gasoline", "Hybrid", "Other"}
EV_CLASS = "Battery Electric"

DMV_DATASETS = {
    2026: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/b459d957-5d94-4b10-999d-770419870364/download/vehicle-fuel-type-counts-2025.csv",
    2025: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/66b0121e-5eab-4fcf-aa0d-2b1dfb5510ab/download/vehicle-fuel-type-counts-2024.csv",
    2024: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/d599c3d3-87af-4e8c-8694-9c01f49e3d93/download/vehicle-fuel-type-count-by-zip-code-20231.csv",
    2023: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/9aa5b4c5-252c-4d68-b1be-ffe19a2f1d26/download/vehicle-fuel-type-count-by-zip-code-2022.csv",
    2022: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/1856386b-a196-4e7c-be81-44174e29ad50/download/vehicle-fuel-type-count-by-zip-code-2022.csv",
    2021: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/888bbb6c-09b4-469c-82e6-1b2a47439736/download/vehicle-fuel-type-count-by-zip-code-2021.csv",
    2020: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/4254a06d-9937-4083-9441-65597dd267e8/download/vehicle-count-as-of-1-1-2020.csv",
}

EPA_URL = "https://www.fueleconomy.gov/feg/epadata/vehicles.csv"
DATAHUB_URL = (
    "https://datahub.transportation.gov/resource/nps9-3pm2.json"
    "?state=California&$select=year,sum(vmt)%20AS%20total_vmt"
    "&$group=year&$order=year&$limit=500"
)

GAS_FY_RATES = {2019:0.473, 2020:0.505, 2021:0.511, 2022:0.539, 2023:0.579, 2024:0.596, 2025:0.612, 2026:0.628}
DIESEL_FY_RATES = {2019:0.360, 2020:0.383, 2021:0.389, 2022:0.410, 2023:0.441, 2024:0.454, 2025:0.466, 2026:0.478}
FEDERAL_GAS_TAX = 0.184
FEDERAL_DIESEL_TAX = 0.244


def cal_year_avg(fy_rates: dict[int, float], cal_year: int) -> float:
    return (fy_rates[cal_year - 1] + fy_rates[cal_year]) / 2


def epa_fuel_category(row: pd.Series) -> str:
    atv = str(row.get("atvType", "")).strip().lower()
    ft1 = str(row.get("fuelType1", "")).strip().lower()
    if atv == "ev":
        return "Battery Electric"
    if atv in {"plug-in hybrid", "hybrid"}:
        return "Hybrid"
    if "diesel" in ft1 or atv == "diesel":
        return "Diesel"
    if "gasoline" in ft1:
        return "Gasoline"
    return "Other"


def normalize_fuel(series: pd.Series) -> pd.Series:
    mapping = {
        "gasoline": "Gasoline",
        "diesel and diesel hybrid": "Diesel",
        "diesel": "Diesel",
        "battery electric": "Battery Electric",
        "plug-in hybrid": "Hybrid",
        "plug in hybrid": "Hybrid",
        "hybrid gasoline": "Hybrid",
    }
    return series.str.strip().str.lower().map(mapping).fillna("Other")


SOURCE_REGISTRY = [
    {
        "dataset": "FHWA statewide VMT",
        "source_url": DATAHUB_URL,
        "geography": "California statewide",
        "use_case": "Control total for annual VMT.",
        "notes": "Observed values are used when available; missing target years are linearly extrapolated.",
    },
    {
        "dataset": "CA DMV vehicle fuel type counts",
        "source_url": "Multiple data.ca.gov CSV resources listed in revenue_decomposed.py",
        "geography": "California statewide after aggregation",
        "use_case": "Vehicle counts N_k by fuel class.",
        "notes": "Raw files vary by year; fuel labels are normalized into five first-pass classes.",
    },
    {
        "dataset": "EPA fuel economy vehicles.csv",
        "source_url": EPA_URL,
        "geography": "Vehicle model database",
        "use_case": "Fuel efficiency g_k by class.",
        "notes": "BEV gasoline gallons per mile is set to zero for gas-tax accounting.",
    },
    {
        "dataset": "CDTFA gasoline tax data",
        "source_url": "https://cdtfa.ca.gov/dataportal/api/odata/Gasoline_Tax_Data",
        "geography": "California statewide",
        "use_case": "Observed gasoline-tax revenue validation.",
        "notes": "Fiscal-year gasoline revenue from CDTFA OData endpoint.",
    },
    {
        "dataset": "Optional EMFAC VMT by class",
        "source_url": "https://emfac.arb.ca.gov/",
        "geography": "Statewide or county, depending on export",
        "use_case": "Preferred source for class-specific VMT V_k.",
        "notes": "Pass an export with year, fuel/class, and VMT columns using --emfac-vmt-csv. Prefer annual statewide VMT by fuel.",
    },
    {
        "dataset": "VMT sensitivity assumptions",
        "source_url": "data/assumptions/vmt_multipliers_template.csv",
        "geography": "California statewide after FHWA scaling",
        "use_case": "Stress-test how class-mileage assumptions affect revenue-gap and RUC estimates while EMFAC/NHTS is pending.",
        "notes": "These are assumption scenarios, not observed data. Use for sensitivity only.",
    },
]


DEFAULT_VMT_SCENARIOS = [
    {
        "scenario": "equal_miles_fallback",
        "description": "Current fallback: all classes have equal annual miles per vehicle before FHWA scaling.",
        "multipliers": {"Gasoline": 1.00, "Diesel": 1.00, "Hybrid": 1.00, "Battery Electric": 1.00, "Other": 1.00},
    },
    {
        "scenario": "ev_lower_mileage",
        "description": "Sensitivity only: BEVs drive fewer miles than average; hybrids slightly above average.",
        "multipliers": {"Gasoline": 1.00, "Diesel": 1.05, "Hybrid": 1.05, "Battery Electric": 0.80, "Other": 1.00},
    },
    {
        "scenario": "ev_higher_mileage",
        "description": "Sensitivity only: BEVs and hybrids drive more miles than average.",
        "multipliers": {"Gasoline": 1.00, "Diesel": 1.05, "Hybrid": 1.10, "Battery Electric": 1.20, "Other": 1.00},
    },
    {
        "scenario": "diesel_high_mileage",
        "description": "Sensitivity only: diesel vehicles have higher mileage intensity.",
        "multipliers": {"Gasoline": 1.00, "Diesel": 1.50, "Hybrid": 1.00, "Battery Electric": 1.00, "Other": 1.00},
    },
    {
        "scenario": "clean_vehicle_high_use",
        "description": "Sensitivity only: BEVs and hybrids are used more intensively than gasoline vehicles.",
        "multipliers": {"Gasoline": 0.98, "Diesel": 1.05, "Hybrid": 1.15, "Battery Electric": 1.25, "Other": 1.00},
    },
]


def ensure_out_dir() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ASSUMPTION_DIR.mkdir(parents=True, exist_ok=True)


def fetch_statewide_vmt(years: list[int]) -> pd.DataFrame:
    resp = requests.get(DATAHUB_URL, timeout=60)
    resp.raise_for_status()
    df = pd.DataFrame(resp.json())
    df["year"] = df["year"].astype(int)
    df["total_vmt"] = pd.to_numeric(df["total_vmt"])
    observed = df[df["year"].isin(years)][["year", "total_vmt"]].copy()
    observed["source"] = "observed_fhwa"

    missing_years = sorted(set(years) - set(observed["year"]))
    if missing_years:
        fit_base = df[df["year"].between(min(years) - 5, max(observed["year"].max(), min(years)))].copy()
        fit_base = fit_base.sort_values("year").tail(min(5, len(fit_base)))
        slope, intercept = np.polyfit(fit_base["year"], fit_base["total_vmt"], 1)
        extrapolated = pd.DataFrame(
            {
                "year": missing_years,
                "total_vmt": [slope * y + intercept for y in missing_years],
                "source": "linear_extrapolated_fhwa",
            }
        )
        observed = pd.concat([observed, extrapolated], ignore_index=True)

    return observed.sort_values("year").reset_index(drop=True)


def fetch_fleet_by_class(years: list[int]) -> pd.DataFrame:
    rows = []
    for year in years:
        url = DMV_DATASETS.get(year)
        if not url:
            continue

        resp = requests.get(url, allow_redirects=True, timeout=120)
        resp.raise_for_status()
        df = pd.read_csv(io.BytesIO(resp.content), low_memory=False)
        df.columns = df.columns.str.strip()

        fuel_col = next(c for c in df.columns if "fuel" in c.lower())
        count_col = next(
            (c for c in df.columns if "vehicle" in c.lower() and "count" in c.lower()),
            df.select_dtypes("number").columns[-1],
        )

        df["class"] = normalize_fuel(df[fuel_col])
        df["vehicle_count"] = pd.to_numeric(df[count_col], errors="coerce").fillna(0)
        grouped = df.groupby("class", as_index=False)["vehicle_count"].sum()
        total = grouped["vehicle_count"].sum()

        for _, row in grouped.iterrows():
            rows.append(
                {
                    "year": year,
                    "class": row["class"],
                    "vehicle_count": row["vehicle_count"],
                    "vehicle_share": row["vehicle_count"] / total if total else 0,
                    "source": "ca_dmv_fuel_type_counts",
                }
            )

    result = pd.DataFrame(rows)
    return _complete_year_class_grid(result, value_cols=["vehicle_count", "vehicle_share"])


def _complete_year_class_grid(df: pd.DataFrame, value_cols: list[str]) -> pd.DataFrame:
    if df.empty:
        return df
    grid = pd.MultiIndex.from_product(
        [sorted(df["year"].unique()), CLASS_ORDER],
        names=["year", "class"],
    ).to_frame(index=False)
    merged = grid.merge(df, on=["year", "class"], how="left")
    for col in value_cols:
        merged[col] = merged[col].fillna(0)
    if "source" in merged:
        merged["source"] = merged["source"].fillna("class_absent_in_source")
    return merged


def build_tax_rates(years: list[int]) -> pd.DataFrame:
    rows = []
    for year in years:
        state_gas = cal_year_avg(GAS_FY_RATES, year)
        state_diesel = cal_year_avg(DIESEL_FY_RATES, year)
        rows.append(
            {
                "year": year,
                "state_gas_tax_per_gal": state_gas,
                "federal_gas_tax_per_gal": FEDERAL_GAS_TAX,
                "combined_gas_tax_per_gal": state_gas + FEDERAL_GAS_TAX,
                "state_diesel_tax_per_gal": state_diesel,
                "federal_diesel_tax_per_gal": FEDERAL_DIESEL_TAX,
                "combined_diesel_tax_per_gal": state_diesel + FEDERAL_DIESEL_TAX,
                "source": "CDTFA fiscal-year rates averaged to calendar year; federal statutory rates",
            }
        )
    return pd.DataFrame(rows)


def fetch_efficiency_by_class() -> pd.DataFrame:
    resp = requests.get(EPA_URL, allow_redirects=True, timeout=180)
    resp.raise_for_status()
    epa = pd.read_csv(io.BytesIO(resp.content), low_memory=False)
    epa.columns = epa.columns.str.strip()
    epa["class"] = epa.apply(epa_fuel_category, axis=1)

    epa["mpg_or_mpge"] = pd.to_numeric(epa["comb08"], errors="coerce")
    phev_mask = (epa["class"] == "Hybrid") & epa["atvType"].astype(str).str.lower().eq("plug-in hybrid")
    epa.loc[phev_mask, "mpg_or_mpge"] = pd.to_numeric(
        epa.loc[phev_mask, "combA08"], errors="coerce"
    ).where(lambda s: s > 0, epa.loc[phev_mask, "mpg_or_mpge"])

    epa = epa[epa["mpg_or_mpge"] > 0]
    result = epa.groupby("class", as_index=False)["mpg_or_mpge"].mean()
    result = pd.DataFrame({"class": CLASS_ORDER}).merge(result, on="class", how="left")
    gasoline_mpg = float(result.loc[result["class"] == "Gasoline", "mpg_or_mpge"].iloc[0])
    result["mpg_or_mpge"] = result["mpg_or_mpge"].fillna(gasoline_mpg)
    result["gasoline_gallons_per_mile"] = np.where(
        result["class"].eq(EV_CLASS),
        0.0,
        1.0 / result["mpg_or_mpge"],
    )
    result["source"] = "epa_fueleconomy_vehicles_csv"
    result.loc[result["class"].eq(EV_CLASS), "notes"] = "Gas-tax gallons per mile set to zero for BEVs."
    result["notes"] = result["notes"].fillna("")
    return result


def normalize_class_name(value: str) -> str:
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


def _emfac_vmt_value(row: pd.Series, vmt_cols: dict[str, str]) -> float:
    if vmt_cols.get("total"):
        return pd.to_numeric(row[vmt_cols["total"]], errors="coerce")
    if vmt_cols.get("generic"):
        return pd.to_numeric(row[vmt_cols["generic"]], errors="coerce")

    vehicle_class = normalize_class_name(row.get("_emfac_class_value", ""))
    if vehicle_class == EV_CLASS and vmt_cols.get("ev"):
        return pd.to_numeric(row[vmt_cols["ev"]], errors="coerce")
    if vmt_cols.get("combustion"):
        return pd.to_numeric(row[vmt_cols["combustion"]], errors="coerce")
    if vmt_cols.get("ev"):
        return pd.to_numeric(row[vmt_cols["ev"]], errors="coerce")
    return 0.0


def load_optional_emfac_vmt(
    path: str | None,
    years: list[int],
    vmt_unit: str = "auto",
) -> pd.DataFrame | None:
    if not path:
        return None
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"EMFAC VMT CSV not found: {csv_path}")

    df = pd.read_csv(csv_path)
    normalized_cols = _normalized_col_lookup(df)
    year_col = _find_column(normalized_cols, ["year", "calendar year", "calendar_year"])
    class_col = (
        _find_column(
            normalized_cols,
            [
                "fuel",
                "fuel type",
                "fuel_type",
                "class",
                "vehicle class",
                "vehicle category",
            ],
        )
    )
    vmt_cols = {
        "total": _find_column(normalized_cols, ["total vmt", "total vehicle miles traveled"]),
        "generic": _find_column(normalized_cols, ["vmt", "vehicle miles traveled"]),
        "combustion": _find_column(normalized_cols, ["cvmt", "combusion vehicle miles traveled", "combustion vehicle miles traveled"]),
        "ev": _find_column(normalized_cols, ["evmt", "electric vehicle miles traveled"]),
    }
    if not (year_col and class_col and any(vmt_cols.values())):
        raise ValueError(
            "EMFAC CSV must include year, fuel/class, and one VMT activity column "
            "(Total VMT, VMT, CVMT, or EVMT)."
        )

    result = df[[year_col, class_col]].copy()
    result.columns = ["year", "_emfac_class_value"]
    result["year"] = pd.to_numeric(result["year"], errors="coerce").astype("Int64")
    result = result[result["year"].isin(years)]
    result["class"] = result["_emfac_class_value"].map(normalize_class_name)
    result["vmt_raw"] = df.loc[result.index].assign(
        _emfac_class_value=result["_emfac_class_value"]
    ).apply(lambda row: _emfac_vmt_value(row, vmt_cols), axis=1)
    result["vmt_raw"] = pd.to_numeric(result["vmt_raw"], errors="coerce").fillna(0)

    selected_col = next(col for col in vmt_cols.values() if col)
    inferred_unit = _infer_emfac_vmt_unit(vmt_unit, selected_col)
    if inferred_unit == "day":
        result["vmt_raw"] = result["vmt_raw"] * 365.0
    elif inferred_unit != "year":
        raise ValueError("--emfac-vmt-unit must be one of: auto, day, year")

    result = result.groupby(["year", "class"], as_index=False)["vmt_raw"].sum()
    result["method"] = f"emfac_{inferred_unit}"
    return _complete_year_class_grid(result, value_cols=["vmt_raw"])


def load_optional_multipliers(path: str | None) -> pd.DataFrame | None:
    if not path:
        return None
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"VMT multiplier CSV not found: {csv_path}")

    df = pd.read_csv(csv_path)
    normalized_cols = {c.lower().strip(): c for c in df.columns}
    class_col = normalized_cols.get("class") or normalized_cols.get("fuel_type")
    multiplier_col = normalized_cols.get("annual_miles_multiplier") or normalized_cols.get("multiplier")
    if not (class_col and multiplier_col):
        raise ValueError("Multiplier CSV must include class and annual_miles_multiplier columns.")

    result = df[[class_col, multiplier_col]].copy()
    result.columns = ["class", "annual_miles_multiplier"]
    result["class"] = result["class"].map(normalize_class_name)
    result["annual_miles_multiplier"] = pd.to_numeric(
        result["annual_miles_multiplier"], errors="coerce"
    ).fillna(1.0)
    return result.groupby("class", as_index=False)["annual_miles_multiplier"].mean()


def scenario_to_multiplier_frame(scenario: dict) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "class": CLASS_ORDER,
            "annual_miles_multiplier": [
                scenario["multipliers"].get(vehicle_class, 1.0)
                for vehicle_class in CLASS_ORDER
            ],
        }
    )


def build_vmt_by_class(
    fleet: pd.DataFrame,
    statewide_vmt: pd.DataFrame,
    emfac_vmt: pd.DataFrame | None = None,
    multipliers: pd.DataFrame | None = None,
) -> pd.DataFrame:
    base = fleet.merge(statewide_vmt, on="year", how="left")
    base = base.rename(columns={"source_x": "fleet_source", "source_y": "statewide_vmt_source"})

    if emfac_vmt is not None and not emfac_vmt.empty:
        base = base.merge(emfac_vmt[["year", "class", "vmt_raw", "method"]], on=["year", "class"], how="left")
        base["vmt_raw"] = base["vmt_raw"].fillna(0)
        base["method"] = base["method"].fillna("emfac_missing_class_zero")
    else:
        if multipliers is not None:
            base = base.merge(multipliers, on="class", how="left")
            base["annual_miles_multiplier"] = base["annual_miles_multiplier"].fillna(1.0)
            base["vmt_raw"] = base["vehicle_count"] * base["annual_miles_multiplier"]
            base["method"] = "annual_miles_multiplier"
        else:
            base["annual_miles_multiplier"] = 1.0
            base["vmt_raw"] = base["vehicle_count"]
            base["method"] = "vehicle_share_fallback"

    raw_total = base.groupby("year")["vmt_raw"].transform("sum")
    base["vmt_scale_factor"] = np.where(raw_total > 0, base["total_vmt"] / raw_total, 0)
    base["estimated_vmt"] = base["vmt_raw"] * base["vmt_scale_factor"]
    base["annual_miles_per_vehicle"] = np.where(
        base["vehicle_count"] > 0,
        base["estimated_vmt"] / base["vehicle_count"],
        0,
    )
    return base[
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
            "statewide_vmt_source",
            "fleet_source",
        ]
    ].sort_values(["year", "class"])


def build_vmt_sensitivity(
    fleet: pd.DataFrame,
    statewide_vmt: pd.DataFrame,
    tax_rates: pd.DataFrame,
    efficiency: pd.DataFrame,
    observed_revenue: pd.DataFrame,
) -> pd.DataFrame:
    rows = []
    for scenario in DEFAULT_VMT_SCENARIOS:
        multipliers = scenario_to_multiplier_frame(scenario)
        scenario_vmt = build_vmt_by_class(fleet, statewide_vmt, multipliers=multipliers)
        scenario_revenue = build_revenue_comparison(tax_rates, efficiency, scenario_vmt, observed_revenue)
        scenario_revenue = scenario_revenue.copy()
        scenario_revenue["vmt_scenario"] = scenario["scenario"]
        scenario_revenue["vmt_scenario_description"] = scenario["description"]
        for vehicle_class, multiplier in scenario["multipliers"].items():
            scenario_revenue[f"multiplier_{vehicle_class.lower().replace(' ', '_')}"] = multiplier
        rows.append(scenario_revenue)
    return pd.concat(rows, ignore_index=True)


def write_vmt_assumption_template() -> None:
    ensure_out_dir()
    template = pd.DataFrame(
        {
            "class": CLASS_ORDER,
            "annual_miles_multiplier": [1.00, 1.10, 1.05, 0.90, 1.00],
            "notes": [
                "Set to 1.0 as the reference class unless evidence suggests otherwise.",
                "Placeholder example only; replace with EMFAC/NHTS evidence if diesel vehicles drive more.",
                "Placeholder example only; replace with NHTS/other evidence.",
                "Placeholder example only; replace with EMFAC/NHTS evidence.",
                "Placeholder example only.",
            ],
        }
    )
    path = ASSUMPTION_DIR / "vmt_multipliers_template.csv"
    if not path.exists():
        template.to_csv(path, index=False)


def fetch_observed_cdtfa_revenue() -> pd.DataFrame:
    url = "https://cdtfa.ca.gov/dataportal/api/odata/Gasoline_Tax_Data"
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    df = pd.DataFrame(resp.json()["value"])
    result = df.rename(columns={"FiscalYearTo": "year", "GasolineRevenue": "observed_gasoline_revenue"})
    result["year"] = pd.to_numeric(result["year"], errors="coerce").astype("Int64")
    result["observed_gasoline_revenue"] = pd.to_numeric(
        result["observed_gasoline_revenue"], errors="coerce"
    )
    return result.dropna(subset=["year", "observed_gasoline_revenue"])[
        ["year", "observed_gasoline_revenue"]
    ].astype({"year": int})


def build_revenue_comparison(
    tax_rates: pd.DataFrame,
    efficiency: pd.DataFrame,
    vmt_by_class: pd.DataFrame,
    observed_revenue: pd.DataFrame,
) -> pd.DataFrame:
    df = vmt_by_class.merge(efficiency, on="class", how="left").merge(tax_rates, on="year", how="left")
    df["gasoline_taxable_gallons"] = np.where(
        df["class"].isin(GAS_TAX_CLASSES),
        df["estimated_vmt"] * df["gasoline_gallons_per_mile"],
        0.0,
    )

    gasoline_gpm = float(
        efficiency.loc[efficiency["class"].eq("Gasoline"), "gasoline_gallons_per_mile"].iloc[0]
    )
    yearly = df.groupby("year", as_index=False).agg(
        total_vmt=("estimated_vmt", "sum"),
        ev_vmt=("estimated_vmt", lambda s: s[df.loc[s.index, "class"].eq(EV_CLASS)].sum()),
        actual_taxable_gallons=("gasoline_taxable_gallons", "sum"),
        vmt_gap_after_scaling=("estimated_vmt", lambda s: s.sum() - df.loc[s.index, "total_vmt"].iloc[0]),
    )
    yearly = yearly.merge(tax_rates, on="year", how="left")
    yearly["baseline_all_ice_gallons"] = yearly["total_vmt"] * gasoline_gpm
    yearly["baseline_all_ice_state_gas_tax_revenue"] = (
        yearly["baseline_all_ice_gallons"] * yearly["state_gas_tax_per_gal"]
    )
    yearly["actual_modeled_state_gas_tax_revenue"] = (
        yearly["actual_taxable_gallons"] * yearly["state_gas_tax_per_gal"]
    )
    yearly["state_revenue_gap_due_to_electrification"] = (
        yearly["baseline_all_ice_state_gas_tax_revenue"]
        - yearly["actual_modeled_state_gas_tax_revenue"]
    )
    yearly["baseline_all_ice_combined_gas_tax_revenue"] = (
        yearly["baseline_all_ice_gallons"] * yearly["combined_gas_tax_per_gal"]
    )
    yearly["actual_modeled_combined_gas_tax_revenue"] = (
        yearly["actual_taxable_gallons"] * yearly["combined_gas_tax_per_gal"]
    )
    yearly["combined_revenue_gap_due_to_electrification"] = (
        yearly["baseline_all_ice_combined_gas_tax_revenue"]
        - yearly["actual_modeled_combined_gas_tax_revenue"]
    )
    yearly["uniform_ruc_rate_to_close_gap_per_mile"] = np.where(
        yearly["total_vmt"] > 0,
        yearly["state_revenue_gap_due_to_electrification"] / yearly["total_vmt"],
        np.nan,
    )
    yearly["ev_only_ruc_rate_to_close_gap_per_mile"] = np.where(
        yearly["ev_vmt"] > 0,
        yearly["state_revenue_gap_due_to_electrification"] / yearly["ev_vmt"],
        np.nan,
    )
    yearly = yearly.merge(observed_revenue, on="year", how="left")
    yearly["modeled_vs_observed_state_gasoline_revenue_error"] = (
        yearly["actual_modeled_state_gas_tax_revenue"] - yearly["observed_gasoline_revenue"]
    )
    return yearly


def build_quality_checks(fleet: pd.DataFrame, vmt_by_class: pd.DataFrame, revenue: pd.DataFrame) -> pd.DataFrame:
    checks = []
    share_sums = fleet.groupby("year", as_index=False)["vehicle_share"].sum()
    for _, row in share_sums.iterrows():
        checks.append(
            {
                "year": row["year"],
                "check": "vehicle_shares_sum_to_one",
                "value": row["vehicle_share"],
                "passes": abs(row["vehicle_share"] - 1.0) < 1e-6,
            }
        )

    vmt_sums = vmt_by_class.groupby("year", as_index=False).agg(
        estimated_vmt=("estimated_vmt", "sum"),
        total_vmt=("total_vmt", "first"),
    )
    for _, row in vmt_sums.iterrows():
        diff = row["estimated_vmt"] - row["total_vmt"]
        checks.append(
            {
                "year": row["year"],
                "check": "class_vmt_matches_fhwa_total_after_scaling",
                "value": diff,
                "passes": abs(diff) < max(1.0, row["total_vmt"] * 1e-9),
            }
        )

    for _, row in revenue.iterrows():
        checks.append(
            {
                "year": row["year"],
                "check": "ev_only_ruc_defined_when_ev_vmt_positive",
                "value": row["ev_only_ruc_rate_to_close_gap_per_mile"],
                "passes": bool(row["ev_vmt"] > 0 and pd.notna(row["ev_only_ruc_rate_to_close_gap_per_mile"])),
            }
        )

    return pd.DataFrame(checks)


def build_vmt_validation_report(
    fleet: pd.DataFrame,
    vmt_by_class: pd.DataFrame,
    revenue: pd.DataFrame,
    sensitivity: pd.DataFrame,
) -> pd.DataFrame:
    rows = []

    vmt_totals = vmt_by_class.groupby("year", as_index=False).agg(
        class_vmt_total=("estimated_vmt", "sum"),
        fhwa_total_vmt=("total_vmt", "first"),
    )
    max_abs_vmt_gap = float((vmt_totals["class_vmt_total"] - vmt_totals["fhwa_total_vmt"]).abs().max())
    rows.append(
        {
            "validation_item": "Statewide VMT control total",
            "validation_type": "hard_check",
            "status": "pass" if max_abs_vmt_gap < 1 else "review",
            "current_result": f"Max absolute gap after scaling: {max_abs_vmt_gap:.3f} miles",
            "what_this_validates": "The class VMT estimates sum to FHWA statewide VMT after scaling.",
            "what_it_does_not_validate": "It does not validate the split of VMT across classes.",
            "next_step": "Keep FHWA as the statewide control total.",
        }
    )

    share_sums = fleet.groupby("year")["vehicle_share"].sum()
    max_share_gap = float((share_sums - 1).abs().max())
    rows.append(
        {
            "validation_item": "Fleet-share accounting",
            "validation_type": "hard_check",
            "status": "pass" if max_share_gap < 1e-6 else "review",
            "current_result": f"Max share-sum gap: {max_share_gap:.3e}",
            "what_this_validates": "Vehicle class shares are internally complete for each year.",
            "what_it_does_not_validate": "It does not prove registrations equal the active driving fleet.",
            "next_step": "Compare DMV/CEC totals if a separate CEC population file is added.",
        }
    )

    default_methods = ", ".join(sorted(vmt_by_class["method"].dropna().unique()))
    equal_miles_by_year = vmt_by_class.groupby("year")["annual_miles_per_vehicle"].nunique().max()
    rows.append(
        {
            "validation_item": "Class VMT split method",
            "validation_type": "assumption_disclosure",
            "status": "provisional",
            "current_result": f"Method: {default_methods}; max unique annual-mile values within a year: {equal_miles_by_year}",
            "what_this_validates": "The method is clearly labeled and reproducible.",
            "what_it_does_not_validate": "It does not validate that EVs, hybrids, diesel, and gasoline vehicles drive equal annual miles.",
            "next_step": "Replace with EMFAC VMT by fuel/class or NHTS-derived annual-mile multipliers.",
        }
    )

    observed = revenue.dropna(subset=["observed_gasoline_revenue"]).copy()
    if not observed.empty:
        observed["pct_error"] = (
            observed["modeled_vs_observed_state_gasoline_revenue_error"]
            / observed["observed_gasoline_revenue"]
        )
        mean_abs_pct_error = float(observed["pct_error"].abs().mean())
        latest_error = observed.sort_values("year").iloc[-1]
        status = "pass" if mean_abs_pct_error < 0.10 else "review"
        rows.append(
            {
                "validation_item": "Modeled revenue vs CDTFA observed revenue",
                "validation_type": "indirect_check",
                "status": status,
                "current_result": f"Mean abs pct error: {mean_abs_pct_error:.1%}; latest observed year {int(latest_error['year'])}: {latest_error['pct_error']:.1%}",
                "what_this_validates": "Revenue output is compared against an external observed revenue series.",
                "what_it_does_not_validate": "Differences may reflect fiscal/calendar timing, taxable fuel sales, real-world MPG, and diesel/local tax treatment.",
                "next_step": "Add modeled taxable gallons vs observed taxable gallons if CDTFA gallon series is available.",
            }
        )

    latest_year = int(sensitivity["year"].max())
    latest_sensitivity = sensitivity[sensitivity["year"].eq(latest_year)]
    gap_min = latest_sensitivity["state_revenue_gap_due_to_electrification"].min() / 1e9
    gap_max = latest_sensitivity["state_revenue_gap_due_to_electrification"].max() / 1e9
    ev_min = latest_sensitivity["ev_only_ruc_rate_to_close_gap_per_mile"].min() * 100
    ev_max = latest_sensitivity["ev_only_ruc_rate_to_close_gap_per_mile"].max() * 100
    rows.append(
        {
            "validation_item": "VMT assumption sensitivity",
            "validation_type": "sensitivity_check",
            "status": "informative",
            "current_result": f"{latest_year} gap range: ${gap_min:.2f}B-${gap_max:.2f}B; EV-only RUC range: {ev_min:.3f}-{ev_max:.3f} cents/mile",
            "what_this_validates": "Shows how much the result moves under plausible VMT-allocation assumptions.",
            "what_it_does_not_validate": "Sensitivity ranges are not observed measurements.",
            "next_step": "Use EMFAC/NHTS to replace scenarios with evidence-backed multipliers.",
        }
    )

    return pd.DataFrame(rows)


def write_outputs(
    tax_rates: pd.DataFrame,
    fleet: pd.DataFrame,
    efficiency: pd.DataFrame,
    vmt: pd.DataFrame,
    revenue: pd.DataFrame,
    quality: pd.DataFrame,
    sensitivity: pd.DataFrame,
    vmt_validation: pd.DataFrame,
) -> None:
    ensure_out_dir()
    write_vmt_assumption_template()
    tax_rates.to_csv(OUT_DIR / "tax_rates_by_year.csv", index=False)
    fleet.to_csv(OUT_DIR / "fleet_by_class.csv", index=False)
    efficiency.to_csv(OUT_DIR / "efficiency_by_class.csv", index=False)
    vmt.to_csv(OUT_DIR / "vmt_by_class.csv", index=False)
    revenue.to_csv(OUT_DIR / "revenue_comparison.csv", index=False)
    quality.to_csv(OUT_DIR / "quality_checks.csv", index=False)
    sensitivity.to_csv(OUT_DIR / "revenue_sensitivity_by_vmt_assumption.csv", index=False)
    vmt_validation.to_csv(OUT_DIR / "vmt_validation_report.csv", index=False)
    pd.DataFrame(SOURCE_REGISTRY).to_csv(OUT_DIR / "source_registry.csv", index=False)


def print_summary(revenue: pd.DataFrame, vmt: pd.DataFrame) -> None:
    latest_year = int(revenue["year"].max())
    latest = revenue[revenue["year"].eq(latest_year)].iloc[0]
    methods = ", ".join(sorted(vmt["method"].dropna().unique()))
    print("\n=== RUC Task Pipeline Summary ===")
    print(f"Latest year: {latest_year}")
    print(f"VMT method(s): {methods}")
    print(f"All-ICE baseline state gas-tax revenue: ${latest['baseline_all_ice_state_gas_tax_revenue']/1e9:.2f}B")
    print(f"Actual modeled state gas-tax revenue: ${latest['actual_modeled_state_gas_tax_revenue']/1e9:.2f}B")
    print(f"State revenue gap: ${latest['state_revenue_gap_due_to_electrification']/1e9:.2f}B")
    print(f"Uniform RUC to close gap: {latest['uniform_ruc_rate_to_close_gap_per_mile']*100:.3f} cents/mile")
    print(f"EV-only RUC to close gap: {latest['ev_only_ruc_rate_to_close_gap_per_mile']*100:.3f} cents/mile")
    print(f"\nWrote CSV outputs to {OUT_DIR}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build RUC task-sheet data products.")
    parser.add_argument("--start-year", type=int, default=2020)
    parser.add_argument("--end-year", type=int, default=2026)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Reuse existing data/processed CSVs instead of downloading public source data.",
    )
    parser.add_argument(
        "--emfac-vmt-csv",
        help=(
            "Optional EMFAC-style CSV with year, class/fuel, and vmt columns. "
            "Defaults to a real data/raw/emfac_vmt_export*.csv when present."
        ),
    )
    parser.add_argument(
        "--emfac-vmt-unit",
        choices=["auto", "day", "year"],
        default="auto",
        help=(
            "Unit for the EMFAC VMT activity column. Use 'day' for operation-day "
            "activity exports that should be annualized; 'auto' infers from column name."
        ),
    )
    parser.add_argument(
        "--vmt-multipliers-csv",
        help="Optional CSV with class and annual_miles_multiplier columns.",
    )
    return parser.parse_args()


def load_offline_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    required = [
        OUT_DIR / "tax_rates_by_year.csv",
        OUT_DIR / "fleet_by_class.csv",
        OUT_DIR / "efficiency_by_class.csv",
        OUT_DIR / "vmt_by_class.csv",
        OUT_DIR / "revenue_comparison.csv",
    ]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Offline mode requires existing processed CSVs. Missing: " + ", ".join(missing)
        )

    tax_rates = pd.read_csv(OUT_DIR / "tax_rates_by_year.csv")
    fleet = pd.read_csv(OUT_DIR / "fleet_by_class.csv")
    efficiency = pd.read_csv(OUT_DIR / "efficiency_by_class.csv")
    prior_vmt = pd.read_csv(OUT_DIR / "vmt_by_class.csv")
    prior_revenue = pd.read_csv(OUT_DIR / "revenue_comparison.csv")

    statewide_vmt = (
        prior_vmt[["year", "total_vmt", "statewide_vmt_source"]]
        .drop_duplicates()
        .rename(columns={"statewide_vmt_source": "source"})
        .sort_values("year")
    )
    observed_cols = ["year", "observed_gasoline_revenue"]
    observed_revenue = prior_revenue[observed_cols].dropna(subset=["observed_gasoline_revenue"])
    return tax_rates, fleet, efficiency, statewide_vmt, observed_revenue


def main() -> None:
    args = parse_args()
    years = list(range(args.start_year, args.end_year + 1))

    if args.offline:
        print("Loading existing processed inputs in offline mode...")
        tax_rates, fleet, efficiency, statewide_vmt, observed_revenue = load_offline_inputs()
        years = sorted(set(years).intersection(set(tax_rates["year"])))
        tax_rates = tax_rates[tax_rates["year"].isin(years)].copy()
        fleet = fleet[fleet["year"].isin(years)].copy()
        statewide_vmt = statewide_vmt[statewide_vmt["year"].isin(years)].copy()
        observed_revenue = observed_revenue[observed_revenue["year"].isin(years)].copy()
    else:
        print("Fetching statewide VMT...")
        statewide_vmt = fetch_statewide_vmt(years)
        print("Fetching fleet counts by class...")
        fleet = fetch_fleet_by_class(years)
        print("Fetching EPA efficiency by class...")
        efficiency = fetch_efficiency_by_class()
        print("Building tax rates...")
        tax_rates = build_tax_rates(years)
        print("Fetching observed CDTFA gasoline revenue...")
        observed_revenue = fetch_observed_cdtfa_revenue()

    print("Loading optional VMT refinements...")
    emfac_vmt_csv = args.emfac_vmt_csv
    if emfac_vmt_csv is None:
        default_emfac_path = find_default_emfac_inventory_path()
        emfac_vmt_csv = str(default_emfac_path) if default_emfac_path else None
    emfac_vmt = load_optional_emfac_vmt(emfac_vmt_csv, years, args.emfac_vmt_unit)
    multipliers = load_optional_multipliers(args.vmt_multipliers_csv)
    print("Estimating VMT by class...")
    vmt = build_vmt_by_class(fleet, statewide_vmt, emfac_vmt=emfac_vmt, multipliers=multipliers)
    print("Building revenue comparison...")
    revenue = build_revenue_comparison(tax_rates, efficiency, vmt, observed_revenue)
    print("Building VMT sensitivity scenarios...")
    sensitivity = build_vmt_sensitivity(fleet, statewide_vmt, tax_rates, efficiency, observed_revenue)
    quality = build_quality_checks(fleet, vmt, revenue)
    print("Building VMT validation report...")
    vmt_validation = build_vmt_validation_report(fleet, vmt, revenue, sensitivity)
    write_outputs(tax_rates, fleet, efficiency, vmt, revenue, quality, sensitivity, vmt_validation)
    print_summary(revenue, vmt)


if __name__ == "__main__":
    main()
