# -*- coding: utf-8 -*-
"""
Generate a presentation-ready RUC summary report from processed CSV outputs.
"""

from __future__ import annotations

import os
import shutil
from html import escape as html_escape
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", str(Path(".matplotlib-cache").resolve()))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd


PROCESSED_DIR = Path("data/processed")
REPORT_DIR = Path("reports/ruc_summary")
ASSET_DIR = REPORT_DIR / "assets"
REPORT_DATA_DIR = REPORT_DIR / "data"

COLORS = {
    "Gasoline": "#c9493d",
    "Diesel": "#d98c2b",
    "Hybrid": "#4b9b65",
    "Battery Electric": "#3274a1",
    "Other": "#8d8d8d",
    "baseline": "#1f2933",
    "actual": "#2f7d62",
    "gap": "#b94a48",
    "uniform": "#5b6ee1",
    "ev_only": "#9b4ab9",
}


def money_b(value: float) -> str:
    return f"${value / 1e9:,.2f}B"


def cents(value: float) -> str:
    return f"{value * 100:.3f} cents/mile"


def ensure_dirs() -> None:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_data() -> dict[str, pd.DataFrame]:
    files = {
        "revenue": "revenue_comparison.csv",
        "vmt": "vmt_by_class.csv",
        "fleet": "fleet_by_class.csv",
        "efficiency": "efficiency_by_class.csv",
        "quality": "quality_checks.csv",
        "sources": "source_registry.csv",
        "sensitivity": "revenue_sensitivity_by_vmt_assumption.csv",
        "vmt_validation": "vmt_validation_report.csv",
    }
    return {name: pd.read_csv(PROCESSED_DIR / filename) for name, filename in files.items()}


def copy_data_products() -> None:
    for path in sorted(PROCESSED_DIR.glob("*.csv")):
        shutil.copy2(path, REPORT_DATA_DIR / path.name)


def save_revenue_chart(revenue: pd.DataFrame) -> str:
    path = ASSET_DIR / "revenue_baseline_actual_gap.png"
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    years = revenue["year"]
    ax.plot(
        years,
        revenue["baseline_all_ice_state_gas_tax_revenue"] / 1e9,
        marker="o",
        linewidth=2.4,
        color=COLORS["baseline"],
        label="All-ICE baseline",
    )
    ax.plot(
        years,
        revenue["actual_modeled_state_gas_tax_revenue"] / 1e9,
        marker="o",
        linewidth=2.4,
        color=COLORS["actual"],
        label="Actual modeled fleet",
    )
    ax.bar(
        years,
        revenue["state_revenue_gap_due_to_electrification"] / 1e9,
        color=COLORS["gap"],
        alpha=0.24,
        label="Electrification gap",
    )
    ax.set_title("California State Gas-Tax Revenue: All-ICE Baseline vs Actual Fleet", fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("Revenue ($ billions)")
    ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("$%.1fB"))
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=170)
    plt.close(fig)
    return path.name


def save_ruc_rates_chart(revenue: pd.DataFrame) -> str:
    path = ASSET_DIR / "ruc_rates_to_close_gap.png"
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    years = revenue["year"]
    ax.plot(
        years,
        revenue["uniform_ruc_rate_to_close_gap_per_mile"] * 100,
        marker="o",
        linewidth=2.4,
        color=COLORS["uniform"],
        label="Uniform RUC",
    )
    ax.plot(
        years,
        revenue["ev_only_ruc_rate_to_close_gap_per_mile"] * 100,
        marker="o",
        linewidth=2.4,
        color=COLORS["ev_only"],
        label="EV-only RUC",
    )
    ax.set_title("RUC Rates Needed To Close State Gas-Tax Gap", fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("Rate (cents per mile)")
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=170)
    plt.close(fig)
    return path.name


def save_fleet_share_chart(fleet: pd.DataFrame) -> str:
    path = ASSET_DIR / "fleet_share_by_class.png"
    pivot = fleet.pivot_table(index="year", columns="class", values="vehicle_share", aggfunc="sum").fillna(0)
    ordered_cols = [c for c in COLORS if c in pivot.columns]
    pivot = pivot[ordered_cols] * 100

    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    bottoms = None
    for col in pivot.columns:
        vals = pivot[col]
        ax.bar(
            pivot.index,
            vals,
            bottom=bottoms,
            width=0.64,
            color=COLORS.get(col, "#999999"),
            label=col,
            edgecolor="white",
            linewidth=0.8,
        )
        bottoms = vals if bottoms is None else bottoms + vals
    ax.set_title("Fleet Composition By Fuel Class", fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("Vehicle share (%)")
    ax.set_ylim(0, 100)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(frameon=False, ncol=3, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.13))
    fig.tight_layout()
    fig.savefig(path, dpi=170)
    plt.close(fig)
    return path.name


def save_vmt_chart(vmt: pd.DataFrame) -> str:
    path = ASSET_DIR / "vmt_by_class.png"
    pivot = vmt.pivot_table(index="year", columns="class", values="estimated_vmt", aggfunc="sum").fillna(0) / 1e9
    ordered_cols = [c for c in COLORS if c in pivot.columns]
    pivot = pivot[ordered_cols]

    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    bottoms = None
    for col in pivot.columns:
        vals = pivot[col]
        ax.bar(
            pivot.index,
            vals,
            bottom=bottoms,
            width=0.64,
            color=COLORS.get(col, "#999999"),
            label=col,
            edgecolor="white",
            linewidth=0.8,
        )
        bottoms = vals if bottoms is None else bottoms + vals
    ax.set_title("Estimated VMT By Class", fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("VMT (billion miles)")
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(frameon=False, ncol=3, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.13))
    fig.tight_layout()
    fig.savefig(path, dpi=170)
    plt.close(fig)
    return path.name


def save_sensitivity_chart(sensitivity: pd.DataFrame) -> str:
    path = ASSET_DIR / "vmt_sensitivity_2026.png"
    latest_year = int(sensitivity["year"].max())
    latest = sensitivity[sensitivity["year"].eq(latest_year)].copy()
    latest["uniform_cents"] = latest["uniform_ruc_rate_to_close_gap_per_mile"] * 100
    latest["ev_only_cents"] = latest["ev_only_ruc_rate_to_close_gap_per_mile"] * 100
    latest = latest.sort_values("uniform_cents")

    fig, ax = plt.subplots(figsize=(10, 5.6))
    y = range(len(latest))
    ax.barh(y, latest["ev_only_cents"], color=COLORS["ev_only"], alpha=0.72, label="EV-only RUC")
    ax.barh(y, latest["uniform_cents"], color=COLORS["uniform"], alpha=0.95, label="Uniform RUC")
    ax.set_yticks(list(y))
    ax.set_yticklabels(latest["vmt_scenario"], fontsize=8)
    ax.set_xlabel("Rate needed to close gap (cents/mile)")
    ax.set_title(f"How VMT Assumptions Move RUC Rates ({latest_year})", fontweight="bold")
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=170)
    plt.close(fig)
    return path.name


def latest_rows(data: dict[str, pd.DataFrame]) -> dict[str, object]:
    revenue = data["revenue"]
    latest_year = int(revenue["year"].max())
    latest_revenue = revenue[revenue["year"].eq(latest_year)].iloc[0]
    latest_fleet = data["fleet"][data["fleet"]["year"].eq(latest_year)].copy()
    latest_vmt = data["vmt"][data["vmt"]["year"].eq(latest_year)].copy()
    return {
        "latest_year": latest_year,
        "revenue": latest_revenue,
        "fleet": latest_fleet,
        "vmt": latest_vmt,
    }


def build_html(data: dict[str, pd.DataFrame], chart_files: list[str]) -> None:
    latest = latest_rows(data)
    r = latest["revenue"]
    vmt_methods = ", ".join(sorted(data["vmt"]["method"].dropna().unique()))
    observed_note = "CDTFA observed revenue is available through 2025 in the current pull."
    sensitivity = data["sensitivity"]
    latest_sens = sensitivity[sensitivity["year"].eq(sensitivity["year"].max())].copy()
    gap_min = latest_sens["state_revenue_gap_due_to_electrification"].min() / 1e9
    gap_max = latest_sens["state_revenue_gap_due_to_electrification"].max() / 1e9
    uniform_min = latest_sens["uniform_ruc_rate_to_close_gap_per_mile"].min() * 100
    uniform_max = latest_sens["uniform_ruc_rate_to_close_gap_per_mile"].max() * 100
    ev_min = latest_sens["ev_only_ruc_rate_to_close_gap_per_mile"].min() * 100
    ev_max = latest_sens["ev_only_ruc_rate_to_close_gap_per_mile"].max() * 100
    validation = data["vmt_validation"]
    validation_rows = "\n".join(
        f"<tr><td>{html_escape(row['validation_item'])}</td><td>{html_escape(row['validation_type'])}</td><td>{html_escape(row['status'])}</td><td>{html_escape(row['current_result'])}</td></tr>"
        for _, row in validation.iterrows()
    )

    fleet_rows = latest["fleet"].sort_values("vehicle_share", ascending=False)
    fleet_table = "\n".join(
        f"<tr><td>{row['class']}</td><td>{row['vehicle_count']:,.0f}</td><td>{row['vehicle_share']*100:.1f}%</td></tr>"
        for _, row in fleet_rows.iterrows()
    )

    quality_passes = int(data["quality"]["passes"].sum())
    quality_total = int(len(data["quality"]))

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>California RUC Revenue Summary</title>
  <style>
    :root {{
      --ink: #18212f;
      --muted: #657181;
      --line: #d8dee7;
      --paper: #f7f8fb;
      --panel: #ffffff;
      --accent: #2f7d62;
      --warn: #b94a48;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--ink);
      background: var(--paper);
      line-height: 1.45;
    }}
    header {{
      background: #ffffff;
      border-bottom: 1px solid var(--line);
      padding: 34px 40px 28px;
    }}
    main {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 28px 28px 44px;
    }}
    h1 {{
      margin: 0 0 8px;
      font-size: 34px;
      letter-spacing: 0;
    }}
    h2 {{
      margin: 0 0 14px;
      font-size: 20px;
    }}
    p {{ margin: 0 0 12px; }}
    .subtitle {{
      color: var(--muted);
      max-width: 860px;
      font-size: 16px;
    }}
    .cards {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }}
    .card, .section {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 18px;
    }}
    .card .label {{
      color: var(--muted);
      font-size: 13px;
      margin-bottom: 6px;
    }}
    .card .value {{
      font-size: 25px;
      font-weight: 750;
      white-space: nowrap;
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 18px;
      margin-bottom: 18px;
    }}
    .chart {{
      width: 100%;
      display: block;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #fff;
    }}
    .section {{
      margin-bottom: 18px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 14px;
    }}
    th, td {{
      text-align: left;
      padding: 9px 8px;
      border-bottom: 1px solid var(--line);
    }}
    th {{
      color: var(--muted);
      font-weight: 650;
    }}
    .note {{
      color: var(--muted);
      font-size: 14px;
    }}
    .two-col {{
      display: grid;
      grid-template-columns: 1.1fr 0.9fr;
      gap: 18px;
      align-items: start;
    }}
    ul {{
      margin: 0;
      padding-left: 20px;
    }}
    li {{ margin-bottom: 7px; }}
    @media (max-width: 900px) {{
      header {{ padding: 28px 22px; }}
      main {{ padding: 22px; }}
      .cards, .grid, .two-col {{ grid-template-columns: 1fr; }}
      .card .value {{ white-space: normal; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>California Road User Charge Revenue Summary</h1>
    <p class="subtitle">Data-first summary for the initial task sheet: all-ICE baseline revenue, actual modeled gas-tax revenue, electrification revenue gap, and first RUC rates needed to close the gap.</p>
  </header>
  <main>
    <section class="cards">
      <div class="card"><div class="label">{latest['latest_year']} all-ICE baseline</div><div class="value">{money_b(r['baseline_all_ice_state_gas_tax_revenue'])}</div></div>
      <div class="card"><div class="label">{latest['latest_year']} actual modeled revenue</div><div class="value">{money_b(r['actual_modeled_state_gas_tax_revenue'])}</div></div>
      <div class="card"><div class="label">Electrification revenue gap</div><div class="value">{money_b(r['state_revenue_gap_due_to_electrification'])}</div></div>
      <div class="card"><div class="label">Uniform RUC rate</div><div class="value">{cents(r['uniform_ruc_rate_to_close_gap_per_mile'])}</div></div>
    </section>

    <section class="grid">
      <div class="section"><img class="chart" src="assets/{chart_files[0]}" alt="Revenue comparison chart"></div>
      <div class="section"><img class="chart" src="assets/{chart_files[1]}" alt="RUC rates chart"></div>
      <div class="section"><img class="chart" src="assets/{chart_files[2]}" alt="Fleet share chart"></div>
      <div class="section"><img class="chart" src="assets/{chart_files[3]}" alt="VMT by class chart"></div>
      <div class="section"><img class="chart" src="assets/{chart_files[4]}" alt="VMT sensitivity chart"></div>
    </section>

    <section class="two-col">
      <div class="section">
        <h2>What The Current Results Say</h2>
        <ul>
          <li>The current first-pass model estimates a {latest['latest_year']} state gas-tax revenue gap of <strong>{money_b(r['state_revenue_gap_due_to_electrification'])}</strong> versus an all-ICE baseline.</li>
          <li>A uniform per-mile RUC across all VMT would need to be about <strong>{cents(r['uniform_ruc_rate_to_close_gap_per_mile'])}</strong> to close that modeled state gap.</li>
          <li>An EV-only RUC would need to be much higher, about <strong>{cents(r['ev_only_ruc_rate_to_close_gap_per_mile'])}</strong>, because it spreads the gap over only BEV miles.</li>
          <li>The current VMT method is <strong>{vmt_methods}</strong>, so the main next data improvement is replacing equal-miles-per-vehicle with EMFAC or NHTS-derived class mileage.</li>
          <li>Across the new VMT sensitivity scenarios, the {latest['latest_year']} gap ranges from <strong>${gap_min:.2f}B to ${gap_max:.2f}B</strong>; uniform RUC ranges from <strong>{uniform_min:.3f} to {uniform_max:.3f} cents/mile</strong>; EV-only RUC ranges from <strong>{ev_min:.3f} to {ev_max:.3f} cents/mile</strong>.</li>
        </ul>
      </div>
      <div class="section">
        <h2>{latest['latest_year']} Fleet Snapshot</h2>
        <table>
          <thead><tr><th>Class</th><th>Vehicles</th><th>Share</th></tr></thead>
          <tbody>{fleet_table}</tbody>
        </table>
      </div>
    </section>

    <section class="section">
      <h2>Data And QA Status</h2>
      <p>Processed CSVs are copied into <code>reports/ruc_summary/data/</code>. The quality check table currently has <strong>{quality_passes}/{quality_total}</strong> passing checks.</p>
      <p class="note">{observed_note} The generated headline uses California state gas-tax rates so it is comparable with CDTFA gasoline revenue. Combined state + federal values are kept in the CSV for reference.</p>
    </section>

    <section class="section">
      <h2>VMT Validation Status</h2>
      <table>
        <thead><tr><th>Check</th><th>Type</th><th>Status</th><th>Current result</th></tr></thead>
        <tbody>{validation_rows}</tbody>
      </table>
    </section>
  </main>
</body>
</html>
"""
    (REPORT_DIR / "index.html").write_text(html, encoding="utf-8")


def build_markdown_summary(data: dict[str, pd.DataFrame]) -> None:
    latest = latest_rows(data)
    r = latest["revenue"]
    methods = ", ".join(sorted(data["vmt"]["method"].dropna().unique()))
    validation = data["vmt_validation"]
    revenue_validation = validation[
        validation["validation_item"].eq("Modeled revenue vs CDTFA observed revenue")
    ]
    revenue_validation_text = (
        revenue_validation.iloc[0]["current_result"]
        if not revenue_validation.empty
        else "Not available"
    )
    text = f"""# California RUC Revenue Summary

## Latest Headline Results ({latest['latest_year']})

- All-ICE baseline state gas-tax revenue: {money_b(r['baseline_all_ice_state_gas_tax_revenue'])}
- Actual modeled state gas-tax revenue: {money_b(r['actual_modeled_state_gas_tax_revenue'])}
- Revenue gap due to electrification: {money_b(r['state_revenue_gap_due_to_electrification'])}
- Uniform RUC rate to close gap: {cents(r['uniform_ruc_rate_to_close_gap_per_mile'])}
- EV-only RUC rate to close gap: {cents(r['ev_only_ruc_rate_to_close_gap_per_mile'])}

## Main Caveat

Current VMT method: `{methods}`.

This assumes equal annual miles per vehicle across classes, then scales class VMT to match FHWA statewide VMT. The most important next improvement is replacing this with EMFAC VMT by class or NHTS-derived annual-mile multipliers.

## Validation Status

- Hard check: class VMT totals are scaled to FHWA statewide VMT.
- Hard check: vehicle shares sum to 100% by year.
- Indirect check: {revenue_validation_text}.
- Provisional assumption: the class split still assumes equal annual miles per vehicle until EMFAC/NHTS is added.

## Report Files

- `index.html`: one-page visual report
- `assets/`: generated charts
- `data/`: copied CSV data products
- `data/revenue_sensitivity_by_vmt_assumption.csv`: VMT assumption stress tests
- `data/vmt_validation_report.csv`: validation vs. assumption status
"""
    (REPORT_DIR / "summary.md").write_text(text, encoding="utf-8")


def main() -> None:
    ensure_dirs()
    data = load_data()
    copy_data_products()
    chart_files = [
        save_revenue_chart(data["revenue"]),
        save_ruc_rates_chart(data["revenue"]),
        save_fleet_share_chart(data["fleet"]),
        save_vmt_chart(data["vmt"]),
        save_sensitivity_chart(data["sensitivity"]),
    ]
    build_html(data, chart_files)
    build_markdown_summary(data)
    print(f"Wrote report to {REPORT_DIR / 'index.html'}")
    print(f"Wrote summary to {REPORT_DIR / 'summary.md'}")


if __name__ == "__main__":
    main()
