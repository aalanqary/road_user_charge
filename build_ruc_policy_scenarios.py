from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


DATA_DIR = Path("data/processed")
DOC_PATH = Path("docs/RUC_RESULTS_AND_FINDINGS_TRACKER.md")
YEAR = 2026

GAS_TAXABLE_CLASSES = ["Gasoline", "Hybrid", "Other"]
CLASS_ORDER = ["Gasoline", "Diesel", "Hybrid", "Battery Electric", "Other"]


def money_b(value: float) -> str:
    return f"${value / 1e9:.2f}B"


def miles_b(value: float) -> str:
    return f"{value / 1e9:.2f}B"


def cpm(value: float) -> str:
    return f"{value:.3f}"


def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    vmt = pd.read_csv(DATA_DIR / "phase2_vmt_optimized_by_method_class.csv")
    eff = pd.read_csv(DATA_DIR / "efficiency_by_class_weighted.csv")
    tax = pd.read_csv(DATA_DIR / "tax_rates_by_year.csv")
    return vmt, eff, tax


def build_class_level(vmt: pd.DataFrame, eff: pd.DataFrame, tax: pd.DataFrame) -> pd.DataFrame:
    state_gas_tax = float(tax.loc[tax["year"].eq(YEAR), "state_gas_tax_per_gal"].iloc[0])
    state_diesel_tax = float(tax.loc[tax["year"].eq(YEAR), "state_diesel_tax_per_gal"].iloc[0])
    df = vmt.merge(eff[["class", "mpg_or_mpge", "gasoline_gallons_per_mile"]], on="class", how="left")
    df["state_gas_tax_rate"] = state_gas_tax
    df["state_diesel_tax_rate"] = state_diesel_tax
    df["is_gas_taxable"] = df["class"].isin(GAS_TAXABLE_CLASSES)
    df["current_gasoline_gallons"] = np.where(
        df["is_gas_taxable"],
        df["estimated_vmt"] * df["gasoline_gallons_per_mile"],
        0.0,
    )
    df["current_gasoline_tax_revenue"] = df["current_gasoline_gallons"] * state_gas_tax
    df["diesel_gallons"] = np.where(
        df["class"].eq("Diesel"),
        df["estimated_vmt"] * df["gasoline_gallons_per_mile"],
        0.0,
    )
    df["diesel_tax_revenue"] = df["diesel_gallons"] * state_diesel_tax
    df["current_fuel_tax_with_diesel"] = df["current_gasoline_tax_revenue"] + df["diesel_tax_revenue"]
    df["current_fuel_tax_cents_per_mile"] = np.where(
        df["estimated_vmt"] > 0,
        df["current_fuel_tax_with_diesel"] / df["estimated_vmt"] * 100,
        0.0,
    )
    gas_gpm = float(eff.loc[eff["class"].eq("Gasoline"), "gasoline_gallons_per_mile"].iloc[0])
    df["gasoline_ice_target_cents_per_mile"] = gas_gpm * state_gas_tax * 100
    df["equalization_ruc_cents_per_mile"] = np.maximum(
        df["gasoline_ice_target_cents_per_mile"] - df["current_fuel_tax_cents_per_mile"],
        0.0,
    )
    df["equalization_ruc_revenue"] = df["equalization_ruc_cents_per_mile"] / 100 * df["estimated_vmt"]
    return df


def build_scenarios(class_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    detail_rows = []
    for (method_id, method_name), group in class_df.groupby(["vmt_method_id", "vmt_method_name"]):
        total_vmt = float(group["estimated_vmt"].sum())
        gas_revenue = float(group["current_gasoline_tax_revenue"].sum())
        fuel_revenue_with_diesel = float(group["current_fuel_tax_with_diesel"].sum())
        all_ice_target = float(total_vmt * group["gasoline_ice_target_cents_per_mile"].iloc[0] / 100)
        gap = all_ice_target - gas_revenue
        bev_vmt = float(group.loc[group["class"].eq("Battery Electric"), "estimated_vmt"].sum())
        hybrid_vmt = float(group.loc[group["class"].eq("Hybrid"), "estimated_vmt"].sum())
        diesel_vmt = float(group.loc[group["class"].eq("Diesel"), "estimated_vmt"].sum())
        clean_vmt = bev_vmt + hybrid_vmt
        non_gasoline_vmt = float(group.loc[~group["class"].eq("Gasoline"), "estimated_vmt"].sum())

        scenario_specs = [
            {
                "scenario_id": "current_gas_tax_only",
                "scenario_name": "Current gasoline tax only, diesel excluded",
                "charge_base": "No RUC; current gas tax revenue only.",
                "revenue_target": gas_revenue,
                "revenue_raised": gas_revenue,
                "ruc_cents_per_mile": 0.0,
                "notes": "This is the current modeled gasoline-tax revenue, not a new charge.",
            },
            {
                "scenario_id": "gap_uniform_all_vehicles",
                "scenario_name": "Gas tax stays; all vehicles fill gap",
                "charge_base": "All VMT",
                "revenue_target": all_ice_target,
                "revenue_raised": gap,
                "ruc_cents_per_mile": gap / total_vmt * 100,
                "notes": "Lowest gap-filling rate because it spreads the gap over every mile.",
            },
            {
                "scenario_id": "gap_bev_only",
                "scenario_name": "Gas tax stays; BEVs only fill gap",
                "charge_base": "BEV VMT",
                "revenue_target": all_ice_target,
                "revenue_raised": gap,
                "ruc_cents_per_mile": gap / bev_vmt * 100 if bev_vmt else np.nan,
                "notes": "High rate because the gap is spread only over EV miles.",
            },
            {
                "scenario_id": "gap_bev_hybrid",
                "scenario_name": "Gas tax stays; BEV + hybrid fill gap",
                "charge_base": "BEV + Hybrid VMT",
                "revenue_target": all_ice_target,
                "revenue_raised": gap,
                "ruc_cents_per_mile": gap / clean_vmt * 100 if clean_vmt else np.nan,
                "notes": "Clean-vehicle scenario; lower than EV-only because hybrids add miles to the base.",
            },
            {
                "scenario_id": "gap_non_gasoline_classes",
                "scenario_name": "Gas tax stays; all non-gasoline classes fill gap",
                "charge_base": "Diesel + Hybrid + BEV + Other VMT",
                "revenue_target": all_ice_target,
                "revenue_raised": gap,
                "ruc_cents_per_mile": gap / non_gasoline_vmt * 100 if non_gasoline_vmt else np.nan,
                "notes": "Smart sensitivity: charges the classes that are not plain gasoline, including diesel.",
            },
            {
                "scenario_id": "full_replacement_all_vmt",
                "scenario_name": "Remove gas tax; full RUC replaces target",
                "charge_base": "All VMT",
                "revenue_target": all_ice_target,
                "revenue_raised": all_ice_target,
                "ruc_cents_per_mile": all_ice_target / total_vmt * 100,
                "notes": "If gasoline tax disappears, every mile pays the replacement rate.",
            },
            {
                "scenario_id": "fuel_tax_equalization_all_classes",
                "scenario_name": "Smart scenario: equalize payment to gasoline ICE per mile",
                "charge_base": "Class-specific RUC by underpayment",
                "revenue_target": all_ice_target,
                "revenue_raised": float(group["equalization_ruc_revenue"].sum()),
                "ruc_cents_per_mile": np.nan,
                "notes": "Each class pays only the supplement needed to match gasoline ICE tax per mile.",
            },
        ]

        for spec in scenario_specs:
            rows.append(
                {
                    "year": YEAR,
                    "vmt_method_id": method_id,
                    "vmt_method_name": method_name,
                    "scenario_id": spec["scenario_id"],
                    "scenario_name": spec["scenario_name"],
                    "charge_base": spec["charge_base"],
                    "current_gasoline_tax_revenue_no_diesel": gas_revenue,
                    "current_fuel_tax_revenue_with_diesel": fuel_revenue_with_diesel,
                    "all_ice_revenue_target": all_ice_target,
                    "revenue_gap_vs_gasoline_tax_only": gap,
                    "scenario_revenue_raised": spec["revenue_raised"],
                    "ruc_cents_per_mile": spec["ruc_cents_per_mile"],
                    "notes": spec["notes"],
                }
            )

        for _, row in group.iterrows():
            detail_rows.append(
                {
                    "year": YEAR,
                    "vmt_method_id": method_id,
                    "vmt_method_name": method_name,
                    "class": row["class"],
                    "estimated_vmt": row["estimated_vmt"],
                    "current_fuel_tax_cents_per_mile": row["current_fuel_tax_cents_per_mile"],
                    "gasoline_ice_target_cents_per_mile": row["gasoline_ice_target_cents_per_mile"],
                    "equalization_ruc_cents_per_mile": row["equalization_ruc_cents_per_mile"],
                    "equalization_ruc_revenue": row["equalization_ruc_revenue"],
                }
            )

    return pd.DataFrame(rows), pd.DataFrame(detail_rows)


def write_doc(class_df: pd.DataFrame, scenarios: pd.DataFrame, equalization: pd.DataFrame) -> None:
    emfac_id = "method2_carb_emfac_statewide"
    emfac_scenarios = scenarios[scenarios["vmt_method_id"].eq(emfac_id)].copy()
    emfac_eq = equalization[equalization["vmt_method_id"].eq(emfac_id)].copy()
    current = emfac_scenarios[emfac_scenarios["scenario_id"].eq("current_gas_tax_only")].iloc[0]
    gap_uniform = emfac_scenarios[emfac_scenarios["scenario_id"].eq("gap_uniform_all_vehicles")].iloc[0]
    full = emfac_scenarios[emfac_scenarios["scenario_id"].eq("full_replacement_all_vmt")].iloc[0]

    lines = [
        "# RUC Results And Findings Tracker",
        "",
        "This is the living tracker for the VMT, gas-tax revenue, and RUC scenario work. Update this doc whenever a new method, result, assumption, or finding is added.",
        "",
        "## Current Research Question",
        "",
        "Given current VMT and current fleet fuel efficiency, what cents-per-mile Road User Charge should California charge?",
        "",
        "The answer depends on the policy design:",
        "",
        "- If the gas tax stays, RUC can fill only the revenue gap.",
        "- If only EVs pay, the rate is high because the charge base is small.",
        "- If all vehicles pay, the rate is low because the charge base is all VMT.",
        "- If the gas tax is removed, the RUC must replace the whole target revenue.",
        "- A smarter design can equalize each class to the gasoline ICE tax paid per mile.",
        "",
        "## Method Used",
        "",
        "1. Use VMT by class from each VMT method.",
        "2. Use weighted California fuel efficiency by class.",
        "3. Calculate current gasoline-tax revenue without diesel:",
        "",
        "```text",
        "Gasoline VMT * gasoline gallons/mile * gasoline tax rate",
        "+ Hybrid VMT * hybrid gallons/mile * gasoline tax rate",
        "+ Other VMT * other gallons/mile * gasoline tax rate",
        "```",
        "",
        "4. Set the counterfactual revenue target:",
        "",
        "```text",
        "All-ICE target = total VMT * gasoline gallons/mile * gasoline tax rate",
        "```",
        "",
        "5. Calculate the gap:",
        "",
        "```text",
        "Gap = all-ICE target - current gasoline-tax revenue",
        "```",
        "",
        "6. Divide the gap by different mileage bases to get cents per mile.",
        "",
        "## Headline Result Using EMFAC",
        "",
        f"- Current gasoline-tax revenue without diesel: **{money_b(current['current_gasoline_tax_revenue_no_diesel'])}**.",
        f"- All-ICE counterfactual target: **{money_b(current['all_ice_revenue_target'])}**.",
        f"- Revenue gap: **{money_b(current['revenue_gap_vs_gasoline_tax_only'])}**.",
        f"- If all vehicles fill the gap: **{cpm(gap_uniform['ruc_cents_per_mile'])} cents/mile**.",
        f"- If gas tax is removed and RUC replaces the whole target: **{cpm(full['ruc_cents_per_mile'])} cents/mile**.",
        "",
        "## Scenario Results By VMT Method",
        "",
        "| VMT Method | Current Gas Revenue, No Diesel | Target | Gap | All Vehicles Fill Gap | BEV Only Fill Gap | BEV + Hybrid Fill Gap | Non-Gasoline Classes Fill Gap | Full Replacement RUC |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method_name, group in scenarios.groupby("vmt_method_name", sort=False):
        by_id = group.set_index("scenario_id")
        lines.append(
            f"| {method_name} | {money_b(by_id.loc['current_gas_tax_only', 'current_gasoline_tax_revenue_no_diesel'])} | "
            f"{money_b(by_id.loc['current_gas_tax_only', 'all_ice_revenue_target'])} | "
            f"{money_b(by_id.loc['current_gas_tax_only', 'revenue_gap_vs_gasoline_tax_only'])} | "
            f"{cpm(by_id.loc['gap_uniform_all_vehicles', 'ruc_cents_per_mile'])} c/mi | "
            f"{cpm(by_id.loc['gap_bev_only', 'ruc_cents_per_mile'])} c/mi | "
            f"{cpm(by_id.loc['gap_bev_hybrid', 'ruc_cents_per_mile'])} c/mi | "
            f"{cpm(by_id.loc['gap_non_gasoline_classes', 'ruc_cents_per_mile'])} c/mi | "
            f"{cpm(by_id.loc['full_replacement_all_vmt', 'ruc_cents_per_mile'])} c/mi |"
        )

    lines.extend(
        [
            "",
            "## Smart Scenario: Fuel-Tax Equalization",
            "",
            "Instead of charging one flat gap-filling rate, this scenario asks: how much extra should each class pay so every class pays the same per mile as a gasoline ICE vehicle?",
            "",
            "For 2026, the gasoline ICE target is:",
            "",
            f"```text\n{cpm(emfac_eq['gasoline_ice_target_cents_per_mile'].iloc[0])} cents/mile\n```",
            "",
        "Using EMFAC VMT, the class-specific supplements are:",
            "",
            "| Class | Current fuel tax paid per mile | Equalization RUC supplement |",
            "|---|---:|---:|",
        ]
    )
    for vehicle_class in CLASS_ORDER:
        row = emfac_eq[emfac_eq["class"].eq(vehicle_class)].iloc[0]
        lines.append(
            f"| {vehicle_class} | {cpm(row['current_fuel_tax_cents_per_mile'])} c/mi | "
            f"{cpm(row['equalization_ruc_cents_per_mile'])} c/mi |"
        )

    lines.extend(
        [
            "",
            "Interpretation: this is a fairness-style RUC. It does not just fill a budget gap; it makes every class pay the same per mile as the gasoline ICE benchmark, after accounting for fuel tax already paid.",
            "",
            "Important distinction: the CDTFA comparison is gasoline-only, but this equalization scenario is a broader fuel-tax-plus-RUC design. It counts diesel's existing diesel-tax payment and then adds only the supplement needed to reach the gasoline ICE cents-per-mile benchmark.",
            "",
            "| VMT Method | Current fuel tax with diesel | Equalization RUC raised | Total after equalization | Target |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    eq_scenario = scenarios[scenarios["scenario_id"].eq("fuel_tax_equalization_all_classes")]
    for _, row in eq_scenario.iterrows():
        total_after = row["current_fuel_tax_revenue_with_diesel"] + row["scenario_revenue_raised"]
        lines.append(
            f"| {row['vmt_method_name']} | {money_b(row['current_fuel_tax_revenue_with_diesel'])} | "
            f"{money_b(row['scenario_revenue_raised'])} | {money_b(total_after)} | {money_b(row['all_ice_revenue_target'])} |"
        )

    lines.extend(
        [
            "",
            "## Main Findings So Far",
            "",
            "- The best statewide VMT method is still EMFAC because it estimates class activity, not just registrations.",
            "- The gas-tax-only revenue estimate should exclude diesel when comparing to CDTFA gasoline revenue.",
            "- The all-vehicle gap-filling RUC is small because the gap is spread across all VMT.",
            "- The EV-only RUC is much higher because EV miles are a small denominator.",
            "- The full replacement RUC is the same across VMT methods when total VMT and gasoline MPG are held constant.",
            "- The smarter equalization scenario is useful because it connects the rate to fairness per mile, not just total revenue replacement.",
            "",
            "## Output Files",
            "",
            "- `data/processed/ruc_policy_scenarios_by_method.csv`",
            "- `data/processed/ruc_policy_equalization_by_class.csv`",
            "- `docs/RUC_RESULTS_AND_FINDINGS_TRACKER.md`",
        ]
    )
    DOC_PATH.write_text("\n".join(lines) + "\n")


def main() -> None:
    vmt, eff, tax = load_inputs()
    class_df = build_class_level(vmt, eff, tax)
    scenarios, equalization = build_scenarios(class_df)
    scenarios.to_csv(DATA_DIR / "ruc_policy_scenarios_by_method.csv", index=False)
    equalization.to_csv(DATA_DIR / "ruc_policy_equalization_by_class.csv", index=False)
    write_doc(class_df, scenarios, equalization)
    print(f"Wrote {DATA_DIR / 'ruc_policy_scenarios_by_method.csv'}")
    print(f"Wrote {DATA_DIR / 'ruc_policy_equalization_by_class.csv'}")
    print(f"Wrote {DOC_PATH}")


if __name__ == "__main__":
    main()
