from __future__ import annotations

import pandas as pd


def compute_all_ice_baseline(period_vmt: pd.DataFrame, period_tax: pd.Series, efficiency: pd.DataFrame) -> dict[str, float]:
    gasoline_gpm = float(
        efficiency.loc[efficiency["class"].eq("Gasoline"), "gasoline_gallons_per_mile"].iloc[0]
    )
    gas_tax_rate = float(period_tax["state_gas_tax_per_gal"])
    total_vmt = float(period_vmt["estimated_vmt"].sum())
    all_ice_gallons = total_vmt * gasoline_gpm
    return {
        "target_name": "all_ice_baseline",
        "total_vmt": total_vmt,
        "gasoline_gallons_per_mile": gasoline_gpm,
        "state_gas_tax_rate": gas_tax_rate,
        "all_ice_gallons": all_ice_gallons,
        "target_revenue": all_ice_gallons * gas_tax_rate,
    }

