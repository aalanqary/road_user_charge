# -*- coding: utf-8 -*-
"""
Gasoline tax revenue baseline for California, 2022–2026.

Methodology (consistent with revenue_decomposed.py)
----------------------------------------------------
* VMT: observed 2022–2024 from FHWA VM-2 (datahub); 2025–2026 linearly extrapolated.
* Fleet MPG: EPA gasoline-vehicle fleet average (from fueleconomy.gov vehicles.csv).
  All vehicles — including BEVs, hybrids, and diesel — are treated as gasoline cars
  driving at this single average efficiency.
* All gallons taxed at the CA state + federal gasoline excise rate.
* State excise tax: calendar-year average of the two CDTFA fiscal-year rates.
* Federal excise tax: $0.184/gal (fixed).

Revenue formula
---------------
  gallons     = VMT / MPG_gasoline
  state_rev   = gallons × state_tax_rate
  federal_rev = gallons × 0.184
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import requests

from revenue_decomposed import fetch_epa_mpg, cal_year_avg, GAS_FY_RATES, FEDERAL_GAS_TAX

# ---------------------------------------------------------------------------
# 1. VMT — fetch observed from FHWA datahub, extrapolate 2025-26
# ---------------------------------------------------------------------------
DATAHUB_URL = (
    "https://datahub.transportation.gov/resource/nps9-3pm2.json"
    "?state=California"
    "&$select=year,sum(vmt)%20AS%20total_vmt"
    "&$group=year&$order=year&$limit=500"
)

def fetch_vmt() -> pd.DataFrame:
    print("Fetching CA VMT from FHWA datahub …", end=" ", flush=True)
    resp = requests.get(DATAHUB_URL, timeout=60)
    resp.raise_for_status()
    df = pd.DataFrame(resp.json())
    df["year"] = df["year"].astype(int)
    df["vmt"]  = pd.to_numeric(df["total_vmt"])
    obs = df[df["year"].isin([2022, 2023, 2024])].sort_values("year")[["year","vmt"]].copy()
    obs["source"] = "observed"
    slope, intercept = np.polyfit(obs["year"], obs["vmt"], 1)
    extra = pd.DataFrame({
        "year":   [2025, 2026],
        "vmt":    [slope*y + intercept for y in [2025, 2026]],
        "source": "extrapolated",
    })
    result = pd.concat([obs, extra], ignore_index=True)
    print(f"{len(obs)} observed + {len(extra)} extrapolated years.")
    return result

# ---------------------------------------------------------------------------
# 2. Build baseline table
# ---------------------------------------------------------------------------
def build_baseline() -> pd.DataFrame:
    vmt_df  = fetch_vmt()
    mpg_dict = fetch_epa_mpg()
    gas_mpg  = mpg_dict["Gasoline"]

    vmt_df["mpg"]         = gas_mpg
    vmt_df["state_tax"]   = vmt_df["year"].map(lambda y: cal_year_avg(GAS_FY_RATES, y))
    vmt_df["federal_tax"] = FEDERAL_GAS_TAX
    vmt_df["gallons"]     = vmt_df["vmt"] / gas_mpg
    vmt_df["state_rev"]   = vmt_df["gallons"] * vmt_df["state_tax"]
    vmt_df["federal_rev"] = vmt_df["gallons"] * FEDERAL_GAS_TAX
    vmt_df["total_tax_rev"] = vmt_df["state_rev"] + vmt_df["federal_rev"]
    return vmt_df

# ---------------------------------------------------------------------------
# 3. Print table
# ---------------------------------------------------------------------------
def print_table(df: pd.DataFrame) -> None:
    gas_mpg = df["mpg"].iloc[0]
    print(f"\n=== California Gasoline Tax Revenue Baseline (MPG = {gas_mpg:.1f}, EPA) ===")
    print(f"{'Year':<6}{'VMT (B mi)':>12}{'MPG':>7}{'Gallons (B)':>13}"
          f"{'State $/gal':>12}{'State Rev ($B)':>16}{'Fed Rev ($B)':>14}"
          f"{'Total ($B)':>12}  Source")
    print("-" * 100)
    for _, r in df.iterrows():
        flag = " *" if r["source"] == "extrapolated" else ""
        print(
            f"{int(r['year']):<6}"
            f"{r['vmt']/1e9:>12.2f}"
            f"{r['mpg']:>7.1f}"
            f"{r['gallons']/1e9:>13.2f}"
            f"{r['state_tax']:>12.3f}"
            f"{r['state_rev']/1e9:>16.2f}"
            f"{r['federal_rev']/1e9:>14.2f}"
            f"{r['total_tax_rev']/1e9:>12.2f}"
            f"{flag}"
        )
    print("\n* = VMT extrapolated")
    print(f"Federal excise tax: ${FEDERAL_GAS_TAX:.3f}/gal (fixed)")
    print("State excise tax: CDTFA fiscal-year rates, calendar-year averaged.")
    print("Does NOT include state/local sales tax on fuel.")

# ---------------------------------------------------------------------------
# 4. Plot
# ---------------------------------------------------------------------------
def make_plot(df: pd.DataFrame, out_dir: str = "figures") -> None:
    import os
    os.makedirs(out_dir, exist_ok=True)

    obs   = df[df["source"] == "observed"]
    extra = df[df["source"] == "extrapolated"]
    colors = {"state": "#e15759", "federal": "#4e79a7"}

    fig, ax = plt.subplots(figsize=(10, 5))

    def stacked_bars(sub, alpha=1.0, hatch=None):
        ax.bar(sub["year"], sub["state_rev"]/1e9,
               width=0.6, color=colors["state"], alpha=alpha,
               hatch=hatch, edgecolor="white")
        ax.bar(sub["year"], sub["federal_rev"]/1e9,
               bottom=sub["state_rev"]/1e9,
               width=0.6, color=colors["federal"], alpha=alpha,
               hatch=hatch, edgecolor="white")

    stacked_bars(obs)
    stacked_bars(extra, alpha=0.5, hatch="///")

    for _, r in df.iterrows():
        ax.text(r["year"], r["total_tax_rev"]/1e9 + 0.05,
                f"${r['total_tax_rev']/1e9:.1f}B",
                ha="center", va="bottom", fontsize=9,
                color="black" if r["source"] == "observed" else "#555")

    from matplotlib.patches import Patch
    ax.legend(handles=[
        Patch(color=colors["state"],   label="CA state excise tax"),
        Patch(color=colors["federal"], label="Federal excise tax"),
        Patch(color="gray", alpha=0.5, hatch="///", label="Extrapolated (VMT)"),
    ], fontsize=9)

    gas_mpg = df["mpg"].iloc[0]
    ax.set_title(
        f"California Gasoline Tax Revenue Baseline (2022–2026)\n"
        f"All VMT at gasoline-vehicle avg MPG ({gas_mpg:.1f} MPG, EPA) · gasoline excise rate",
        fontsize=12, fontweight="bold",
    )
    ax.set_xlabel("Year")
    ax.set_ylabel("Revenue ($ billions)")
    ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("$%.0fB"))
    ax.set_xticks(df["year"])
    ax.set_ylim(0, df["total_tax_rev"].max()/1e9 * 1.15)
    ax.grid(axis="y", linestyle="--", alpha=0.4)

    fig.tight_layout()
    path = f"{out_dir}/revenue_baseline.png"
    fig.savefig(path, dpi=150)
    print(f"\nSaved: {path}")
    plt.close(fig)


if __name__ == "__main__":
    df = build_baseline()
    print_table(df)
    make_plot(df)
    print("\nDone.")
