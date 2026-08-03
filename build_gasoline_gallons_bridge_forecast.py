from __future__ import annotations

from pathlib import Path

import pandas as pd


DATA_DIR = Path("data/processed")
OUT_PATH = DATA_DIR / "gasoline_gallons_bridge_forecast_2025_2026.csv"
DETAIL_PATH = DATA_DIR / "gasoline_gallons_bridge_forecast_class_detail.csv"

GAS_TAXABLE_CLASSES = ["Gasoline", "Hybrid", "Other"]
CDTFA_FY_2024_2025_GALLONS = 13_336_440_000.0
FY_2025_2026_GAS_TAX_RATE = 0.612


def fiscal_year_class_table(start_year: int, end_year: int) -> pd.DataFrame:
    vmt = pd.read_csv("reports/ruc_summary/data/vmt_by_class.csv")
    efficiency = pd.read_csv(DATA_DIR / "efficiency_by_class_weighted.csv")
    annual = vmt[vmt["year"].isin([start_year, end_year])][["year", "class", "estimated_vmt"]]
    fiscal = annual.groupby("class", as_index=False)["estimated_vmt"].mean()
    fiscal = fiscal.merge(
        efficiency[["class", "mpg_or_mpge", "gasoline_gallons_per_mile"]],
        on="class",
        how="left",
    )
    fiscal["fiscal_year"] = f"{start_year}-{end_year}"
    fiscal["included_in_gasoline_taxable_base"] = fiscal["class"].isin(GAS_TAXABLE_CLASSES)
    fiscal["modeled_gasoline_gallons"] = (
        fiscal["estimated_vmt"]
        * fiscal["gasoline_gallons_per_mile"]
        * fiscal["included_in_gasoline_taxable_base"]
    )
    return fiscal


def summarize_fiscal_year(df: pd.DataFrame) -> dict[str, float | str]:
    taxable = df[df["included_in_gasoline_taxable_base"]].copy()
    taxable_vmt = float(taxable["estimated_vmt"].sum())
    modeled_gallons = float(taxable["modeled_gasoline_gallons"].sum())
    weighted_gpm = modeled_gallons / taxable_vmt
    return {
        "fiscal_year": str(df["fiscal_year"].iloc[0]),
        "gasoline_taxable_vmt": taxable_vmt,
        "modeled_gasoline_gallons": modeled_gallons,
        "weighted_gallons_per_mile": weighted_gpm,
        "weighted_mpg": 1 / weighted_gpm,
    }


def main() -> None:
    fy_2024_2025 = fiscal_year_class_table(2024, 2025)
    fy_2025_2026 = fiscal_year_class_table(2025, 2026)
    detail = pd.concat([fy_2024_2025, fy_2025_2026], ignore_index=True)
    detail.to_csv(DETAIL_PATH, index=False)

    base = summarize_fiscal_year(fy_2024_2025)
    future = summarize_fiscal_year(fy_2025_2026)

    vmt_ratio = future["gasoline_taxable_vmt"] / base["gasoline_taxable_vmt"]
    fuel_intensity_ratio = future["weighted_gallons_per_mile"] / base["weighted_gallons_per_mile"]
    modeled_gallons_ratio = future["modeled_gasoline_gallons"] / base["modeled_gasoline_gallons"]
    bridge_forecast_gallons = CDTFA_FY_2024_2025_GALLONS * vmt_ratio * fuel_intensity_ratio
    bridge_forecast_revenue = bridge_forecast_gallons * FY_2025_2026_GAS_TAX_RATE

    rows = [
        {
            "step": "actual_base",
            "fiscal_year": "2024-2025",
            "gasoline_taxable_vmt": base["gasoline_taxable_vmt"],
            "weighted_mpg": base["weighted_mpg"],
            "weighted_gallons_per_mile": base["weighted_gallons_per_mile"],
            "gasoline_gallons": CDTFA_FY_2024_2025_GALLONS,
            "gas_tax_rate": 0.596,
            "gas_tax_revenue": CDTFA_FY_2024_2025_GALLONS * 0.596,
            "notes": "Actual CDTFA gasoline gallons anchor; VMT/MPG are modeled diagnostics.",
        },
        {
            "step": "modeled_ratio_base",
            "fiscal_year": "2024-2025",
            "gasoline_taxable_vmt": base["gasoline_taxable_vmt"],
            "weighted_mpg": base["weighted_mpg"],
            "weighted_gallons_per_mile": base["weighted_gallons_per_mile"],
            "gasoline_gallons": base["modeled_gasoline_gallons"],
            "gas_tax_rate": 0.596,
            "gas_tax_revenue": base["modeled_gasoline_gallons"] * 0.596,
            "notes": "Modeled value used only to calculate the change ratio.",
        },
        {
            "step": "modeled_ratio_future",
            "fiscal_year": "2025-2026",
            "gasoline_taxable_vmt": future["gasoline_taxable_vmt"],
            "weighted_mpg": future["weighted_mpg"],
            "weighted_gallons_per_mile": future["weighted_gallons_per_mile"],
            "gasoline_gallons": future["modeled_gasoline_gallons"],
            "gas_tax_rate": FY_2025_2026_GAS_TAX_RATE,
            "gas_tax_revenue": future["modeled_gasoline_gallons"] * FY_2025_2026_GAS_TAX_RATE,
            "notes": "Uncalibrated future model; used to calculate ratio vs modeled base.",
        },
        {
            "step": "bridge_forecast",
            "fiscal_year": "2025-2026",
            "gasoline_taxable_vmt": future["gasoline_taxable_vmt"],
            "weighted_mpg": future["weighted_mpg"],
            "weighted_gallons_per_mile": future["weighted_gallons_per_mile"],
            "gasoline_gallons": bridge_forecast_gallons,
            "gas_tax_rate": FY_2025_2026_GAS_TAX_RATE,
            "gas_tax_revenue": bridge_forecast_revenue,
            "notes": "Recommended forecast: actual FY2024-2025 CDTFA gallons scaled by modeled VMT and fuel-intensity change.",
        },
        {
            "step": "bridge_decomposition",
            "fiscal_year": "2025-2026",
            "gasoline_taxable_vmt": vmt_ratio,
            "weighted_mpg": future["weighted_mpg"] / base["weighted_mpg"],
            "weighted_gallons_per_mile": fuel_intensity_ratio,
            "gasoline_gallons": modeled_gallons_ratio,
            "gas_tax_rate": FY_2025_2026_GAS_TAX_RATE / 0.596,
            "gas_tax_revenue": bridge_forecast_revenue / (CDTFA_FY_2024_2025_GALLONS * 0.596),
            "notes": "Ratios: VMT ratio, MPG ratio, gallons-per-mile ratio, modeled gallons ratio, tax-rate ratio, revenue ratio.",
        },
    ]
    result = pd.DataFrame(rows)
    result.to_csv(OUT_PATH, index=False)
    print(result.to_string(index=False))
    print(f"Wrote {OUT_PATH}")
    print(f"Wrote {DETAIL_PATH}")


if __name__ == "__main__":
    main()
