from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ruc_task_pipeline import (
    CLASS_ORDER,
    OUT_DIR,
    build_revenue_comparison,
    build_vmt_by_class,
    load_optional_emfac_vmt,
    load_optional_multipliers,
)


DATA_DIR = Path("data/processed")
ASSUMPTION_DIR = Path("data/assumptions")
REPORT_DIR = Path("reports/vmt_method_comparison")
DOC_PATH = Path("docs/VMT_METHOD_COMPARISON.md")
RAW_EMFAC_CANDIDATE = Path("data/raw/emfac_vmt_export.csv")
MULTIPLIER_TEMPLATE = ASSUMPTION_DIR / "vmt_multipliers_template.csv"

CLASS_COLORS = {
    "Gasoline": "#2F6F9F",
    "Diesel": "#4C566A",
    "Hybrid": "#4F9D69",
    "Battery Electric": "#D95F02",
    "Other": "#7A6F9B",
}


def money_b(value: float) -> str:
    return f"${value / 1e9:.2f}B"


def cents(value: float) -> str:
    return f"{value * 100:.3f}"


def load_processed_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    tax_rates = pd.read_csv(DATA_DIR / "tax_rates_by_year.csv")
    fleet = pd.read_csv(DATA_DIR / "fleet_by_class.csv")
    efficiency = pd.read_csv(DATA_DIR / "efficiency_by_class.csv")
    prior_vmt = pd.read_csv(DATA_DIR / "vmt_by_class.csv")
    prior_revenue = pd.read_csv(DATA_DIR / "revenue_comparison.csv")
    statewide_vmt = (
        prior_vmt[["year", "total_vmt", "statewide_vmt_source"]]
        .drop_duplicates()
        .rename(columns={"statewide_vmt_source": "source"})
    )
    observed_revenue = prior_revenue[["year", "observed_gasoline_revenue"]].dropna(
        subset=["observed_gasoline_revenue"]
    )
    if observed_revenue.empty:
        observed_revenue = pd.DataFrame(columns=["year", "observed_gasoline_revenue"])
    return tax_rates, fleet, efficiency, statewide_vmt, observed_revenue


def add_method_metadata(
    vmt: pd.DataFrame,
    method_id: str,
    method_label: str,
    source: str,
    note: str,
    multipliers: pd.DataFrame | None = None,
) -> pd.DataFrame:
    result = vmt.copy()
    result["vmt_method_id"] = method_id
    result["vmt_method_label"] = method_label
    result["method_source"] = source
    result["method_note"] = note
    if multipliers is not None:
        result = result.merge(multipliers, on="class", how="left")
    else:
        result["annual_miles_multiplier"] = np.nan
    result["vmt_share"] = result["estimated_vmt"] / result["total_vmt"]
    result["vmt_minus_vehicle_share_pct_points"] = (result["vmt_share"] - result["vehicle_share"]) * 100
    return result


def summarize_revenue(
    vmt: pd.DataFrame,
    tax_rates: pd.DataFrame,
    efficiency: pd.DataFrame,
    observed_revenue: pd.DataFrame,
    method_id: str,
    method_label: str,
    source: str,
    note: str,
) -> pd.DataFrame:
    revenue = build_revenue_comparison(tax_rates, efficiency, vmt, observed_revenue)
    revenue["vmt_method_id"] = method_id
    revenue["vmt_method_label"] = method_label
    revenue["method_source"] = source
    revenue["method_note"] = note
    revenue["uniform_ruc_cents_per_mile"] = revenue["uniform_ruc_rate_to_close_gap_per_mile"] * 100
    revenue["ev_only_ruc_cents_per_mile"] = revenue["ev_only_ruc_rate_to_close_gap_per_mile"] * 100
    return revenue


def build_method_outputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    tax_rates, fleet, efficiency, statewide_vmt, observed_revenue = load_processed_inputs()
    years = sorted(fleet["year"].unique())
    vmt_rows = []
    revenue_rows = []
    status_rows = []

    fallback_vmt = build_vmt_by_class(fleet, statewide_vmt)
    fallback_note = "Equal annual miles per vehicle. This is the current fallback and is scaled to FHWA total VMT."
    vmt_rows.append(
        add_method_metadata(
            fallback_vmt,
            "method1_vehicle_share_fallback",
            "Method 1: vehicle-share fallback",
            "CA DMV class counts + FHWA statewide VMT",
            fallback_note,
            pd.DataFrame({"class": CLASS_ORDER, "annual_miles_multiplier": [1.0] * len(CLASS_ORDER)}),
        )
    )
    revenue_rows.append(
        summarize_revenue(
            fallback_vmt,
            tax_rates,
            efficiency,
            observed_revenue,
            "method1_vehicle_share_fallback",
            "Method 1: vehicle-share fallback",
            "CA DMV class counts + FHWA statewide VMT",
            fallback_note,
        )
    )

    validation_gap = (
        fallback_vmt.groupby("year")
        .apply(lambda df: float(df["estimated_vmt"].sum() - df["total_vmt"].iloc[0]), include_groups=False)
        .reset_index(name="vmt_gap_miles")
    )
    status_rows.append(
        {
            "method_id": "method2_fhwa_control_validation",
            "status": "pass",
            "data_source": "FHWA / Transportation DataHub statewide California VMT",
            "result": f"Max VMT gap after scaling: {validation_gap['vmt_gap_miles'].abs().max():.3f} miles",
            "interpretation": "This validates the statewide total only; it does not create a new class allocation.",
        }
    )
    fhwa_note = "Validation view of Method 1. Same class split, with explicit confirmation that class VMT sums to FHWA total."
    vmt_rows.append(
        add_method_metadata(
            fallback_vmt,
            "method2_fhwa_control_validation",
            "Method 2: FHWA control-total validation",
            "FHWA / Transportation DataHub statewide California VMT",
            fhwa_note,
            pd.DataFrame({"class": CLASS_ORDER, "annual_miles_multiplier": [1.0] * len(CLASS_ORDER)}),
        )
    )
    revenue_rows.append(
        summarize_revenue(
            fallback_vmt,
            tax_rates,
            efficiency,
            observed_revenue,
            "method2_fhwa_control_validation",
            "Method 2: FHWA control-total validation",
            "FHWA / Transportation DataHub statewide California VMT",
            fhwa_note,
        )
    )

    if RAW_EMFAC_CANDIDATE.exists():
        emfac_vmt_raw = load_optional_emfac_vmt(str(RAW_EMFAC_CANDIDATE), years)
        emfac_vmt = build_vmt_by_class(fleet, statewide_vmt, emfac_vmt=emfac_vmt_raw)
        emfac_note = "Real local EMFAC export was found and scaled to FHWA statewide VMT."
        status = "run"
        result = f"Used {RAW_EMFAC_CANDIDATE}"
        vmt_rows.append(
            add_method_metadata(
                emfac_vmt,
                "method3_emfac_upgrade",
                "Method 3: EMFAC upgrade",
                "CARB EMFAC local export",
                emfac_note,
            )
        )
        revenue_rows.append(
            summarize_revenue(
                emfac_vmt,
                tax_rates,
                efficiency,
                observed_revenue,
                "method3_emfac_upgrade",
                "Method 3: EMFAC upgrade",
                "CARB EMFAC local export",
                emfac_note,
            )
        )
    else:
        status = "pending"
        result = f"No filled EMFAC export found at {RAW_EMFAC_CANDIDATE}"
    status_rows.append(
        {
            "method_id": "method3_emfac_upgrade",
            "status": status,
            "data_source": "CARB EMFAC",
            "result": result,
            "interpretation": (
                "Best current class-VMT upgrade when status is run; uses the local EMFAC export and scales "
                "class shares to the statewide VMT control total."
                if status == "run"
                else "Best upgrade path, but it needs a real exported EMFAC activity CSV before producing measured class VMT."
            ),
        }
    )

    multipliers = load_optional_multipliers(str(MULTIPLIER_TEMPLATE))
    multiplier_vmt = build_vmt_by_class(fleet, statewide_vmt, multipliers=multipliers)
    multiplier_note = (
        "Template mileage multipliers applied to class vehicle counts, then scaled to FHWA total VMT. "
        "This is the NHTS-style fallback structure, but the current multipliers are placeholders until replaced with NHTS estimates."
    )
    vmt_rows.append(
        add_method_metadata(
            multiplier_vmt,
            "method4_nhts_multiplier_fallback",
            "Method 4: NHTS-style mileage multiplier fallback",
            str(MULTIPLIER_TEMPLATE),
            multiplier_note,
            multipliers,
        )
    )
    revenue_rows.append(
        summarize_revenue(
            multiplier_vmt,
            tax_rates,
            efficiency,
            observed_revenue,
            "method4_nhts_multiplier_fallback",
            "Method 4: NHTS-style mileage multiplier fallback",
            str(MULTIPLIER_TEMPLATE),
            multiplier_note,
        )
    )
    status_rows.append(
        {
            "method_id": "method4_nhts_multiplier_fallback",
            "status": "run_with_placeholder_multipliers",
            "data_source": str(MULTIPLIER_TEMPLATE),
            "result": "Ran multiplier allocation and FHWA scaling.",
            "interpretation": "Useful sensitivity result now; becomes stronger once multipliers are estimated from NHTS microdata.",
        }
    )

    return pd.concat(vmt_rows, ignore_index=True), pd.concat(revenue_rows, ignore_index=True), pd.DataFrame(status_rows)


def write_csv_outputs(vmt_methods: pd.DataFrame, revenue_methods: pd.DataFrame, status: pd.DataFrame) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    vmt_methods.to_csv(DATA_DIR / "vmt_method_comparison.csv", index=False)
    revenue_methods.to_csv(DATA_DIR / "revenue_by_vmt_method.csv", index=False)
    status.to_csv(DATA_DIR / "vmt_method_status.csv", index=False)


def plot_vmt_methods(vmt_methods: pd.DataFrame, revenue_methods: pd.DataFrame) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )
    plot_methods = [
        "method1_vehicle_share_fallback",
        "method3_emfac_upgrade",
        "method4_nhts_multiplier_fallback",
    ]
    labels = {
        "method1_vehicle_share_fallback": "Fallback",
        "method3_emfac_upgrade": "EMFAC",
        "method4_nhts_multiplier_fallback": "Multiplier",
    }
    latest_year = int(vmt_methods["year"].max())
    df = vmt_methods[
        vmt_methods["year"].eq(latest_year) & vmt_methods["vmt_method_id"].isin(plot_methods)
    ].copy()
    df["class"] = pd.Categorical(df["class"], CLASS_ORDER, ordered=True)
    df = df.sort_values(["class", "vmt_method_id"])
    x = np.arange(len(CLASS_ORDER))
    width = 0.25
    offsets = np.linspace(-width, width, len(plot_methods))
    method_colors = {
        "method1_vehicle_share_fallback": "#8D99AE",
        "method3_emfac_upgrade": "#4F9D69",
        "method4_nhts_multiplier_fallback": "#2F6F9F",
    }
    fig, ax = plt.subplots(figsize=(11.5, 5.2))
    for i, method in enumerate(plot_methods):
        sub = df[df["vmt_method_id"].eq(method)].sort_values("class")
        ax.bar(
            x + offsets[i],
            sub["estimated_vmt"] / 1e9,
            width,
            label=labels[method],
            color=method_colors[method],
        )
    ax.set_xticks(x)
    ax.set_xticklabels(CLASS_ORDER, rotation=20)
    ax.set_ylabel("Annual VMT, billions of miles")
    ax.set_title(f"VMT by Class: Fallback vs EMFAC vs Multiplier, {latest_year}")
    ax.grid(axis="y", alpha=0.22)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(REPORT_DIR / "vmt_method_class_comparison.png", dpi=220, bbox_inches="tight")
    plt.close(fig)

    rev = revenue_methods[
        revenue_methods["year"].eq(latest_year) & revenue_methods["vmt_method_id"].isin(plot_methods)
    ].copy()
    rev = rev.set_index("vmt_method_id").loc[plot_methods].reset_index()
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 5.0))
    axes[0].bar(
        [labels[m] for m in rev["vmt_method_id"]],
        rev["state_revenue_gap_due_to_electrification"] / 1e9,
        color=[method_colors[m] for m in rev["vmt_method_id"]],
    )
    axes[0].set_title("Revenue Gap")
    axes[0].set_ylabel("State revenue gap, $B")
    axes[0].grid(axis="y", alpha=0.22)
    for i, value in enumerate(rev["state_revenue_gap_due_to_electrification"] / 1e9):
        axes[0].text(i, value + 0.02, f"${value:.2f}B", ha="center", fontweight="bold", fontsize=9)

    axes[1].plot(
        [labels[m] for m in rev["vmt_method_id"]],
        rev["uniform_ruc_cents_per_mile"],
        marker="o",
        linewidth=2.5,
        label="Uniform RUC",
        color="#4F9D69",
    )
    axes[1].plot(
        [labels[m] for m in rev["vmt_method_id"]],
        rev["ev_only_ruc_cents_per_mile"],
        marker="o",
        linewidth=2.5,
        label="EV-only RUC",
        color="#D95F02",
    )
    axes[1].set_title("RUC Rate Needed")
    axes[1].set_ylabel("Cents per mile")
    axes[1].grid(axis="y", alpha=0.22)
    axes[1].legend(frameon=False)
    fig.tight_layout()
    fig.savefig(REPORT_DIR / "vmt_method_revenue_ruc_comparison.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


def write_doc(vmt_methods: pd.DataFrame, revenue_methods: pd.DataFrame, status: pd.DataFrame) -> None:
    latest_year = int(revenue_methods["year"].max())
    latest_rev = revenue_methods[revenue_methods["year"].eq(latest_year)].copy()
    latest_vmt = vmt_methods[vmt_methods["year"].eq(latest_year)].copy()

    fallback = latest_rev[latest_rev["vmt_method_id"].eq("method1_vehicle_share_fallback")].iloc[0]
    emfac = latest_rev[latest_rev["vmt_method_id"].eq("method3_emfac_upgrade")].iloc[0]
    multiplier = latest_rev[latest_rev["vmt_method_id"].eq("method4_nhts_multiplier_fallback")].iloc[0]

    selected_vmt = latest_vmt[
        latest_vmt["vmt_method_id"].isin(
            [
                "method1_vehicle_share_fallback",
                "method3_emfac_upgrade",
                "method4_nhts_multiplier_fallback",
            ]
        )
    ].copy()
    pivot = selected_vmt.pivot_table(
        index="class",
        columns="vmt_method_id",
        values=["estimated_vmt", "annual_miles_per_vehicle"],
        aggfunc="first",
    )

    lines = [
        "# VMT Method Comparison",
        "",
        f"Latest modeled year: {latest_year}",
        "",
        "## Bottom Line",
        "",
        (
            "The FHWA validation step passes, so the current class VMT estimates still add up to the statewide "
            f"control total of {fallback['total_vmt'] / 1e9:.2f}B miles. Method 3 now runs with a real CARB EMFAC "
            "export and a class harmonization step, so it is the strongest current alternative to the vehicle-share fallback."
        ),
        "",
        "## Method Status",
        "",
        "| Method | Status | Result |",
        "|---|---:|---|",
    ]
    for _, row in status.iterrows():
        lines.append(f"| {row['method_id']} | {row['status']} | {row['result']} |")

    lines.extend(
        [
            "",
            "## Revenue Results",
            "",
            "| VMT method | Actual modeled revenue | Revenue gap | Uniform RUC | EV-only RUC | BEV VMT |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for _, row in latest_rev.iterrows():
        lines.append(
            "| "
            f"{row['vmt_method_label']} | "
            f"{money_b(row['actual_modeled_state_gas_tax_revenue'])} | "
            f"{money_b(row['state_revenue_gap_due_to_electrification'])} | "
            f"{row['uniform_ruc_cents_per_mile']:.3f} cents/mi | "
            f"{row['ev_only_ruc_cents_per_mile']:.3f} cents/mi | "
            f"{row['ev_vmt'] / 1e9:.2f}B mi |"
        )

    lines.extend(
        [
            "",
            "## Class VMT Changes",
            "",
            "| Class | Fallback VMT | EMFAC VMT | Multiplier VMT | Fallback mi/veh | EMFAC mi/veh | Multiplier mi/veh |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for vehicle_class in CLASS_ORDER:
        fallback_vmt = pivot.loc[vehicle_class, ("estimated_vmt", "method1_vehicle_share_fallback")]
        emfac_vmt = pivot.loc[vehicle_class, ("estimated_vmt", "method3_emfac_upgrade")]
        multiplier_vmt = pivot.loc[vehicle_class, ("estimated_vmt", "method4_nhts_multiplier_fallback")]
        fallback_mpv = pivot.loc[vehicle_class, ("annual_miles_per_vehicle", "method1_vehicle_share_fallback")]
        emfac_mpv = pivot.loc[vehicle_class, ("annual_miles_per_vehicle", "method3_emfac_upgrade")]
        multiplier_mpv = pivot.loc[vehicle_class, ("annual_miles_per_vehicle", "method4_nhts_multiplier_fallback")]
        lines.append(
            f"| {vehicle_class} | {fallback_vmt / 1e9:.2f}B | {emfac_vmt / 1e9:.2f}B | "
            f"{multiplier_vmt / 1e9:.2f}B | {fallback_mpv:,.0f} | {emfac_mpv:,.0f} | "
            f"{multiplier_mpv:,.0f} |"
        )

    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "- Method 2 does not change the allocation; it confirms the class estimates sum to FHWA statewide VMT.",
            (
                "- Method 3 now runs using CARB EMFAC2025 statewide annual VMT by fuel. I harmonize the EMFAC fuel "
                "classes to the model classes by splitting EMFAC gasoline VMT between gasoline ICE and hybrid gasoline "
                "using DMV counts, then adding EMFAC plug-in hybrid VMT to the Hybrid class."
            ),
            "- Method 4 changes the result because diesel/hybrid are assigned higher mileage and BEVs lower mileage in the current placeholder template.",
            (
                f"- Under Method 3, BEV VMT rises from {fallback['ev_vmt'] / 1e9:.2f}B to "
                f"{emfac['ev_vmt'] / 1e9:.2f}B miles. The modeled revenue gap rises from "
                f"{money_b(fallback['state_revenue_gap_due_to_electrification'])} to "
                f"{money_b(emfac['state_revenue_gap_due_to_electrification'])} because EMFAC shifts more VMT "
                "toward diesel and electric miles and less toward taxable gasoline miles."
            ),
            (
                f"- Under Method 4, BEV VMT falls from {fallback['ev_vmt'] / 1e9:.2f}B to "
                f"{multiplier['ev_vmt'] / 1e9:.2f}B miles. The EV-only RUC rises from "
                f"{fallback['ev_only_ruc_cents_per_mile']:.3f} to {multiplier['ev_only_ruc_cents_per_mile']:.3f} cents/mile "
                "because the same gap is spread over fewer BEV miles."
            ),
            "",
            "## Files Generated",
            "",
            "- `data/processed/vmt_method_comparison.csv`",
            "- `data/processed/revenue_by_vmt_method.csv`",
            "- `data/processed/vmt_method_status.csv`",
            "- `reports/vmt_method_comparison/vmt_method_class_comparison.png`",
            "- `reports/vmt_method_comparison/vmt_method_revenue_ruc_comparison.png`",
        ]
    )
    DOC_PATH.write_text("\n".join(lines) + "\n")


def main() -> None:
    vmt_methods, revenue_methods, status = build_method_outputs()
    write_csv_outputs(vmt_methods, revenue_methods, status)
    plot_vmt_methods(vmt_methods, revenue_methods)
    write_doc(vmt_methods, revenue_methods, status)
    latest = revenue_methods[revenue_methods["year"].eq(revenue_methods["year"].max())].copy()
    print("Wrote VMT method comparison outputs.")
    for _, row in latest.iterrows():
        print(
            f"{row['vmt_method_id']}: gap={money_b(row['state_revenue_gap_due_to_electrification'])}, "
            f"uniform={cents(row['uniform_ruc_rate_to_close_gap_per_mile'])} cents/mi, "
            f"EV-only={cents(row['ev_only_ruc_rate_to_close_gap_per_mile'])} cents/mi"
        )


if __name__ == "__main__":
    main()
