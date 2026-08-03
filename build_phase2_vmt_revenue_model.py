from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd


DATA_DIR = Path("data/processed")
DOC_PATH = Path("docs/VMT_OPTIMIZATION_AND_GAS_TAX_REVENUE_PLAN_IMPLEMENTED.md")

CLASS_ORDER = ["Gasoline", "Diesel", "Hybrid", "Battery Electric", "Other"]
GASOLINE_TAXABLE_CLASSES = ["Gasoline", "Hybrid", "Other"]
EV_CLASS = "Battery Electric"
DIESEL_CLASS = "Diesel"
YEAR = 2026


def money_b(value: float) -> str:
    return f"${value / 1e9:.2f}B"


def miles_b(value: float) -> str:
    return f"{value / 1e9:.2f}B"


def gallons_b(value: float) -> str:
    return f"{value / 1e9:.2f}B"


def cents_per_mile(value: float) -> str:
    return f"{value:.3f}"


def fetch_cdtfa_gasoline_tax_data() -> pd.DataFrame:
    endpoint = "https://cdtfa.ca.gov/dataportal/api/odata/Gasoline_Tax_Data"
    req = urllib.request.Request(endpoint, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as response:
        data = json.loads(response.read().decode("utf-8"))
    cdtfa = pd.DataFrame(data["value"])
    cdtfa = cdtfa.rename(
        columns={
            "FiscalYearFrom": "fiscal_year_from",
            "FiscalYearTo": "fiscal_year_to",
            "GasolineTaxableDistributionsGallons": "cdtfa_taxable_gasoline_gallons",
            "GasolineTaxRatePerGallonAsOfJuly1": "cdtfa_state_gas_tax_rate",
            "GasolineRevenue": "cdtfa_observed_gasoline_revenue",
            "GasolineRefund": "cdtfa_gasoline_refunds",
            "GasolineTaxpayersAsOfJune30": "cdtfa_gasoline_taxpayers",
        }
    )
    numeric_cols = [
        "fiscal_year_from",
        "fiscal_year_to",
        "cdtfa_taxable_gasoline_gallons",
        "cdtfa_state_gas_tax_rate",
        "cdtfa_observed_gasoline_revenue",
        "cdtfa_gasoline_refunds",
        "cdtfa_gasoline_taxpayers",
    ]
    for col in numeric_cols:
        cdtfa[col] = pd.to_numeric(cdtfa[col], errors="coerce")
    return cdtfa.dropna(subset=["fiscal_year_to"]).sort_values("fiscal_year_to")


def load_fleet() -> pd.DataFrame:
    fleet = pd.read_csv(DATA_DIR / "fleet_by_class.csv")
    return fleet[fleet["year"].eq(YEAR)].copy()


def load_efficiency() -> pd.DataFrame:
    path = DATA_DIR / "efficiency_by_class_weighted.csv"
    if not path.exists():
        path = DATA_DIR / "efficiency_by_class.csv"
    return pd.read_csv(path)


def load_tax_rate() -> float:
    tax_rates = pd.read_csv(DATA_DIR / "tax_rates_by_year.csv")
    return float(tax_rates.loc[tax_rates["year"].eq(YEAR), "state_gas_tax_per_gal"].iloc[0])


def method_from_vmt_comparison(method_id: str) -> pd.DataFrame:
    df = pd.read_csv(DATA_DIR / "vmt_method_comparison.csv")
    result = df[df["vmt_method_id"].eq(method_id) & df["year"].eq(YEAR)].copy()
    return result[["class", "estimated_vmt", "vehicle_count", "vehicle_share"]]


def method_from_county() -> pd.DataFrame:
    county = pd.read_csv(DATA_DIR / "county_vmt_by_class.csv")
    totals = county.groupby("class", as_index=False)["estimated_vmt"].sum()
    return totals


def method_from_grid() -> pd.DataFrame:
    grid = pd.read_csv(DATA_DIR / "spatial_vmt_grid_summary_no_emfac.csv")
    rows = []
    for vehicle_class in CLASS_ORDER:
        rows.append({"class": vehicle_class, "estimated_vmt": float(grid[vehicle_class].sum())})
    return pd.DataFrame(rows)


def complete_vmt_method(df: pd.DataFrame, fleet: pd.DataFrame, method_id: str, method_name: str) -> pd.DataFrame:
    result = pd.DataFrame({"class": CLASS_ORDER}).merge(df, on="class", how="left")
    result["estimated_vmt"] = result["estimated_vmt"].fillna(0.0)
    result = result.merge(fleet[["class", "vehicle_count", "vehicle_share"]], on="class", how="left", suffixes=("", "_fleet"))
    if "vehicle_count_fleet" in result:
        result["vehicle_count"] = result["vehicle_count"].fillna(result["vehicle_count_fleet"])
        result = result.drop(columns=["vehicle_count_fleet"])
    if "vehicle_share_fleet" in result:
        result["vehicle_share"] = result["vehicle_share"].fillna(result["vehicle_share_fleet"])
        result = result.drop(columns=["vehicle_share_fleet"])
    total_vmt = float(result["estimated_vmt"].sum())
    result["year"] = YEAR
    result["vmt_method_id"] = method_id
    result["vmt_method_name"] = method_name
    result["total_vmt"] = total_vmt
    result["vmt_share"] = np.where(total_vmt > 0, result["estimated_vmt"] / total_vmt, 0.0)
    result["annual_miles_per_vehicle"] = np.where(
        result["vehicle_count"] > 0,
        result["estimated_vmt"] / result["vehicle_count"],
        np.nan,
    )
    return result


def build_vmt_methods() -> tuple[pd.DataFrame, pd.DataFrame]:
    fleet = load_fleet()
    method_specs = [
        {
            "id": "method1_equal_annual_miles",
            "name": "Method 1: equal annual miles / vehicle-share baseline",
            "source": lambda: method_from_vmt_comparison("method1_vehicle_share_fallback"),
            "best_use": "Transparent baseline",
            "rating": "Neutral",
            "pros": "Simple, reproducible, and sums exactly to statewide VMT.",
            "cons": "Assumes every vehicle class drives the same annual miles.",
        },
        {
            "id": "method2_carb_emfac_statewide",
            "name": "Method 2: CARB EMFAC statewide class VMT",
            "source": lambda: method_from_vmt_comparison("method3_emfac_upgrade"),
            "best_use": "Best statewide class split",
            "rating": "Super good for statewide class VMT",
            "pros": "Official CARB activity model; captures class-specific mileage intensity.",
            "cons": "Model-based and not a spatial grid unless exported by geography.",
        },
        {
            "id": "method3_county_spatial",
            "name": "Method 3: county spatial VMT, Caltrans/HPMS + DMV",
            "source": method_from_county,
            "best_use": "Best clean spatial report method",
            "rating": "Very good",
            "pros": "Uses county road VMT controls and DMV class shares; easy to explain.",
            "cons": "County registration mix is still a proxy for where vehicles drive.",
        },
        {
            "id": "method4_grid_spatial",
            "name": "Method 4: grid spatial VMT, Caltrans traffic + DMV",
            "source": method_from_grid,
            "best_use": "Best detailed map/grid method",
            "rating": "Good",
            "pros": "Produces grid-cell VMT by class for spatial mapping.",
            "cons": "More approximate; uses state-highway proxies and nearest ZIP class mix.",
        },
        {
            "id": "method5_mileage_multiplier_sensitivity",
            "name": "Method 5: mileage multiplier sensitivity",
            "source": lambda: method_from_vmt_comparison("method4_nhts_multiplier_fallback"),
            "best_use": "Sensitivity only",
            "rating": "Somewhat good",
            "pros": "Shows how results move when classes drive different annual miles.",
            "cons": "Current multipliers are assumptions/placeholders, not final measurements.",
        },
    ]

    vmt_rows = []
    summary_rows = []
    for spec in method_specs:
        method = complete_vmt_method(spec["source"](), fleet, spec["id"], spec["name"])
        vmt_rows.append(method)
        summary_rows.append(
            {
                "year": YEAR,
                "vmt_method_id": spec["id"],
                "vmt_method_name": spec["name"],
                "rating": spec["rating"],
                "best_use": spec["best_use"],
                "total_vmt": method["estimated_vmt"].sum(),
                "pros": spec["pros"],
                "cons": spec["cons"],
            }
        )

    vmt = pd.concat(vmt_rows, ignore_index=True)
    summary = pd.DataFrame(summary_rows)
    return vmt, summary


def build_revenue_outputs(vmt: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    efficiency = load_efficiency()
    state_gas_tax_rate = load_tax_rate()
    cdtfa = fetch_cdtfa_gasoline_tax_data()
    latest_cdtfa = cdtfa.dropna(subset=["cdtfa_observed_gasoline_revenue"]).sort_values("fiscal_year_to").iloc[-1]

    df = vmt.merge(
        efficiency[["class", "mpg_or_mpge", "gasoline_gallons_per_mile"]],
        on="class",
        how="left",
    )
    df["included_in_gasoline_tax_revenue"] = df["class"].isin(GASOLINE_TAXABLE_CLASSES)
    df["excluded_reason"] = np.select(
        [
            df["class"].eq(DIESEL_CLASS),
            df["class"].eq(EV_CLASS),
            df["included_in_gasoline_tax_revenue"],
        ],
        [
            "Excluded: diesel is not gasoline-tax revenue.",
            "Excluded: BEV gasoline gallons are zero.",
            "Included: gasoline-taxable fuel use.",
        ],
        default="Excluded from gasoline-tax revenue.",
    )
    df["modeled_gasoline_gallons"] = np.where(
        df["included_in_gasoline_tax_revenue"],
        df["estimated_vmt"] * df["gasoline_gallons_per_mile"],
        0.0,
    )
    df["modeled_state_gasoline_tax_revenue"] = df["modeled_gasoline_gallons"] * state_gas_tax_rate
    class_revenue = df[
        [
            "year",
            "vmt_method_id",
            "vmt_method_name",
            "class",
            "estimated_vmt",
            "mpg_or_mpge",
            "gasoline_gallons_per_mile",
            "included_in_gasoline_tax_revenue",
            "excluded_reason",
            "modeled_gasoline_gallons",
            "modeled_state_gasoline_tax_revenue",
        ]
    ].copy()

    gas_gpm = float(efficiency.loc[efficiency["class"].eq("Gasoline"), "gasoline_gallons_per_mile"].iloc[0])
    grouped = df.groupby(["year", "vmt_method_id", "vmt_method_name"], as_index=False).agg(
        total_vmt=("estimated_vmt", "sum"),
        bev_vmt=("estimated_vmt", lambda s: s[df.loc[s.index, "class"].eq(EV_CLASS)].sum()),
        hybrid_vmt=("estimated_vmt", lambda s: s[df.loc[s.index, "class"].eq("Hybrid")].sum()),
        gasoline_taxable_vmt=("estimated_vmt", lambda s: s[df.loc[s.index, "included_in_gasoline_tax_revenue"]].sum()),
        modeled_gasoline_gallons=("modeled_gasoline_gallons", "sum"),
        modeled_state_gasoline_tax_revenue=("modeled_state_gasoline_tax_revenue", "sum"),
    )
    grouped["state_gas_tax_rate"] = state_gas_tax_rate
    grouped["counterfactual_all_ice_gallons"] = grouped["total_vmt"] * gas_gpm
    grouped["counterfactual_all_ice_state_revenue"] = grouped["counterfactual_all_ice_gallons"] * state_gas_tax_rate
    grouped["revenue_gap_vs_all_ice"] = (
        grouped["counterfactual_all_ice_state_revenue"]
        - grouped["modeled_state_gasoline_tax_revenue"]
    )
    grouped["uniform_gap_filling_ruc_cents_per_mile"] = (
        grouped["revenue_gap_vs_all_ice"] / grouped["total_vmt"] * 100
    )
    grouped["ev_only_gap_filling_ruc_cents_per_mile"] = np.where(
        grouped["bev_vmt"] > 0,
        grouped["revenue_gap_vs_all_ice"] / grouped["bev_vmt"] * 100,
        np.nan,
    )
    grouped["clean_vehicle_gap_filling_ruc_cents_per_mile"] = np.where(
        (grouped["bev_vmt"] + grouped["hybrid_vmt"]) > 0,
        grouped["revenue_gap_vs_all_ice"] / (grouped["bev_vmt"] + grouped["hybrid_vmt"]) * 100,
        np.nan,
    )
    grouped["full_replacement_ruc_cents_per_mile"] = (
        grouped["counterfactual_all_ice_state_revenue"] / grouped["total_vmt"] * 100
    )
    grouped["cdtfa_comparison_fiscal_year"] = (
        str(int(latest_cdtfa["fiscal_year_from"])) + "-" + str(int(latest_cdtfa["fiscal_year_to"]))
    )
    grouped["cdtfa_taxable_gasoline_gallons"] = latest_cdtfa["cdtfa_taxable_gasoline_gallons"]
    grouped["cdtfa_state_gas_tax_rate"] = latest_cdtfa["cdtfa_state_gas_tax_rate"]
    grouped["cdtfa_observed_gasoline_revenue"] = latest_cdtfa["cdtfa_observed_gasoline_revenue"]
    grouped["modeled_vs_cdtfa_revenue_difference"] = (
        grouped["modeled_state_gasoline_tax_revenue"] - grouped["cdtfa_observed_gasoline_revenue"]
    )
    grouped["modeled_vs_cdtfa_revenue_pct_difference"] = (
        grouped["modeled_vs_cdtfa_revenue_difference"] / grouped["cdtfa_observed_gasoline_revenue"]
    )
    grouped["modeled_vs_cdtfa_gallons_difference"] = (
        grouped["modeled_gasoline_gallons"] - grouped["cdtfa_taxable_gasoline_gallons"]
    )
    grouped["modeled_vs_cdtfa_gallons_pct_difference"] = (
        grouped["modeled_vs_cdtfa_gallons_difference"] / grouped["cdtfa_taxable_gasoline_gallons"]
    )

    revenue_cols = [
        "year",
        "vmt_method_id",
        "vmt_method_name",
        "state_gas_tax_rate",
        "gasoline_taxable_vmt",
        "modeled_gasoline_gallons",
        "modeled_state_gasoline_tax_revenue",
        "cdtfa_comparison_fiscal_year",
        "cdtfa_taxable_gasoline_gallons",
        "cdtfa_state_gas_tax_rate",
        "cdtfa_observed_gasoline_revenue",
        "modeled_vs_cdtfa_revenue_difference",
        "modeled_vs_cdtfa_revenue_pct_difference",
        "modeled_vs_cdtfa_gallons_difference",
        "modeled_vs_cdtfa_gallons_pct_difference",
    ]
    scenario_cols = [
        "year",
        "vmt_method_id",
        "vmt_method_name",
        "total_vmt",
        "bev_vmt",
        "hybrid_vmt",
        "modeled_state_gasoline_tax_revenue",
        "counterfactual_all_ice_gallons",
        "counterfactual_all_ice_state_revenue",
        "revenue_gap_vs_all_ice",
        "uniform_gap_filling_ruc_cents_per_mile",
        "ev_only_gap_filling_ruc_cents_per_mile",
        "clean_vehicle_gap_filling_ruc_cents_per_mile",
        "full_replacement_ruc_cents_per_mile",
    ]
    revenue = grouped[revenue_cols].copy()
    scenarios = grouped[scenario_cols].copy()

    counterfactual = grouped[
        [
            "year",
            "vmt_method_id",
            "vmt_method_name",
            "total_vmt",
            "state_gas_tax_rate",
            "counterfactual_all_ice_gallons",
            "counterfactual_all_ice_state_revenue",
            "full_replacement_ruc_cents_per_mile",
        ]
    ].copy()

    checks = build_validation_checks(vmt, class_revenue, revenue, scenarios)
    return class_revenue, revenue, counterfactual, scenarios, checks


def build_validation_checks(
    vmt: pd.DataFrame,
    class_revenue: pd.DataFrame,
    revenue: pd.DataFrame,
    scenarios: pd.DataFrame,
) -> pd.DataFrame:
    checks = []
    for method_id, group in vmt.groupby("vmt_method_id"):
        total = float(group["estimated_vmt"].sum())
        reported = float(group["total_vmt"].iloc[0])
        checks.append(
            {
                "check": "class_vmt_sums_to_method_total",
                "vmt_method_id": method_id,
                "status": "pass" if abs(total - reported) < 1 else "review",
                "detail": f"class sum {total:.3f}; reported total {reported:.3f}",
            }
        )

    diesel_revenue = class_revenue[class_revenue["class"].eq(DIESEL_CLASS)]["modeled_state_gasoline_tax_revenue"].abs().max()
    checks.append(
        {
            "check": "diesel_excluded_from_gasoline_tax_revenue",
            "vmt_method_id": "all",
            "status": "pass" if diesel_revenue == 0 else "review",
            "detail": f"maximum diesel gasoline-tax revenue = {diesel_revenue:.6f}",
        }
    )

    bev_gallons = class_revenue[class_revenue["class"].eq(EV_CLASS)]["modeled_gasoline_gallons"].abs().max()
    checks.append(
        {
            "check": "bev_gasoline_gallons_zero",
            "vmt_method_id": "all",
            "status": "pass" if bev_gallons == 0 else "review",
            "detail": f"maximum BEV modeled gasoline gallons = {bev_gallons:.6f}",
        }
    )

    implied_revenue = revenue["modeled_gasoline_gallons"] * revenue["state_gas_tax_rate"]
    max_revenue_gap = float((implied_revenue - revenue["modeled_state_gasoline_tax_revenue"]).abs().max())
    checks.append(
        {
            "check": "revenue_equals_gallons_times_tax_rate",
            "vmt_method_id": "all",
            "status": "pass" if max_revenue_gap < 1 else "review",
            "detail": f"maximum formula gap = ${max_revenue_gap:.6f}",
        }
    )

    ruc_cols = [
        "uniform_gap_filling_ruc_cents_per_mile",
        "ev_only_gap_filling_ruc_cents_per_mile",
        "clean_vehicle_gap_filling_ruc_cents_per_mile",
        "full_replacement_ruc_cents_per_mile",
    ]
    finite = scenarios[ruc_cols].replace([np.inf, -np.inf], np.nan).notna().all().all()
    checks.append(
        {
            "check": "ruc_rates_are_cents_per_mile_and_defined",
            "vmt_method_id": "all",
            "status": "pass" if finite else "review",
            "detail": "RUC output columns are multiplied by 100 and labeled cents_per_mile.",
        }
    )

    has_cdtfa = revenue["cdtfa_observed_gasoline_revenue"].notna().all()
    checks.append(
        {
            "check": "modeled_revenue_compared_to_cdtfa",
            "vmt_method_id": "all",
            "status": "pass" if has_cdtfa else "review",
            "detail": "Latest CDTFA observed gasoline revenue is included for each method.",
        }
    )
    return pd.DataFrame(checks)


def write_outputs(
    vmt: pd.DataFrame,
    method_summary: pd.DataFrame,
    class_revenue: pd.DataFrame,
    revenue: pd.DataFrame,
    counterfactual: pd.DataFrame,
    scenarios: pd.DataFrame,
    checks: pd.DataFrame,
) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    vmt.to_csv(DATA_DIR / "phase2_vmt_optimized_by_method_class.csv", index=False)
    method_summary.to_csv(DATA_DIR / "phase2_vmt_method_summary.csv", index=False)
    class_revenue.to_csv(DATA_DIR / "phase2_gasoline_tax_revenue_by_class.csv", index=False)
    revenue.to_csv(DATA_DIR / "phase2_gasoline_tax_revenue_summary.csv", index=False)
    counterfactual.to_csv(DATA_DIR / "phase2_counterfactual_all_ice_baseline.csv", index=False)
    scenarios.to_csv(DATA_DIR / "phase2_counterfactual_ruc_scenarios.csv", index=False)
    checks.to_csv(DATA_DIR / "phase2_validation_checks.csv", index=False)


def make_vmt_pivot(vmt: pd.DataFrame) -> pd.DataFrame:
    pivot = vmt.pivot_table(
        index="class",
        columns="vmt_method_name",
        values="estimated_vmt",
        aggfunc="sum",
    ).reindex(CLASS_ORDER)
    return pivot


def write_doc(
    vmt: pd.DataFrame,
    method_summary: pd.DataFrame,
    revenue: pd.DataFrame,
    scenarios: pd.DataFrame,
    checks: pd.DataFrame,
) -> None:
    emfac_id = "method2_carb_emfac_statewide"
    best_rev = revenue[revenue["vmt_method_id"].eq(emfac_id)].iloc[0]
    best_scenario = scenarios[scenarios["vmt_method_id"].eq(emfac_id)].iloc[0]
    vmt_pivot = make_vmt_pivot(vmt)

    lines = [
        "# VMT Optimization And Gasoline-Tax Revenue Model",
        "",
        "## Plain-English Summary",
        "",
        "This deliverable has two parts.",
        "",
        "**Part 1 finishes the VMT data work.** The VMT methods are organized side by side so the baseline, EMFAC statewide method, county spatial method, grid spatial method, and multiplier sensitivity method can be compared cleanly.",
        "",
        "**Part 2 uses the optimized VMT data to calculate gasoline-tax revenue without diesel.** Diesel remains in the VMT comparison, but it is excluded from gasoline-tax revenue. Battery electric vehicles also produce zero gasoline gallons.",
        "",
        "The main chain is:",
        "",
        "```text",
        "VMT by class -> gasoline gallons -> gasoline-tax revenue -> counterfactual baseline -> RUC rate",
        "```",
        "",
        "## Part 1: VMT Method Results",
        "",
        "| Class | Method 1 Baseline | Method 2 EMFAC | Method 3 County Spatial | Method 4 Grid Spatial | Method 5 Multiplier |",
        "|---|---:|---:|---:|---:|---:|",
    ]

    method_cols = {
        "Method 1 Baseline": "Method 1: equal annual miles / vehicle-share baseline",
        "Method 2 EMFAC": "Method 2: CARB EMFAC statewide class VMT",
        "Method 3 County Spatial": "Method 3: county spatial VMT, Caltrans/HPMS + DMV",
        "Method 4 Grid Spatial": "Method 4: grid spatial VMT, Caltrans traffic + DMV",
        "Method 5 Multiplier": "Method 5: mileage multiplier sensitivity",
    }
    for vehicle_class in CLASS_ORDER:
        vals = []
        for col in method_cols.values():
            vals.append(miles_b(float(vmt_pivot.loc[vehicle_class, col])))
        lines.append(f"| {vehicle_class} | " + " | ".join(vals) + " |")

    lines.extend(
        [
            "",
            "## VMT Method Judgment",
            "",
            "| Method | Best use | Rating | Why | Limitation |",
            "|---|---|---|---|---|",
        ]
    )
    for _, row in method_summary.iterrows():
        lines.append(
            f"| {row['vmt_method_name']} | {row['best_use']} | {row['rating']} | {row['pros']} | {row['cons']} |"
        )

    lines.extend(
        [
            "",
            "Research takeaway: DMV vehicle counts are not the same thing as miles driven. EMFAC changes results because it estimates activity by class, while the spatial methods answer where VMT happens.",
            "",
            "Best current framing:",
            "",
            "- Use **EMFAC** for the strongest statewide class VMT split.",
            "- Use **county spatial** for the cleanest spatial report method.",
            "- Use **grid spatial** when a detailed map/grid output is needed.",
            "- Keep the equal-miles baseline as the transparent comparison.",
            "- Keep the multiplier method as sensitivity only.",
            "",
            "Best future upgrade: combine EMFAC statewide class totals with county/grid spatial VMT using raking/IPF. That would preserve local geography while matching CARB's statewide class activity totals.",
            "",
            "## Part 2: Gasoline-Tax Revenue Without Diesel",
            "",
            "Diesel is excluded from gasoline-tax revenue. The gasoline-tax calculation includes only Gasoline, Hybrid/PHEV gasoline use, and Other as the gasoline-taxable fallback bucket.",
            "",
            "Formula:",
            "",
            "```text",
            "modeled gasoline gallons =",
            "Gasoline VMT * gasoline gallons/mile",
            "+ Hybrid VMT * hybrid gallons/mile",
            "+ Other VMT * other gallons/mile",
            "```",
            "",
            "```text",
            "modeled gasoline-tax revenue = modeled gasoline gallons * state gasoline tax rate",
            "```",
            "",
            "| VMT method | Modeled gasoline gallons | Modeled state gas revenue | CDTFA comparison year | CDTFA observed revenue | Difference | Percent difference |",
            "|---|---:|---:|---|---:|---:|---:|",
        ]
    )
    for _, row in revenue.iterrows():
        lines.append(
            f"| {row['vmt_method_name']} | {gallons_b(row['modeled_gasoline_gallons'])} | "
            f"{money_b(row['modeled_state_gasoline_tax_revenue'])} | FY {row['cdtfa_comparison_fiscal_year']} | "
            f"{money_b(row['cdtfa_observed_gasoline_revenue'])} | {money_b(row['modeled_vs_cdtfa_revenue_difference'])} | "
            f"{row['modeled_vs_cdtfa_revenue_pct_difference']:.1%} |"
        )

    lines.extend(
        [
            "",
            "Important caveat: the model is a 2026 modeled calendar-year estimate, while the CDTFA comparison row is the latest available fiscal-year gasoline revenue. This is a validation comparison, not a perfect same-year match.",
            "",
            "## Counterfactual And RUC Scenarios",
            "",
            "Counterfactual baseline: assume all VMT is driven by gasoline ICE vehicles. This becomes the revenue target.",
            "",
            "```text",
            "counterfactual all-ICE revenue = total VMT * gasoline gallons/mile * gas tax rate",
            "```",
            "",
            "| VMT method | Current modeled gas revenue | All-ICE revenue target | Gap | Uniform gap RUC | EV-only gap RUC | Clean-vehicle gap RUC | Full replacement RUC |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for _, row in scenarios.iterrows():
        lines.append(
            f"| {row['vmt_method_name']} | {money_b(row['modeled_state_gasoline_tax_revenue'])} | "
            f"{money_b(row['counterfactual_all_ice_state_revenue'])} | {money_b(row['revenue_gap_vs_all_ice'])} | "
            f"{cents_per_mile(row['uniform_gap_filling_ruc_cents_per_mile'])} c/mi | "
            f"{cents_per_mile(row['ev_only_gap_filling_ruc_cents_per_mile'])} c/mi | "
            f"{cents_per_mile(row['clean_vehicle_gap_filling_ruc_cents_per_mile'])} c/mi | "
            f"{cents_per_mile(row['full_replacement_ruc_cents_per_mile'])} c/mi |"
        )

    lines.extend(
        [
            "",
            "## Recommended Headline Result",
            "",
            "Use EMFAC as the main statewide result:",
            "",
            f"- Modeled 2026 gasoline-tax revenue, diesel excluded: **{money_b(best_rev['modeled_state_gasoline_tax_revenue'])}**.",
            f"- Counterfactual all-ICE revenue target: **{money_b(best_scenario['counterfactual_all_ice_state_revenue'])}**.",
            f"- Revenue gap: **{money_b(best_scenario['revenue_gap_vs_all_ice'])}**.",
            f"- Uniform gap-filling RUC: **{cents_per_mile(best_scenario['uniform_gap_filling_ruc_cents_per_mile'])} cents/mile**.",
            f"- EV-only gap-filling RUC: **{cents_per_mile(best_scenario['ev_only_gap_filling_ruc_cents_per_mile'])} cents/mile**.",
            f"- Full replacement RUC if gas tax is removed: **{cents_per_mile(best_scenario['full_replacement_ruc_cents_per_mile'])} cents/mile**.",
            "",
            "## Plain-English Explanation",
            "",
            "Vehicles are not the same as miles. DMV tells us how many vehicles exist, but VMT tells us how much they drive. Miles are not the same as gallons, because high-MPG vehicles can drive the same distance while using less fuel. Gallons are what produce gasoline-tax revenue. EVs drive miles but produce zero gasoline gallons. That is why the gas tax becomes less connected to road use as vehicles get more efficient or electric.",
            "",
            "## Validation Checks",
            "",
            "| Check | Status | Detail |",
            "|---|---|---|",
        ]
    )
    for _, row in checks.iterrows():
        lines.append(f"| {row['check']} | {row['status']} | {row['detail']} |")

    lines.extend(
        [
            "",
            "## Output Files",
            "",
            "- `data/processed/phase2_vmt_optimized_by_method_class.csv`",
            "- `data/processed/phase2_vmt_method_summary.csv`",
            "- `data/processed/phase2_gasoline_tax_revenue_by_class.csv`",
            "- `data/processed/phase2_gasoline_tax_revenue_summary.csv`",
            "- `data/processed/phase2_counterfactual_all_ice_baseline.csv`",
            "- `data/processed/phase2_counterfactual_ruc_scenarios.csv`",
            "- `data/processed/phase2_validation_checks.csv`",
        ]
    )
    DOC_PATH.write_text("\n".join(lines) + "\n")


def main() -> None:
    vmt, method_summary = build_vmt_methods()
    class_revenue, revenue, counterfactual, scenarios, checks = build_revenue_outputs(vmt)
    write_outputs(vmt, method_summary, class_revenue, revenue, counterfactual, scenarios, checks)
    write_doc(vmt, method_summary, revenue, scenarios, checks)
    print(f"Wrote {DOC_PATH}")
    print("Wrote phase 2 CSV outputs in data/processed")


if __name__ == "__main__":
    main()
