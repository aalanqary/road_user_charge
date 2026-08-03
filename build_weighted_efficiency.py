from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


CLASS_ORDER = ["Gasoline", "Diesel", "Hybrid", "Battery Electric", "Other"]
EV_CLASS = "Battery Electric"

DMV_PATH = Path("data/raw/dmv_vehicle_fuel_type_counts_2026.csv")
EPA_PATH = Path("data/raw/epa_vehicles.csv")
OUT_PATH = Path("data/processed/efficiency_by_class_weighted.csv")
REPORT_OUT_PATH = Path("reports/ruc_summary/data/efficiency_by_class_weighted.csv")
DETAIL_PATH = Path("data/processed/efficiency_weighted_match_detail.csv")


def normalize_make(value: object) -> str:
    text = str(value).strip().upper()
    text = " ".join(text.replace(".", "").split())
    return text


def normalize_dmv_fuel(value: object) -> str:
    text = str(value).strip().lower()
    if text == "gasoline":
        return "Gasoline"
    if text in {"diesel", "diesel and diesel hybrid"}:
        return "Diesel"
    if text in {"hybrid gasoline", "plug-in hybrid", "plug in hybrid"}:
        return "Hybrid"
    if text == "battery electric":
        return EV_CLASS
    return "Other"


def normalize_epa_fuel(row: pd.Series) -> str:
    atv = str(row.get("atvType", "")).strip().lower()
    fuel_type = str(row.get("fuelType", "")).strip().lower()
    fuel_type1 = str(row.get("fuelType1", "")).strip().lower()

    if atv == "ev" or fuel_type == "electricity":
        return EV_CLASS
    if atv in {"hybrid", "plug-in hybrid"} or "electricity" in fuel_type:
        return "Hybrid"
    if "diesel" in fuel_type or "diesel" in fuel_type1 or atv == "diesel":
        return "Diesel"
    if (
        "regular" in fuel_type
        or "premium" in fuel_type
        or "midgrade" in fuel_type
        or "gasoline" in fuel_type
        or "gasoline" in fuel_type1
    ):
        return "Gasoline"
    return "Other"


def epa_efficiency_value(row: pd.Series) -> float:
    vehicle_class = row["class"]
    comb08 = pd.to_numeric(row.get("comb08"), errors="coerce")
    comb_a08 = pd.to_numeric(row.get("combA08"), errors="coerce")
    atv = str(row.get("atvType", "")).strip().lower()

    if vehicle_class == "Hybrid" and atv == "plug-in hybrid" and comb_a08 > 0:
        return float(comb_a08)
    return float(comb08)


def read_dmv() -> pd.DataFrame:
    dmv = pd.read_csv(
        DMV_PATH,
        usecols=["Model Year", "Fuel", "Make", "Duty", "Vehicles"],
        low_memory=False,
    )
    dmv["class"] = dmv["Fuel"].map(normalize_dmv_fuel)
    dmv["make_norm"] = dmv["Make"].map(normalize_make)
    dmv["vehicles"] = pd.to_numeric(dmv["Vehicles"], errors="coerce").fillna(0)
    dmv["model_year_raw"] = dmv["Model Year"].astype(str).str.strip()
    dmv["model_year"] = pd.to_numeric(dmv["model_year_raw"], errors="coerce")
    dmv["pre_2012"] = dmv["model_year_raw"].eq("<2012")
    dmv = dmv[dmv["vehicles"] > 0].copy()
    return (
        dmv.groupby(["class", "model_year", "pre_2012", "make_norm"], dropna=False, as_index=False)
        .agg(vehicles=("vehicles", "sum"))
    )


def read_epa() -> pd.DataFrame:
    epa = pd.read_csv(
        EPA_PATH,
        usecols=["year", "make", "fuelType", "fuelType1", "atvType", "comb08", "combA08"],
        low_memory=False,
    )
    epa["class"] = epa.apply(normalize_epa_fuel, axis=1)
    epa["make_norm"] = epa["make"].map(normalize_make)
    epa["model_year"] = pd.to_numeric(epa["year"], errors="coerce")
    epa["mpg_or_mpge"] = epa.apply(epa_efficiency_value, axis=1)
    epa = epa[np.isfinite(epa["mpg_or_mpge"]) & (epa["mpg_or_mpge"] > 0)].copy()
    epa["gallons_per_mile"] = np.where(
        epa["class"].eq(EV_CLASS),
        0.0,
        1.0 / epa["mpg_or_mpge"],
    )
    return epa


def make_lookup(df: pd.DataFrame, keys: list[str]) -> dict[tuple, tuple[float, float]]:
    grouped = df.groupby(keys, dropna=False).agg(
        mpg_or_mpge=("mpg_or_mpge", "mean"),
        gallons_per_mile=("gallons_per_mile", "mean"),
    )
    return {
        key if isinstance(key, tuple) else (key,): (row.mpg_or_mpge, row.gallons_per_mile)
        for key, row in grouped.iterrows()
    }


def lookup_efficiency(row: pd.Series, lookups: dict[str, dict[tuple, tuple[float, float]]]) -> tuple[float, float, str]:
    vehicle_class = row["class"]
    year = row["model_year"]
    make = row["make_norm"]

    if not row["pre_2012"] and pd.notna(year):
        key = (vehicle_class, float(year), make)
        if key in lookups["class_year_make"]:
            return (*lookups["class_year_make"][key], "class_year_make")
        key = (vehicle_class, float(year))
        if key in lookups["class_year"]:
            return (*lookups["class_year"][key], "class_year")

    if row["pre_2012"]:
        key = (vehicle_class, make)
        if key in lookups["pre2012_class_make"]:
            return (*lookups["pre2012_class_make"][key], "pre2012_class_make")
        key = (vehicle_class,)
        if key in lookups["pre2012_class"]:
            return (*lookups["pre2012_class"][key], "pre2012_class")

    key = (vehicle_class, make)
    if key in lookups["class_make"]:
        return (*lookups["class_make"][key], "class_make")

    key = (vehicle_class,)
    return (*lookups["class"][key], "class")


def main() -> None:
    dmv = read_dmv()
    epa = read_epa()
    epa_pre2012 = epa[epa["model_year"] <= 2011].copy()

    lookups = {
        "class_year_make": make_lookup(epa, ["class", "model_year", "make_norm"]),
        "class_year": make_lookup(epa, ["class", "model_year"]),
        "pre2012_class_make": make_lookup(epa_pre2012, ["class", "make_norm"]),
        "pre2012_class": make_lookup(epa_pre2012, ["class"]),
        "class_make": make_lookup(epa, ["class", "make_norm"]),
        "class": make_lookup(epa, ["class"]),
    }

    matched = dmv.copy()
    matched[["matched_mpg_or_mpge", "matched_gallons_per_mile", "match_level"]] = matched.apply(
        lambda row: pd.Series(lookup_efficiency(row, lookups)),
        axis=1,
    )
    matched["weighted_gpm"] = matched["vehicles"] * matched["matched_gallons_per_mile"]
    matched["weighted_mpg_direct"] = matched["vehicles"] * matched["matched_mpg_or_mpge"]

    summary = matched.groupby("class", as_index=False).agg(
        vehicle_count=("vehicles", "sum"),
        weighted_gallons_per_mile_sum=("weighted_gpm", "sum"),
        weighted_mpg_direct_sum=("weighted_mpg_direct", "sum"),
    )
    summary["gasoline_gallons_per_mile"] = summary["weighted_gallons_per_mile_sum"] / summary["vehicle_count"]
    summary["mpg_or_mpge"] = np.where(
        summary["class"].eq(EV_CLASS),
        summary["weighted_mpg_direct_sum"] / summary["vehicle_count"],
        1.0 / summary["gasoline_gallons_per_mile"],
    )
    summary["source"] = "dmv_vehicle_counts_weighted_to_epa_fueleconomy"
    summary["notes"] = np.where(
        summary["class"].eq(EV_CLASS),
        "MPGe shown for context; gasoline gallons per mile set to zero for gas-tax accounting.",
        "Weighted by California DMV vehicle counts; MPG is converted from weighted gallons per mile.",
    )

    match_stats = (
        matched.groupby(["class", "match_level"], as_index=False)["vehicles"]
        .sum()
        .rename(columns={"vehicles": "matched_vehicle_count"})
    )
    class_totals = matched.groupby("class")["vehicles"].sum().rename("class_vehicle_count")
    match_stats = match_stats.merge(class_totals, on="class", how="left")
    match_stats["matched_vehicle_share"] = match_stats["matched_vehicle_count"] / match_stats["class_vehicle_count"]

    summary = pd.DataFrame({"class": CLASS_ORDER}).merge(summary, on="class", how="left")
    summary = summary[
        [
            "class",
            "mpg_or_mpge",
            "gasoline_gallons_per_mile",
            "vehicle_count",
            "source",
            "notes",
        ]
    ]

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(OUT_PATH, index=False)
    summary.to_csv(REPORT_OUT_PATH, index=False)
    match_stats.to_csv(DETAIL_PATH, index=False)

    print(summary.to_string(index=False))
    print(f"\nWrote {OUT_PATH}")
    print(f"Wrote {REPORT_OUT_PATH}")
    print(f"Wrote {DETAIL_PATH}")


if __name__ == "__main__":
    main()
