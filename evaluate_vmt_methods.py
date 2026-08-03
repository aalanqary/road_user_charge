from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests


DATA_DIR = Path("data/processed")
DOC_PATH = Path("docs/VMT_METHOD_EVALUATION.md")


def money_b(value: float) -> str:
    return f"${value / 1e9:.2f}B"


def b(value: float) -> str:
    return f"{value / 1e9:.2f}B"


def c(value: float) -> str:
    return f"{value:.3f}"


def build_fuel_sales_backcalc() -> pd.DataFrame:
    eff = pd.read_csv(DATA_DIR / "efficiency_by_class.csv")
    gas_mpg = float(eff.loc[eff["class"].eq("Gasoline"), "mpg_or_mpge"].iloc[0])
    response = requests.get("https://cdtfa.ca.gov/dataportal/api/odata/Gasoline_Tax_Data", timeout=60)
    response.raise_for_status()
    cdtfa = pd.DataFrame(response.json()["value"]).rename(
        columns={
            "FiscalYearTo": "year",
            "GasolineTaxableDistributionsGallons": "gasoline_taxable_distributions_gallons",
            "GasolineTaxRatePerGallonAsOfJuly1": "state_gas_tax_per_gal",
            "GasolineRevenue": "observed_gasoline_revenue",
        }
    )
    rows = []
    for _, row in cdtfa.dropna(subset=["gasoline_taxable_distributions_gallons"]).iterrows():
        observed_gallons_proxy = float(row["gasoline_taxable_distributions_gallons"])
        rows.append(
            {
                "year": int(row["year"]),
                "observed_gasoline_revenue": row["observed_gasoline_revenue"],
                "state_gas_tax_per_gal": row["state_gas_tax_per_gal"],
                "gasoline_gallons_proxy": observed_gallons_proxy,
                "gasoline_vmt_backcalc": observed_gallons_proxy * gas_mpg,
                "gas_mpg_assumption": gas_mpg,
                "method": "cdtfa_revenue_div_tax_rate_x_gasoline_mpg",
            }
        )
    result = pd.DataFrame(rows)
    result.to_csv(DATA_DIR / "fuel_sales_backcalc_vmt.csv", index=False)
    return result


def class_totals(path: str, columns: list[str] | None = None) -> pd.Series:
    df = pd.read_csv(DATA_DIR / path)
    if columns:
        return df[columns].sum()
    return df.groupby("class")["estimated_vmt"].sum()


def main() -> None:
    method_rev = pd.read_csv(DATA_DIR / "revenue_by_vmt_method.csv")
    latest_year = int(method_rev["year"].max())
    latest_rev = method_rev[method_rev["year"].eq(latest_year)].copy()
    fuel_backcalc = build_fuel_sales_backcalc()

    classes = ["Gasoline", "Diesel", "Hybrid", "Battery Electric", "Other"]
    county = class_totals("county_vmt_by_class.csv")
    grid = class_totals("spatial_vmt_grid_summary_no_emfac.csv", classes)
    emfac = (
        pd.read_csv(DATA_DIR / "vmt_method_comparison.csv")
        .query("year == @latest_year and vmt_method_id == 'method3_emfac_upgrade'")
        .set_index("class")["estimated_vmt"]
    )
    fallback = (
        pd.read_csv(DATA_DIR / "vmt_method_comparison.csv")
        .query("year == @latest_year and vmt_method_id == 'method1_vehicle_share_fallback'")
        .set_index("class")["estimated_vmt"]
    )
    multiplier = (
        pd.read_csv(DATA_DIR / "vmt_method_comparison.csv")
        .query("year == @latest_year and vmt_method_id == 'method4_nhts_multiplier_fallback'")
        .set_index("class")["estimated_vmt"]
    )

    ratings = [
        {
            "method": "A. EMFAC statewide class VMT",
            "rating": "Super good for statewide class VMT",
            "why": "Official CARB activity model; captures different mileage intensity by fuel/class.",
            "weakness": "Model-based, not observed odometer data; not spatial unless exported by geography.",
            "best_use": "Main statewide class VMT comparison and RUC sensitivity.",
        },
        {
            "method": "B. Spatial grid, Caltrans + DMV, no EMFAC",
            "rating": "Good",
            "why": "Gives grid-cell class VMT using observed traffic counts and observed DMV ZIP fleet mix.",
            "weakness": "State-highway biased; nearest-ZIP class mix is approximate; local roads not directly observed.",
            "best_use": "Maps and spatial distribution by class.",
        },
        {
            "method": "D. County PRD/HPMS + DMV, no EMFAC",
            "rating": "Very good",
            "why": "Uses official county DVMT controls from Caltrans Public Road Data and DMV county fleet mix.",
            "weakness": "County geography is coarse; class split still comes from registrations, not observed miles by class.",
            "best_use": "Most explainable spatial method for reports.",
        },
        {
            "method": "C. CDTFA fuel-sales back-calculation",
            "rating": "Neutral as VMT method; good as validation",
            "why": "Uses observed fuel-tax revenue to infer gasoline gallons and gasoline VMT.",
            "weakness": "Only gasoline; no EV miles, no diesel class split, no spatial distribution.",
            "best_use": "Reality check for VMT-to-gallons-to-revenue assumptions.",
        },
        {
            "method": "E. NHTS-style mileage multipliers",
            "rating": "Somewhat good",
            "why": "Can test what happens if classes drive different annual miles.",
            "weakness": "Current multipliers are placeholders until sourced from NHTS or another dataset.",
            "best_use": "Sensitivity analysis, not final measurement.",
        },
        {
            "method": "F. Simple vehicle-share fallback",
            "rating": "Neutral",
            "why": "Transparent and easy; sums to statewide VMT.",
            "weakness": "Assumes every class drives the same miles per vehicle.",
            "best_use": "Baseline only.",
        },
    ]
    ratings_df = pd.DataFrame(ratings)
    ratings_df.to_csv(DATA_DIR / "vmt_method_ratings.csv", index=False)

    latest_fuel = fuel_backcalc.sort_values("year").tail(1)
    fuel_line = (
        "No observed CDTFA years were available in the current revenue table."
        if latest_fuel.empty
        else f"Latest available CDTFA back-calc: {int(latest_fuel.iloc[0]['year'])}, gasoline VMT proxy {b(latest_fuel.iloc[0]['gasoline_vmt_backcalc'])}."
    )

    lines = [
        "# VMT Method Evaluation",
        "",
        "This compares the VMT methods tried in the project and labels which are strongest.",
        "",
        "## Quick Ranking",
        "",
        "| Method | Rating | Best use | Main weakness |",
        "|---|---|---|---|",
    ]
    for row in ratings:
        lines.append(f"| {row['method']} | {row['rating']} | {row['best_use']} | {row['weakness']} |")

    lines.extend(
        [
            "",
            "## Class Totals Compared",
            "",
            "| Class | EMFAC | Grid no-EMFAC | County no-EMFAC | Fallback | Multiplier |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for vehicle_class in classes:
        lines.append(
            f"| {vehicle_class} | {b(emfac.get(vehicle_class, 0))} | {b(grid.get(vehicle_class, 0))} | "
            f"{b(county.get(vehicle_class, 0))} | {b(fallback.get(vehicle_class, 0))} | {b(multiplier.get(vehicle_class, 0))} |"
        )

    lines.extend(
        [
            "",
            "## What Worked Best",
            "",
            "**Best statewide class VMT:** EMFAC.",
            "",
            "Reason: it is the only method tried that directly changes annual miles per vehicle by class in a CARB-supported way.",
            "",
            "**Best spatial method for a report:** County PRD/HPMS + DMV.",
            "",
            "Reason: it uses official county DVMT controls and is easy to explain. It is less detailed than grid cells but less noisy.",
            "",
            "**Best spatial method for maps:** Grid Caltrans + DMV.",
            "",
            "Reason: it gives fine spatial variation and outputs VMT by grid cell and class.",
            "",
            "**Best validation method:** CDTFA fuel-sales back-calculation.",
            "",
            fuel_line,
            "",
            "## Recommendation",
            "",
            "Use a two-result framing:",
            "",
            "1. EMFAC for statewide class VMT and RUC revenue sensitivity.",
            "2. County PRD/HPMS + DMV as the clean spatial method.",
            "3. Grid Caltrans + DMV as the detailed map layer.",
            "4. CDTFA only as a validation check, not as the VMT distribution.",
            "",
            "## Files",
            "",
            "- `data/processed/vmt_method_ratings.csv`",
            "- `data/processed/county_vmt_by_class.csv`",
            "- `data/processed/spatial_vmt_grid_summary_no_emfac.csv`",
            "- `data/processed/fuel_sales_backcalc_vmt.csv`",
        ]
    )
    DOC_PATH.write_text("\n".join(lines) + "\n")
    print(f"Wrote {DOC_PATH}")


if __name__ == "__main__":
    main()
