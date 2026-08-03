from __future__ import annotations

import numpy as np
import pandas as pd


def linear_forecast(series: pd.Series, target_year: int) -> float:
    known = series.dropna()
    if target_year in known.index:
        return float(known.loc[target_year])
    if len(known) == 0:
        return 0.0
    if len(known) == 1:
        return float(known.iloc[-1])

    fit = known.sort_index().tail(min(5, len(known)))
    slope, intercept = np.polyfit(fit.index.astype(float), fit.values.astype(float), 1)
    return float(max(0.0, slope * target_year + intercept))

