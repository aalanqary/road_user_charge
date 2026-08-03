from __future__ import annotations

import argparse
from pathlib import Path

from src.ruc_model.baseline_revenue import compute_all_ice_baseline
from src.ruc_model.current_revenue import compute_current_revenue
from src.ruc_model.inputs import load_model_inputs
from src.ruc_model.periods import period_years
from src.ruc_model.reporting import write_outputs
from src.ruc_model.ruc_rates import build_summary, compute_ruc_rates
from src.ruc_model.vmt import collapse_to_period, projected_calendar_inputs


OUTPUT_DIR = Path("outputs")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run reusable RUC model for a year, fiscal year, or year range.")
    parser.add_argument(
        "--period",
        required=True,
        help="Use YYYY for one calendar year or YYYY-YYYY for a range/fiscal year.",
    )
    parser.add_argument(
        "--period-type",
        choices=["calendar", "fiscal"],
        default="calendar",
        help="calendar averages all years in the period; fiscal treats YYYY-YYYY as one fiscal-year bridge.",
    )
    parser.add_argument(
        "--target",
        choices=["all_ice"],
        default="all_ice",
        help="Revenue target for RUC rates. Currently supports all_ice baseline revenue.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional output directory. Defaults to outputs/<period-type>_<period>.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    years = period_years(args.period)
    out_dir = Path(args.output_dir) if args.output_dir else OUTPUT_DIR / f"{args.period_type}_{args.period}"

    vmt, fleet, tax, efficiency = load_model_inputs()
    calendar_vmt, calendar_tax = projected_calendar_inputs(years, vmt, fleet, tax)
    period_vmt, period_tax = collapse_to_period(calendar_vmt, calendar_tax, args.period, args.period_type)

    if args.target != "all_ice":
        raise ValueError("Only --target all_ice is currently implemented.")

    baseline = compute_all_ice_baseline(period_vmt, period_tax, efficiency)
    class_results, current = compute_current_revenue(period_vmt, period_tax, efficiency)
    rates = compute_ruc_rates(class_results, baseline["target_revenue"], current["current_revenue"])
    summary = build_summary(args.period, args.period_type, class_results, baseline, current, rates)

    write_outputs(out_dir, calendar_vmt, period_vmt, baseline, class_results, rates, summary)

    row = summary.iloc[0]
    print(f"Wrote model outputs to {out_dir}")
    print(f"Period: {args.period} ({args.period_type})")
    print(f"Revenue target: {args.target}")
    print(f"Current gasoline-tax revenue: ${row['current_modeled_gasoline_tax_revenue'] / 1e9:.2f}B")
    print(f"All-ICE target: ${row['all_ice_revenue_target'] / 1e9:.2f}B")
    print(f"Revenue gap: ${row['revenue_gap_vs_all_ice'] / 1e9:.2f}B")
    print(f"All-vehicle gap RUC: {row['ruc_all_vehicles_gap_cents_per_mile']:.3f} c/mi")
    print(f"BEV-only gap RUC: {row['ruc_bev_only_gap_cents_per_mile']:.3f} c/mi")


if __name__ == "__main__":
    main()
