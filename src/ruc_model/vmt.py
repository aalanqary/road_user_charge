from __future__ import annotations

import numpy as np
import pandas as pd

from .constants import CLASS_ORDER
from .projections import linear_forecast

GAS_FY_RATES = {
    2019: 0.473,
    2020: 0.505,
    2021: 0.511,
    2022: 0.539,
    2023: 0.579,
    2024: 0.596,
    2025: 0.612,
    2026: 0.628,
}
DIESEL_FY_RATES = {
    2019: 0.360,
    2020: 0.383,
    2021: 0.389,
    2022: 0.410,
    2023: 0.441,
    2024: 0.454,
    2025: 0.466,
    2026: 0.478,
}
FEDERAL_GAS_TAX = 0.184
FEDERAL_DIESEL_TAX = 0.244


def _calendar_average(fy_rates: dict[int, float], year: int) -> float:
    return (fy_rates[year - 1] + fy_rates[year]) / 2


def _default_tax_history() -> pd.DataFrame:
    rows = []
    for year in sorted(set(GAS_FY_RATES).intersection(DIESEL_FY_RATES)):
        if year - 1 not in GAS_FY_RATES or year - 1 not in DIESEL_FY_RATES:
            continue
        state_gas = _calendar_average(GAS_FY_RATES, year)
        state_diesel = _calendar_average(DIESEL_FY_RATES, year)
        rows.append(
            {
                "year": year,
                "state_gas_tax_per_gal": state_gas,
                "federal_gas_tax_per_gal": FEDERAL_GAS_TAX,
                "combined_gas_tax_per_gal": state_gas + FEDERAL_GAS_TAX,
                "state_diesel_tax_per_gal": state_diesel,
                "federal_diesel_tax_per_gal": FEDERAL_DIESEL_TAX,
                "combined_diesel_tax_per_gal": state_diesel + FEDERAL_DIESEL_TAX,
            }
        )
    return pd.DataFrame(rows)


def _tax_history(tax: pd.DataFrame) -> pd.DataFrame:
    if tax["year"].nunique() > 1:
        return tax.copy()
    return _default_tax_history()


def projected_calendar_inputs(
    years: list[int],
    vmt: pd.DataFrame,
    fleet: pd.DataFrame,
    tax: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    del fleet  # Fleet is retained in the signature for future method support.
    total_vmt_by_year = vmt.groupby("year")["total_vmt"].first()
    tax_history = _tax_history(tax)

    rows = []
    tax_rows = []
    for year in years:
        total_vmt = linear_forecast(total_vmt_by_year, year)

        class_counts = {}
        for vehicle_class in CLASS_ORDER:
            class_series = (
                vmt[vmt["class"].eq(vehicle_class)]
                .set_index("year")["vehicle_count"]
                .sort_index()
            )
            class_counts[vehicle_class] = linear_forecast(class_series, year)

        count_total = sum(class_counts.values())
        for vehicle_class, count in class_counts.items():
            share = count / count_total if count_total else 0.0
            estimated_vmt = total_vmt * share
            rows.append(
                {
                    "year": year,
                    "class": vehicle_class,
                    "vehicle_count": count,
                    "vehicle_share": share,
                    "estimated_vmt": estimated_vmt,
                    "annual_miles_per_vehicle": estimated_vmt / count if count else 0.0,
                    "method": "projected_vehicle_share",
                    "total_vmt": total_vmt,
                    "projection_note": (
                        "Observed/processed value used when available; otherwise linear trend extrapolation."
                    ),
                }
            )

        tax_row = {"year": year}
        for col in [
            "state_gas_tax_per_gal",
            "federal_gas_tax_per_gal",
            "combined_gas_tax_per_gal",
            "state_diesel_tax_per_gal",
            "federal_diesel_tax_per_gal",
            "combined_diesel_tax_per_gal",
        ]:
            tax_series = tax_history.set_index("year")[col].sort_index()
            tax_row[col] = linear_forecast(tax_series, year)
        tax_row["source"] = "processed rate if available; otherwise linear trend extrapolation"
        tax_rows.append(tax_row)

    return pd.DataFrame(rows), pd.DataFrame(tax_rows)


def collapse_to_period(
    calendar_vmt: pd.DataFrame,
    calendar_tax: pd.DataFrame,
    period_label: str,
    period_type: str,
) -> tuple[pd.DataFrame, pd.Series]:
    period_vmt = (
        calendar_vmt.groupby("class", as_index=False)
        .agg(
            vehicle_count=("vehicle_count", "mean"),
            vehicle_share=("vehicle_share", "mean"),
            estimated_vmt=("estimated_vmt", "mean"),
            annual_miles_per_vehicle=("annual_miles_per_vehicle", "mean"),
            total_vmt=("total_vmt", "mean"),
        )
    )
    period_vmt["period"] = period_label
    period_vmt["period_type"] = period_type

    period_tax = calendar_tax.drop(columns=["year"]).select_dtypes(include=[np.number]).mean()
    period_tax["period"] = period_label
    return period_vmt, period_tax
