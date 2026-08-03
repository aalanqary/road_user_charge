from __future__ import annotations

from pathlib import Path

import pandas as pd


DOC_PATH = Path("docs/VMT_TWO_TRACK_DELIVERABLE.md")
DATA_DIR = Path("data/processed")


def fmt_b(value: float) -> str:
    return f"{value / 1e9:.2f}B"


def fmt_money(value: float) -> str:
    return f"${value / 1e9:.2f}B"


def main() -> None:
    revenue = pd.read_csv(DATA_DIR / "revenue_by_vmt_method.csv")
    vmt_methods = pd.read_csv(DATA_DIR / "vmt_method_comparison.csv")
    status = pd.read_csv(DATA_DIR / "spatial_overlay_status.csv")
    zip_fleet = pd.read_csv(DATA_DIR / "dmv_zip_fleet_by_class.csv")
    grid_summary_path = DATA_DIR / "spatial_vmt_grid_summary.csv"
    grid_validation_path = DATA_DIR / "spatial_vmt_grid_validation.csv"
    grid_summary = pd.read_csv(grid_summary_path) if grid_summary_path.exists() else pd.DataFrame()
    grid_validation = pd.read_csv(grid_validation_path) if grid_validation_path.exists() else pd.DataFrame()

    latest_year = int(revenue["year"].max())
    latest_revenue = revenue[revenue["year"].eq(latest_year)].copy()
    fallback = latest_revenue[latest_revenue["vmt_method_id"].eq("method1_vehicle_share_fallback")].iloc[0]
    emfac = latest_revenue[latest_revenue["vmt_method_id"].eq("method3_emfac_upgrade")].iloc[0]

    latest_vmt = vmt_methods[vmt_methods["year"].eq(latest_year)].copy()
    emfac_vmt = latest_vmt[latest_vmt["vmt_method_id"].eq("method3_emfac_upgrade")]
    class_lines = []
    for _, row in emfac_vmt.sort_values("class").iterrows():
        class_lines.append(
            f"| {row['class']} | {fmt_b(row['estimated_vmt'])} | {row['annual_miles_per_vehicle']:,.0f} |"
        )

    zip_count = zip_fleet["zip_code"].nunique()
    total_zip_vehicles = zip_fleet.drop_duplicates("zip_code")["zip_total_vehicles"].sum()
    top_bev = (
        zip_fleet[zip_fleet["class"].eq("Battery Electric")]
        .sort_values("vehicle_count", ascending=False)
        .head(5)
    )
    top_bev_lines = [
        f"| {row['zip_code']} | {row['vehicle_count']:,.0f} | {row['fleet_share'] * 100:.2f}% |"
        for _, row in top_bev.iterrows()
    ]

    traffic_status = status[status["task"].eq("traffic_vmt_controls")]["status"].iloc[0]
    overlay_status = status[status["task"].eq("spatial_vmt_overlay")]["status"].iloc[0]
    grid_status = "complete" if not grid_summary.empty else "not_built"

    lines = [
        "# VMT Two-Track Deliverable",
        "",
        "This separates the work into two clean tasks: EMFAC for class-level VMT, and DMV plus traffic data for spatial allocation.",
        "",
        "## Track 1: EMFAC Class VMT",
        "",
        "**Purpose:** replace the equal-miles fallback with CARB EMFAC activity estimates by fuel/class.",
        "",
        f"Latest modeled year: {latest_year}",
        "",
        "| Result | Vehicle-share fallback | EMFAC upgrade |",
        "|---|---:|---:|",
        f"| BEV VMT | {fmt_b(fallback['ev_vmt'])} mi | {fmt_b(emfac['ev_vmt'])} mi |",
        f"| State revenue gap | {fmt_money(fallback['state_revenue_gap_due_to_electrification'])} | {fmt_money(emfac['state_revenue_gap_due_to_electrification'])} |",
        f"| Uniform RUC | {fallback['uniform_ruc_cents_per_mile']:.3f} cents/mi | {emfac['uniform_ruc_cents_per_mile']:.3f} cents/mi |",
        f"| EV-only RUC | {fallback['ev_only_ruc_cents_per_mile']:.3f} cents/mi | {emfac['ev_only_ruc_cents_per_mile']:.3f} cents/mi |",
        "",
        "EMFAC class VMT, scaled to the statewide control total:",
        "",
        "| Class | EMFAC-controlled VMT | Annual miles per vehicle |",
        "|---|---:|---:|",
        *class_lines,
        "",
        "**Verification approach:** check that class VMT sums to the statewide VMT control, compare modeled gasoline-tax revenue against CDTFA observed revenue, compare EMFAC population/fleet mix against DMV, and keep fallback/multiplier sensitivity results visible.",
        "",
        "## Track 2: DMV ZIP + Traffic Overlay",
        "",
        "**Purpose:** estimate where VMT and vehicle classes are distributed spatially.",
        "",
        f"The DMV ZIP processing is complete for {zip_count:,} ZIP codes and {total_zip_vehicles:,.0f} registered vehicles.",
        "",
        "Top BEV ZIPs in the DMV file:",
        "",
        "| ZIP | BEV vehicles | BEV fleet share |",
        "|---|---:|---:|",
        *top_bev_lines,
        "",
        f"Traffic control status: `{traffic_status}`.",
        f"Spatial overlay status: `{overlay_status}`.",
        f"Grid VMT distribution status: `{grid_status}`.",
        "",
        "The overlay is ready to run once a ZIP/geography-level traffic VMT file is available. Use:",
        "",
        "```bash",
        ".venv/bin/python build_spatial_overlay_task.py --traffic-csv path/to/traffic_vmt_by_geography.csv",
        "```",
        "",
        "Expected traffic input columns:",
        "",
        "| Column | Meaning |",
        "|---|---|",
        "| `geography_id` or `zip_code` | five-digit ZIP for the current first version |",
        "| `dvmt` or `daily_vmt` | daily VMT, annualized by the script |",
        "| `annual_vmt` or `avmt` | annual VMT, used directly |",
        "| `source` | Tracking California bulk export, Caltrans fallback, or other source note |",
        "",
        "## Grid VMT Output Now Available",
        "",
        "A grid-level class VMT distribution has also been built from Caltrans AADT/postmile segment proxies, nearest DMV ZIP fleet shares, and EMFAC class controls.",
        "",
        f"Grid cells: {grid_summary['grid_id'].nunique():,}" if not grid_summary.empty else "Grid cells: not built",
        f"Total grid VMT: {grid_summary['grid_vmt_control'].sum() / 1e9:.2f}B" if not grid_summary.empty else "Total grid VMT: not built",
        "",
        "Use this file for the current class distribution of VMT across California grid cells:",
        "",
        "```text",
        "data/processed/spatial_vmt_grid_summary.csv",
        "```",
        "",
        "Validation:",
        "",
        "| Check | Value | Passes |",
        "|---|---:|---:|",
        *[
            f"| {row['check']} | {row['value']:.6g} | {row['passes']} |"
            for _, row in grid_validation.iterrows()
        ],
        "",
        "## How The Two Tracks Connect Later",
        "",
        "Keep them separate analytically, then connect them only as controls:",
        "",
        "```text",
        "Rows: traffic-derived VMT by geography",
        "Columns: EMFAC-controlled VMT by vehicle class",
        "Seed: DMV ZIP fleet shares",
        "Method: iterative proportional fitting / raking",
        "```",
        "",
        "This framing avoids mixing up two different claims: EMFAC estimates class activity, while the DMV/traffic overlay estimates spatial distribution.",
        "",
        "## Files Created",
        "",
        "- `docs/TASK_EMFAC_CLASS_VMT_AND_VERIFICATION.md`",
        "- `docs/TASK_SPATIAL_DMV_TRAFFIC_OVERLAY.md`",
        "- `data/processed/dmv_zip_fleet_by_class.csv`",
        "- `data/processed/dmv_zip_fleet_summary.csv`",
        "- `data/processed/spatial_overlay_status.csv`",
        "- `data/assumptions/traffic_vmt_by_geography_template.csv`",
        "- `data/processed/caltrans_aadt_segment_vmt_proxy.csv`",
        "- `data/processed/caltrans_aadt_grid_controls.csv`",
        "- `data/processed/spatial_vmt_grid_by_class.csv`",
        "- `data/processed/spatial_vmt_grid_summary.csv`",
        "- `data/processed/spatial_vmt_grid_validation.csv`",
        "- `docs/SPATIAL_VMT_GRID_DISTRIBUTION.md`",
    ]
    DOC_PATH.write_text("\n".join(lines) + "\n")
    print(f"Wrote {DOC_PATH}")


if __name__ == "__main__":
    main()
