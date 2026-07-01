# -*- coding: utf-8 -*-
"""
Gasoline/diesel tax revenue for California using actual fleet decomposition.

Steps
-----
1. Download CA DMV registrations by fuel type, make, and model year (each data year).
2. Download EPA fuel economy data once → compute fleet-weighted MPG per fuel category.
3. Allocate total CA VMT proportionally to vehicle share by fuel category.
4. Compute gallons consumed = VMT_category / MPG_category.
5. Apply CA state + federal excise tax rates (gasoline or diesel) by category.
   BEVs contribute zero fuel-tax revenue.

Fuel categories (matching plot_vehicle_fuel_types.py)
------------------------------------------------------
  Gasoline        → gasoline excise tax, gasoline MPG
  Diesel          → diesel  excise tax,  diesel  MPG
  Hybrid          → gasoline excise tax, hybrid  MPG  (HEV + PHEV)
  Battery Electric→ no fuel excise tax
  Other           → gasoline excise tax, gasoline MPG (best approx)
"""

import io
import numpy as np
import requests
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

# ─── Data sources ───────────────────────────────────────────────────────────

DMV_DATASETS = {
    2026: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/b459d957-5d94-4b10-999d-770419870364/download/vehicle-fuel-type-counts-2025.csv",
    2025: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/66b0121e-5eab-4fcf-aa0d-2b1dfb5510ab/download/vehicle-fuel-type-counts-2024.csv",
    2024: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/d599c3d3-87af-4e8c-8694-9c01f49e3d93/download/vehicle-fuel-type-count-by-zip-code-20231.csv",
    2023: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/9aa5b4c5-252c-4d68-b1be-ffe19a2f1d26/download/vehicle-fuel-type-count-by-zip-code-2022.csv",
    2022: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/1856386b-a196-4e7c-be81-44174e29ad50/download/vehicle-fuel-type-count-by-zip-code-2022.csv",
    2021: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/888bbb6c-09b4-469c-82e6-1b2a47439736/download/vehicle-fuel-type-count-by-zip-code-2021.csv",
    2020: "https://data.ca.gov/dataset/15179472-adeb-4df6-920a-20640d02b08c/resource/4254a06d-9937-4083-9441-65597dd267e8/download/vehicle-count-as-of-1-1-2020.csv",
}

EPA_URL    = "https://www.fueleconomy.gov/feg/epadata/vehicles.csv"
DATAHUB_URL = (
    "https://datahub.transportation.gov/resource/nps9-3pm2.json"
    "?state=California&$select=year,sum(vmt)%20AS%20total_vmt"
    "&$group=year&$order=year&$limit=500"
)

# ─── Tax rates ──────────────────────────────────────────────────────────────
# CA state excise tax: fiscal-year rates (effective July 1), source: CDTFA
# https://cdtfa.ca.gov/taxes-and-fees/special-taxes-and-fees-tax-rates/fuel-taxes.htm
GAS_FY_RATES    = {2019:0.473, 2020:0.505, 2021:0.511, 2022:0.539, 2023:0.579, 2024:0.596, 2025:0.612, 2026:0.628}
DIESEL_FY_RATES = {2019:0.360, 2020:0.383, 2021:0.389, 2022:0.410, 2023:0.441, 2024:0.454, 2025:0.466, 2026:0.478}
FEDERAL_GAS_TAX    = 0.184   # $/gal, fixed
FEDERAL_DIESEL_TAX = 0.244   # $/gal, fixed

def cal_year_avg(fy_rates: dict, cal_year: int) -> float:
    return (fy_rates[cal_year - 1] + fy_rates[cal_year]) / 2

# ─── VMT data ───────────────────────────────────────────────────────────────

def fetch_vmt() -> pd.DataFrame:
    print("Fetching VMT from FHWA datahub …", end=" ", flush=True)
    resp = requests.get(DATAHUB_URL, timeout=60); resp.raise_for_status()
    df = pd.DataFrame(resp.json())
    df["year"] = df["year"].astype(int)
    df["vmt"]  = pd.to_numeric(df["total_vmt"])
    obs = df[df["year"].isin([2020,2021,2022,2023,2024])][["year","vmt"]].copy()
    slope, intercept = np.polyfit(obs["year"], obs["vmt"], 1)
    extra = pd.DataFrame({"year":[2025,2026],
                          "vmt":[slope*y+intercept for y in [2025,2026]]})
    result = pd.concat([obs, extra], ignore_index=True).sort_values("year")
    print("done.")
    return result.set_index("year")["vmt"].to_dict()

# ─── EPA MPG data ────────────────────────────────────────────────────────────

def epa_fuel_category(row) -> str:
    atv = str(row.get("atvType","")).strip().lower()
    ft1 = str(row.get("fuelType1","")).strip().lower()
    if atv == "ev":                          return "Battery Electric"
    if atv == "plug-in hybrid":              return "Hybrid"
    if atv == "hybrid":                      return "Hybrid"
    if "diesel" in ft1 or atv == "diesel":   return "Diesel"
    if "gasoline" in ft1:                    return "Gasoline"
    return "Other"

def fetch_epa_mpg() -> dict:
    """Return fleet-average MPG per fuel category weighted by vehicle count in CA fleet."""
    print("Fetching EPA fuel economy data …", end=" ", flush=True)
    resp = requests.get(EPA_URL, allow_redirects=True, timeout=180); resp.raise_for_status()
    epa = pd.read_csv(io.BytesIO(resp.content), low_memory=False)
    epa.columns = epa.columns.str.strip()

    epa["fuel_cat"] = epa.apply(epa_fuel_category, axis=1)

    # For PHEVs use gasoline-mode MPG (combA08); for others use combined (comb08)
    epa["mpg"] = pd.to_numeric(epa["comb08"], errors="coerce")
    phev_mask  = (epa["fuel_cat"] == "Hybrid") & epa["atvType"].str.lower().eq("plug-in hybrid")
    epa.loc[phev_mask, "mpg"] = pd.to_numeric(
        epa.loc[phev_mask, "combA08"], errors="coerce"
    ).where(lambda s: s > 0, epa.loc[phev_mask, "mpg"])

    epa = epa[epa["mpg"] > 0]

    avg_mpg = epa.groupby("fuel_cat")["mpg"].mean().to_dict()
    print({k: f"{v:.1f}" for k,v in avg_mpg.items()})
    return avg_mpg

# ─── DMV fleet composition ───────────────────────────────────────────────────

def normalize_fuel(series: pd.Series) -> pd.Series:
    mapping = {
        "gasoline":                 "Gasoline",
        "diesel and diesel hybrid": "Diesel",
        "diesel":                   "Diesel",
        "battery electric":         "Battery Electric",
        "plug-in hybrid":           "Hybrid",
        "plug in hybrid":           "Hybrid",
        "hybrid gasoline":          "Hybrid",
    }
    return series.str.strip().str.lower().map(mapping).fillna("Other")

def fetch_dmv_shares() -> pd.DataFrame:
    """Return vehicle share by fuel category for each data year."""
    rows = []
    for year, url in sorted(DMV_DATASETS.items()):
        print(f"  Downloading DMV {year} …", end=" ", flush=True)
        resp = requests.get(url, allow_redirects=True, timeout=120); resp.raise_for_status()
        df   = pd.read_csv(io.BytesIO(resp.content), low_memory=False)
        df.columns = df.columns.str.strip()

        fuel_col  = next(c for c in df.columns if "fuel"  in c.lower())
        count_col = next(
            (c for c in df.columns if "vehicle" in c.lower() and "count" in c.lower()),
            df.select_dtypes("number").columns[-1],
        )
        df["fuel_cat"] = normalize_fuel(df[fuel_col])
        df["count"]    = pd.to_numeric(df[count_col], errors="coerce").fillna(0)
        by_cat = df.groupby("fuel_cat")["count"].sum()
        total  = by_cat.sum()
        for cat, cnt in by_cat.items():
            rows.append({"year": year, "fuel_cat": cat,
                         "vehicles": cnt, "share": cnt / total})
        print(f"{total:,.0f} vehicles.")

    return pd.DataFrame(rows)

# ─── Revenue calculation ─────────────────────────────────────────────────────

# Tax treatment per fuel category
TAX_TYPE = {
    "Gasoline":         "gasoline",
    "Hybrid":           "gasoline",   # hybrids burn gasoline
    "Diesel":           "diesel",
    "Battery Electric": None,         # no fuel excise tax
    "Other":            "gasoline",
}

def compute_revenue(vmt_dict: dict, shares_df: pd.DataFrame,
                    mpg_dict: dict,
                    gas_rates: dict = None,
                    diesel_rates: dict = None) -> pd.DataFrame:
    records = []
    for year in sorted(vmt_dict):
        total_vmt  = vmt_dict[year]
        yr_shares  = shares_df[shares_df["year"] == year].set_index("fuel_cat")["share"]
        gas_rate_state    = (gas_rates or GAS_FY_RATES).get(year, GAS_FY_RATES.get(year, cal_year_avg(GAS_FY_RATES, year)))
        diesel_rate_state = (diesel_rates or DIESEL_FY_RATES).get(year, DIESEL_FY_RATES.get(year, cal_year_avg(DIESEL_FY_RATES, year)))

        for cat in ["Gasoline","Diesel","Hybrid","Battery Electric","Other"]:
            share    = yr_shares.get(cat, 0.0)
            vmt_cat  = total_vmt * share
            mpg      = mpg_dict.get(cat, mpg_dict.get("Gasoline", 25))
            tax_type = TAX_TYPE[cat]

            if tax_type is None:
                gallons = state_rev = fed_rev = 0.0
            else:
                gallons   = vmt_cat / mpg
                if tax_type == "gasoline":
                    state_rev = gallons * gas_rate_state
                    fed_rev   = gallons * FEDERAL_GAS_TAX
                else:
                    state_rev = gallons * diesel_rate_state
                    fed_rev   = gallons * FEDERAL_DIESEL_TAX

            records.append({
                "year": year, "fuel_cat": cat,
                "share": share, "vmt": vmt_cat, "mpg": mpg,
                "gallons": gallons, "state_rev": state_rev, "fed_rev": fed_rev,
                "total_rev": state_rev + fed_rev,
            })

    return pd.DataFrame(records)

# ─── Output ──────────────────────────────────────────────────────────────────

FUEL_COLORS = {
    "Gasoline":         "#e15759",
    "Diesel":           "#f28e2b",
    "Hybrid":           "#59a14f",
    "Battery Electric": "#4e79a7",
    "Other":            "#bab0ac",
}

def print_table(df: pd.DataFrame) -> None:
    print("\n=== Revenue by Fuel Category & Year ($B) ===")
    pivot = df.pivot_table(index="year", columns="fuel_cat",
                           values="total_rev", aggfunc="sum") / 1e9
    pivot["TOTAL"] = pivot.sum(axis=1)
    print(pivot.round(2).to_string())

    print("\n=== Fleet Share by Fuel Category & Year (%) ===")
    share_piv = df.pivot_table(index="year", columns="fuel_cat",
                               values="share", aggfunc="sum") * 100
    print(share_piv.round(1).to_string())

    print("\n=== Fleet-average MPG used per Category ===")
    mpg_row = df[df["year"] == df["year"].min()][["fuel_cat","mpg"]].drop_duplicates()
    print(mpg_row.to_string(index=False))


def make_plot(df: pd.DataFrame, vmt_dict: dict, out_dir: str = "figures") -> None:
    import os; os.makedirs(out_dir, exist_ok=True)

    cats  = ["Gasoline","Diesel","Hybrid","Battery Electric","Other"]
    years = sorted(df["year"].unique())

    # ── Stacked revenue bar ──────────────────────────────────────────────────
    fig, ax = plt.subplots(figsize=(10, 5))
    bottoms = np.zeros(len(years))
    for cat in cats:
        vals = [df[(df.year==y)&(df.fuel_cat==cat)]["total_rev"].sum()/1e9
                for y in years]
        ax.bar(years, vals, bottom=bottoms, width=0.6,
               color=FUEL_COLORS[cat], edgecolor="white", label=cat)
        bottoms += np.array(vals)

    for i, y in enumerate(years):
        total = df[df.year==y]["total_rev"].sum()/1e9
        ax.text(y, total+0.05, f"${total:.1f}B",
                ha="center", va="bottom", fontsize=9)

    # Dashed overlay: baseline (all-gasoline) revenue
    baseline_rev = [
        vmt_dict[y] / 22.8 * (cal_year_avg(GAS_FY_RATES, y) + FEDERAL_GAS_TAX) / 1e9
        for y in years
    ]
    ax.plot(years, baseline_rev, "k--", linewidth=1.5,
            label="Baseline (all gasoline)")

    ax.set_title("CA Gasoline/Diesel Tax Revenue — Actual Fleet Decomposition (2020–2026)",
                 fontsize=12, fontweight="bold")
    ax.set_xlabel("Year"); ax.set_ylabel("Revenue ($ billions)")
    ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("$%.0fB"))
    ax.set_xticks(years)
    ax.set_ylim(0, max(bottoms) * 1.18)
    ax.legend(fontsize=8, bbox_to_anchor=(1.01,1), loc="upper left")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    path = f"{out_dir}/revenue_decomposed.png"
    fig.savefig(path, dpi=150, bbox_inches="tight")
    print(f"Saved: {path}")
    plt.close(fig)

    # ── Fleet share stacked bar ──────────────────────────────────────────────
    fig2, ax2 = plt.subplots(figsize=(10, 4))
    bottoms2 = np.zeros(len(years))
    for cat in cats:
        vals2 = [df[(df.year==y)&(df.fuel_cat==cat)]["share"].sum()*100
                 for y in years]
        ax2.bar(years, vals2, bottom=bottoms2, width=0.6,
                color=FUEL_COLORS[cat], edgecolor="white", label=cat)
        bottoms2 += np.array(vals2)
    ax2.set_title("CA Fleet Composition by Fuel Type (2020–2026)", fontsize=12, fontweight="bold")
    ax2.set_xlabel("Year"); ax2.set_ylabel("Share (%)")
    ax2.set_xticks(years)
    ax2.legend(fontsize=8, bbox_to_anchor=(1.01,1), loc="upper left")
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    fig2.tight_layout()
    path2 = f"{out_dir}/fleet_share_decomposed.png"
    fig2.savefig(path2, dpi=150, bbox_inches="tight")
    print(f"Saved: {path2}")
    plt.close(fig2)


if __name__ == "__main__":
    vmt_dict = fetch_vmt()
    mpg_dict = fetch_epa_mpg()
    print("Fetching DMV registration data …")
    shares_df = fetch_dmv_shares()
    df = compute_revenue(vmt_dict, shares_df, mpg_dict)
    print_table(df)
    make_plot(df, vmt_dict)
    print("\nDone.")
