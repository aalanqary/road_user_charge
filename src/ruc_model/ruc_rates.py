from __future__ import annotations

import numpy as np
import pandas as pd

from .constants import EV_CLASS


def _cents(revenue: float, miles: float) -> float:
    return revenue / miles * 100 if miles else np.nan


def compute_ruc_rates(
    class_results: pd.DataFrame,
    target_revenue: float,
    current_revenue: float,
) -> pd.DataFrame:
    total_vmt = float(class_results["estimated_vmt"].sum())
    ev_vmt = float(class_results.loc[class_results["class"].eq(EV_CLASS), "estimated_vmt"].sum())
    hybrid_vmt = float(class_results.loc[class_results["class"].eq("Hybrid"), "estimated_vmt"].sum())
    non_gas_vmt = float(class_results.loc[~class_results["class"].eq("Gasoline"), "estimated_vmt"].sum())
    gap = target_revenue - current_revenue

    rows = [
        {
            "scenario_id": "all_vehicles_gap",
            "scenario": "All vehicles fill gap",
            "charge_base": "All VMT",
            "chargeable_vmt": total_vmt,
            "revenue_to_raise": gap,
            "ruc_cents_per_mile": _cents(gap, total_vmt),
        },
        {
            "scenario_id": "bev_only_gap",
            "scenario": "BEV-only fills gap",
            "charge_base": "Battery Electric VMT",
            "chargeable_vmt": ev_vmt,
            "revenue_to_raise": gap,
            "ruc_cents_per_mile": _cents(gap, ev_vmt),
        },
        {
            "scenario_id": "bev_hybrid_gap",
            "scenario": "BEV + hybrid fill gap",
            "charge_base": "Battery Electric + Hybrid VMT",
            "chargeable_vmt": ev_vmt + hybrid_vmt,
            "revenue_to_raise": gap,
            "ruc_cents_per_mile": _cents(gap, ev_vmt + hybrid_vmt),
        },
        {
            "scenario_id": "non_gasoline_gap",
            "scenario": "Non-gasoline classes fill gap",
            "charge_base": "Diesel + Hybrid + BEV + Other VMT",
            "chargeable_vmt": non_gas_vmt,
            "revenue_to_raise": gap,
            "ruc_cents_per_mile": _cents(gap, non_gas_vmt),
        },
        {
            "scenario_id": "full_replacement_all_vmt",
            "scenario": "Full replacement RUC",
            "charge_base": "All VMT",
            "chargeable_vmt": total_vmt,
            "revenue_to_raise": target_revenue,
            "ruc_cents_per_mile": _cents(target_revenue, total_vmt),
        },
    ]
    return pd.DataFrame(rows)


def build_summary(
    period_label: str,
    period_type: str,
    class_results: pd.DataFrame,
    baseline: dict[str, float],
    current: dict[str, float],
    rates: pd.DataFrame,
) -> pd.DataFrame:
    lookup = rates.set_index("scenario_id")["ruc_cents_per_mile"]
    return pd.DataFrame(
        [
            {
                "period": period_label,
                "period_type": period_type,
                "target_name": baseline["target_name"],
                "total_vmt": baseline["total_vmt"],
                "gasoline_taxable_vmt": current["gasoline_taxable_vmt"],
                "modeled_gasoline_gallons": current["modeled_gasoline_gallons"],
                "state_gas_tax_rate": baseline["state_gas_tax_rate"],
                "current_modeled_gasoline_tax_revenue": current["current_revenue"],
                "all_ice_revenue_target": baseline["target_revenue"],
                "revenue_gap_vs_all_ice": baseline["target_revenue"] - current["current_revenue"],
                "ruc_all_vehicles_gap_cents_per_mile": lookup["all_vehicles_gap"],
                "ruc_bev_only_gap_cents_per_mile": lookup["bev_only_gap"],
                "ruc_bev_hybrid_gap_cents_per_mile": lookup["bev_hybrid_gap"],
                "ruc_non_gasoline_gap_cents_per_mile": lookup["non_gasoline_gap"],
                "ruc_full_replacement_cents_per_mile": lookup["full_replacement_all_vmt"],
            }
        ]
    )

