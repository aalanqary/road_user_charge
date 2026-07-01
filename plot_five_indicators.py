# -*- coding: utf-8 -*-
"""
Simple read-and-plot script for five core congestion-pricing model inputs:
  1. DMV fleet composition by fuel type   -> stacked bar
  2. Total California VMT by year         -> bar
  3. CA state gas tax rate by year        -> line (cents/gallon)
  4. Fleet fuel efficiency by model year  -> line (MPG)
  5. Total CA gas tax revenue by year     -> line ($B)

Reuses the VMT / DMV / tax-rate fetch helpers already defined in
revenue_decomposed.py so all five charts share the same assumptions as the
rest of the project.
"""

import io
import os
import requests
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from revenue_decomposed import (
    fetch_vmt, fetch_dmv_shares, EPA_URL,
    GAS_FY_RATES, DIESEL_FY_RATES,
)

OUT_DIR = "figures"
# CDTFA Table 24A "Gasoline Tax Data" — same dataset backing
# https://cdtfa.ca.gov/dataportal/dataset.htm?url=FuelGasJetStats, served live via
# CDTFA's public OData API (dataset ApiCall name = Gasoline_Tax_Data).
CDTFA_API_URL = "https://cdtfa.ca.gov/dataportal/api/odata/Gasoline_Tax_Data"

FUEL_COLORS = {
    "Gasoline":         "#e15759",
    "Diesel":           "#f28e2b",
    "Battery Electric": "#4e79a7",
    "Hybrid":           "#59a14f",
    "Other":            "#bab0ac",
}


def _savefig(fig, name: str) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, name)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    print(f"Saved: {path}")
    plt.close(fig)


# ── 1. DMV fleet composition ─────────────────────────────────────────────
def plot_dmv_fleet_composition() -> None:
    print("\n[1/5] DMV fleet composition by fuel type")
    shares = fetch_dmv_shares()  # columns: year, fuel_cat, vehicles, share
    pivot = (
        shares.pivot_table(index="year", columns="fuel_cat", values="vehicles", aggfunc="sum")
        .fillna(0)
        .sort_index()
    )
    order = pivot.iloc[-1].sort_values(ascending=False).index
    pivot = pivot[order]
    colors = [FUEL_COLORS.get(c, "#bab0ac") for c in pivot.columns]

    fig, ax = plt.subplots(figsize=(9, 5))
    pivot.plot(kind="bar", stacked=True, ax=ax, color=colors, width=0.65, edgecolor="white")
    ax.set_title("California DMV Fleet Composition by Fuel Type", fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("Registered Vehicles")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x/1e6:.1f}M"))
    ax.set_xticklabels(pivot.index, rotation=0)
    ax.legend(title="Fuel Type", bbox_to_anchor=(1.01, 1), loc="upper left", fontsize=8)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    _savefig(fig, "simple_dmv_fleet_composition.png")
    print(pivot.round(0).to_string())


# ── 2. Total VMT by year ─────────────────────────────────────────────────
def plot_total_vmt() -> None:
    print("\n[2/5] Total California VMT by year")
    vmt = fetch_vmt()  # dict: year -> vmt (miles)
    years = sorted(vmt)
    values = [vmt[y] / 1e9 for y in years]

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar(years, values, color="#4e79a7", width=0.6, edgecolor="white")
    for y, v in zip(years, values):
        ax.text(y, v + 0.5, f"{v:.1f}B", ha="center", fontsize=9)
    ax.set_title("Total California VMT by Year", fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("VMT (billions of miles)")
    ax.set_xticks(years)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    _savefig(fig, "simple_total_vmt.png")


# ── 3. Gas tax rate by year ──────────────────────────────────────────────
def plot_gas_tax_rate() -> None:
    print("\n[3/5] CA state excise tax rate by year")
    years = sorted(GAS_FY_RATES)
    gas_cents = [GAS_FY_RATES[y] * 100 for y in years]
    diesel_cents = [DIESEL_FY_RATES[y] * 100 for y in years]

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(years, gas_cents, marker="o", color="#e15759", linewidth=2, label="Gasoline")
    ax.plot(years, diesel_cents, marker="s", color="#f28e2b", linewidth=2, label="Diesel")
    ax.set_title("California State Excise Tax Rate by Year", fontweight="bold")
    ax.set_xlabel("Fiscal Year (rate effective July 1)")
    ax.set_ylabel("Tax Rate (cents/gallon)")
    ax.set_xticks(years)
    ax.legend()
    ax.grid(linestyle="--", alpha=0.4)
    _savefig(fig, "simple_gas_tax_rate.png")


# ── 4. Fuel efficiency of vehicles ───────────────────────────────────────
def fetch_epa_mpg_by_year(min_year: int = 2000) -> pd.Series:
    print("  Downloading EPA fuel economy database …", end=" ", flush=True)
    resp = requests.get(EPA_URL, allow_redirects=True, timeout=180)
    resp.raise_for_status()
    df = pd.read_csv(io.BytesIO(resp.content), low_memory=False)
    df.columns = df.columns.str.strip()
    df["mpg"] = pd.to_numeric(df["comb08"], errors="coerce")
    df = df[(df["mpg"] > 0) & (df["year"] >= min_year)]
    print(f"{len(df):,} vehicle records.")
    return df.groupby("year")["mpg"].mean()


def plot_fuel_efficiency() -> None:
    print("\n[4/5] Fleet-average fuel efficiency by model year")
    mpg_by_year = fetch_epa_mpg_by_year()

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(mpg_by_year.index, mpg_by_year.values, color="#59a14f", linewidth=2)
    ax.set_title("Average Fuel Efficiency of New Vehicles by Model Year (EPA)", fontweight="bold")
    ax.set_xlabel("Model Year")
    ax.set_ylabel("Combined Fuel Economy (MPG)")
    ax.grid(linestyle="--", alpha=0.4)
    _savefig(fig, "simple_fuel_efficiency.png")


# ── 5. Total gas-tax revenue by year ─────────────────────────────────────
def fetch_cdtfa_revenue(min_year: int = 2000) -> pd.Series:
    """CDTFA data goes back to the 1920s; keep the recent window so the
    chart lines up with the other four (2000s–present)."""
    print("  Downloading CDTFA Gasoline Tax Data …", end=" ", flush=True)
    resp = requests.get(CDTFA_API_URL, timeout=60)
    resp.raise_for_status()
    df = pd.DataFrame(resp.json()["value"])
    print(f"{len(df):,} rows.")
    df = df.rename(columns={"FiscalYearTo": "fy_to", "GasolineRevenue": "revenue"})
    df["fy_to"] = pd.to_numeric(df["fy_to"], errors="coerce")
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce")
    df = df.dropna(subset=["fy_to", "revenue"])
    df = df[df["fy_to"] >= min_year].sort_values("fy_to")
    return df.set_index("fy_to")["revenue"] / 1e9


def plot_gas_tax_revenue() -> None:
    print("\n[5/5] Total CA gas tax revenue by year")
    revenue = fetch_cdtfa_revenue()

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(revenue.index, revenue.values, marker="o", color="#2ca02c", linewidth=2)
    ax.set_title("Total California Gasoline Excise Tax Revenue by Year (CDTFA)", fontweight="bold")
    ax.set_xlabel("Fiscal Year")
    ax.set_ylabel("Revenue ($ billions)")
    ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("$%.1fB"))
    ax.grid(linestyle="--", alpha=0.4)
    _savefig(fig, "simple_gas_tax_revenue.png")
    print(revenue.round(2).to_string())


if __name__ == "__main__":
    plot_dmv_fleet_composition()
    plot_total_vmt()
    plot_gas_tax_rate()
    plot_fuel_efficiency()
    plot_gas_tax_revenue()
    print("\nAll five plots generated in ./figures")
