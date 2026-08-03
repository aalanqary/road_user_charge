from __future__ import annotations

from pathlib import Path

import pandas as pd


def money_b(value: float) -> str:
    return f"${value / 1e9:.2f}B"


def miles_b(value: float) -> str:
    return f"{value / 1e9:.2f}B"


def write_outputs(
    out_dir: Path,
    calendar_vmt: pd.DataFrame,
    period_vmt: pd.DataFrame,
    baseline: dict[str, float],
    class_results: pd.DataFrame,
    rates: pd.DataFrame,
    summary: pd.DataFrame,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    calendar_vmt.to_csv(out_dir / "calendar_projection_inputs.csv", index=False)
    period_vmt.to_csv(out_dir / "vmt_by_class.csv", index=False)
    pd.DataFrame([baseline]).to_csv(out_dir / "baseline_revenue.csv", index=False)
    class_results.to_csv(out_dir / "current_revenue_by_class.csv", index=False)
    rates.to_csv(out_dir / "ruc_rates.csv", index=False)
    summary.to_csv(out_dir / "summary.csv", index=False)
    write_markdown(summary, class_results, rates, out_dir)


def write_markdown(
    summary: pd.DataFrame,
    class_results: pd.DataFrame,
    rates: pd.DataFrame,
    out_dir: Path,
) -> None:
    row = summary.iloc[0]
    lines = [
        f"# RUC Model Results: {row['period']}",
        "",
        "## Summary",
        "",
        "This Road User Charge evaluation estimates VMT by class, computes an all-ICE revenue target, compares that target to current gasoline-tax revenue, and calculates cents-per-mile rates.",
        "",
        "| Metric | Result |",
        "|---|---:|",
        f"| Total VMT | {miles_b(row['total_vmt'])} |",
        f"| Modeled gasoline gallons | {row['modeled_gasoline_gallons'] / 1e9:.2f}B |",
        f"| Current gasoline-tax revenue | {money_b(row['current_modeled_gasoline_tax_revenue'])} |",
        f"| All-ICE revenue target | {money_b(row['all_ice_revenue_target'])} |",
        f"| Revenue gap | {money_b(row['revenue_gap_vs_all_ice'])} |",
        "",
        "## RUC Scenarios",
        "",
        "| Scenario | Charge base | Rate |",
        "|---|---|---:|",
    ]
    for _, rate in rates.iterrows():
        lines.append(
            f"| {rate['scenario']} | {rate['charge_base']} | {rate['ruc_cents_per_mile']:.3f} c/mi |"
        )
    lines.extend(
        [
            "",
            "## VMT And Current Revenue By Class",
            "",
            "| Class | VMT | Gasoline gallons | Gasoline-tax revenue |",
            "|---|---:|---:|---:|",
        ]
    )
    for _, item in class_results.iterrows():
        lines.append(
            f"| {item['class']} | {miles_b(item['estimated_vmt'])} | "
            f"{item['modeled_gasoline_gallons'] / 1e9:.2f}B | "
            f"{money_b(item['modeled_state_gasoline_tax_revenue'])} |"
        )
    lines.extend(
        [
            "",
            "## Assumptions",
            "",
            "- Historical processed values are used when available.",
            "- Future statewide VMT, fleet counts, and tax rates are projected using a simple linear trend.",
            "- Fuel efficiency stays at the latest available class-level value unless the input file is updated.",
            "- Diesel is excluded from gasoline-tax revenue; BEVs have zero gasoline gallons.",
        ]
    )
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n")

