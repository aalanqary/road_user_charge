from __future__ import annotations

import numpy as np
import pandas as pd

from .constants import GASOLINE_TAXABLE_CLASSES


def compute_current_revenue(
    period_vmt: pd.DataFrame,
    period_tax: pd.Series,
    efficiency: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, float]]:
    class_results = period_vmt.merge(
        efficiency[["class", "mpg_or_mpge", "gasoline_gallons_per_mile"]],
        on="class",
        how="left",
    )
    class_results["included_in_gasoline_tax_revenue"] = class_results["class"].isin(
        GASOLINE_TAXABLE_CLASSES
    )
    class_results["modeled_gasoline_gallons"] = np.where(
        class_results["included_in_gasoline_tax_revenue"],
        class_results["estimated_vmt"] * class_results["gasoline_gallons_per_mile"],
        0.0,
    )
    gas_tax_rate = float(period_tax["state_gas_tax_per_gal"])
    class_results["modeled_state_gasoline_tax_revenue"] = (
        class_results["modeled_gasoline_gallons"] * gas_tax_rate
    )
    current = {
        "gasoline_taxable_vmt": float(
            class_results.loc[class_results["included_in_gasoline_tax_revenue"], "estimated_vmt"].sum()
        ),
        "modeled_gasoline_gallons": float(class_results["modeled_gasoline_gallons"].sum()),
        "current_revenue": float(class_results["modeled_state_gasoline_tax_revenue"].sum()),
    }
    return class_results, current

