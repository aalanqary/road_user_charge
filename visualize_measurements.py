from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


DATA_DIR = Path("data/processed")
OUT_DIR = Path("reports/measurement_visuals")
CLASS_ORDER = ["Gasoline", "Diesel", "Hybrid", "Battery Electric", "Other"]
CLASS_COLORS = {
    "Gasoline": "#2F6F9F",
    "Diesel": "#4C566A",
    "Hybrid": "#4F9D69",
    "Battery Electric": "#D95F02",
    "Other": "#7A6F9B",
}


def money_billions(value: float) -> str:
    return f"${value / 1e9:.2f}B"


def setup() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.titleweight": "bold",
            "axes.labelcolor": "#253041",
            "xtick.color": "#253041",
            "ytick.color": "#253041",
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )


def save(fig: plt.Figure, name: str) -> None:
    fig.tight_layout()
    fig.savefig(OUT_DIR / name, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_tax_rates() -> None:
    tax = pd.read_csv(DATA_DIR / "tax_rates_by_year.csv")
    row = tax[tax["year"] == tax["year"].max()].iloc[0]
    labels = ["CA gas", "Federal gas", "Combined gas", "CA diesel", "Federal diesel"]
    values = [
        row["state_gas_tax_per_gal"],
        row["federal_gas_tax_per_gal"],
        row["combined_gas_tax_per_gal"],
        row["state_diesel_tax_per_gal"],
        row["federal_diesel_tax_per_gal"],
    ]
    colors = ["#2F6F9F", "#8D99AE", "#17324D", "#4C566A", "#A7B0BE"]

    fig, ax = plt.subplots(figsize=(8, 4.8))
    bars = ax.bar(labels, values, color=colors)
    ax.set_title(rf"Baseline Tax Rates $\theta^{{(0)}}$, {int(row['year'])}")
    ax.set_ylabel("Dollars per gallon")
    ax.set_ylim(0, max(values) * 1.28)
    ax.grid(axis="y", alpha=0.22)
    for bar, value in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.015,
            f"${value:.3f}",
            ha="center",
            va="bottom",
            fontsize=9,
            fontweight="bold",
        )
    save(fig, "01_tax_rates_theta.png")


def plot_efficiency() -> None:
    eff = pd.read_csv(DATA_DIR / "efficiency_by_class.csv")
    eff["class"] = pd.Categorical(eff["class"], CLASS_ORDER, ordered=True)
    eff = eff.sort_values("class")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    colors = [CLASS_COLORS[c] for c in eff["class"]]

    bars = axes[0].bar(eff["class"], eff["mpg_or_mpge"], color=colors)
    axes[0].set_title("Fuel Efficiency by Class")
    axes[0].set_ylabel("MPG / MPGe")
    axes[0].tick_params(axis="x", rotation=25)
    axes[0].grid(axis="y", alpha=0.22)
    for bar, value in zip(bars, eff["mpg_or_mpge"]):
        axes[0].text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1,
            f"{value:.1f}",
            ha="center",
            fontsize=8,
            fontweight="bold",
        )

    bars = axes[1].bar(eff["class"], eff["gasoline_gallons_per_mile"], color=colors)
    axes[1].set_title(r"Gas-Tax Fuel Use $g_k(s)$")
    axes[1].set_ylabel("Gasoline gallons per mile")
    axes[1].tick_params(axis="x", rotation=25)
    axes[1].grid(axis="y", alpha=0.22)
    for bar, value in zip(bars, eff["gasoline_gallons_per_mile"]):
        axes[1].text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.001,
            f"{value:.4f}",
            ha="center",
            fontsize=8,
            fontweight="bold",
        )

    save(fig, "02_efficiency_gk.png")


def plot_fleet() -> None:
    fleet = pd.read_csv(DATA_DIR / "fleet_by_class.csv")
    year = fleet["year"].max()
    fleet = fleet[fleet["year"] == year].copy()
    fleet["class"] = pd.Categorical(fleet["class"], CLASS_ORDER, ordered=True)
    fleet = fleet.sort_values("class")
    colors = [CLASS_COLORS[c] for c in fleet["class"]]

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={"width_ratios": [1.2, 1]})
    bars = axes[0].bar(fleet["class"], fleet["vehicle_count"] / 1e6, color=colors)
    axes[0].set_title(rf"Number of Vehicles $N_k(s)$, {year}")
    axes[0].set_ylabel("Vehicles, millions")
    axes[0].tick_params(axis="x", rotation=25)
    axes[0].grid(axis="y", alpha=0.22)
    for bar, value in zip(bars, fleet["vehicle_count"] / 1e6):
        axes[0].text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.25,
            f"{value:.2f}M",
            ha="center",
            fontsize=8,
            fontweight="bold",
        )

    axes[1].pie(
        fleet["vehicle_share"],
        labels=fleet["class"],
        autopct="%1.1f%%",
        startangle=90,
        colors=colors,
        textprops={"fontsize": 8},
    )
    axes[1].set_title("Fleet Share by Class")
    save(fig, "03_vehicle_counts_Nk.png")


def plot_vmt() -> None:
    vmt = pd.read_csv(DATA_DIR / "vmt_by_class.csv")
    year = vmt["year"].max()
    vmt = vmt[vmt["year"] == year].copy()
    vmt["class"] = pd.Categorical(vmt["class"], CLASS_ORDER, ordered=True)
    vmt = vmt.sort_values("class")
    colors = [CLASS_COLORS[c] for c in vmt["class"]]

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={"width_ratios": [1.15, 1]})
    bars = axes[0].bar(vmt["class"], vmt["estimated_vmt"] / 1e9, color=colors)
    axes[0].set_title(rf"VMT per Class $V_k(s)$, {year}")
    axes[0].set_ylabel("Annual VMT, billions of miles")
    axes[0].tick_params(axis="x", rotation=25)
    axes[0].grid(axis="y", alpha=0.22)
    for bar, value in zip(bars, vmt["estimated_vmt"] / 1e9):
        axes[0].text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 4,
            f"{value:.1f}B",
            ha="center",
            fontsize=8,
            fontweight="bold",
        )

    axes[1].pie(
        vmt["estimated_vmt"],
        labels=vmt["class"],
        autopct="%1.1f%%",
        startangle=90,
        colors=colors,
        textprops={"fontsize": 8},
    )
    axes[1].set_title("VMT Share by Class")
    fig.text(
        0.02,
        0.02,
        "Current method: vehicle_share_fallback. Total VMT is controlled to FHWA statewide VMT.",
        fontsize=9,
        color="#4C566A",
    )
    save(fig, "04_vmt_by_class_Vk.png")


def plot_vmt_vs_fleet_share() -> None:
    fleet = pd.read_csv(DATA_DIR / "fleet_by_class.csv")
    vmt = pd.read_csv(DATA_DIR / "vmt_by_class.csv")
    year = vmt["year"].max()
    df = (
        fleet[fleet["year"] == year][["class", "vehicle_share"]]
        .merge(vmt[vmt["year"] == year][["class", "estimated_vmt", "total_vmt"]], on="class")
    )
    df["vmt_share"] = df["estimated_vmt"] / df["total_vmt"]
    df["class"] = pd.Categorical(df["class"], CLASS_ORDER, ordered=True)
    df = df.sort_values("class")

    x = range(len(df))
    width = 0.36
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    ax.bar([i - width / 2 for i in x], df["vehicle_share"] * 100, width, label="Vehicle share", color="#8D99AE")
    ax.bar([i + width / 2 for i in x], df["vmt_share"] * 100, width, label="VMT share", color="#2F6F9F")
    ax.set_xticks(list(x))
    ax.set_xticklabels(df["class"], rotation=25)
    ax.set_ylabel("Percent")
    ax.set_title("Why Current VMT Mirrors Fleet Share")
    ax.grid(axis="y", alpha=0.22)
    ax.legend(frameon=False)
    ax.text(
        0.02,
        0.93,
        "Because the current fallback assumes equal annual miles per vehicle,\nVMT share equals vehicle share.",
        transform=ax.transAxes,
        fontsize=9,
        bbox={"facecolor": "#EEF6FF", "edgecolor": "#B7C9DD", "pad": 6},
    )
    save(fig, "05_vmt_vs_vehicle_share.png")


def plot_vmt_sensitivity() -> None:
    sens = pd.read_csv(DATA_DIR / "revenue_sensitivity_by_vmt_assumption.csv")
    year = sens["year"].max()
    sens = sens[sens["year"] == year].copy()
    order = [
        "equal_miles_fallback",
        "ev_lower_mileage",
        "ev_higher_mileage",
        "diesel_high_mileage",
        "clean_vehicle_high_use",
    ]
    labels = {
        "equal_miles_fallback": "Fallback",
        "ev_lower_mileage": "EV lower",
        "ev_higher_mileage": "EV higher",
        "diesel_high_mileage": "Diesel high",
        "clean_vehicle_high_use": "Clean high",
    }
    sens["vmt_scenario"] = pd.Categorical(sens["vmt_scenario"], order, ordered=True)
    sens = sens.sort_values("vmt_scenario")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    xlabels = [labels[str(x)] for x in sens["vmt_scenario"]]
    bars = axes[0].bar(xlabels, sens["state_revenue_gap_due_to_electrification"] / 1e9, color="#2F6F9F")
    axes[0].set_title("Revenue Gap Under VMT Assumptions")
    axes[0].set_ylabel("State revenue gap, $B")
    axes[0].tick_params(axis="x", rotation=25)
    axes[0].grid(axis="y", alpha=0.22)
    for bar, value in zip(bars, sens["state_revenue_gap_due_to_electrification"]):
        axes[0].text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.03,
            money_billions(value),
            ha="center",
            fontsize=8,
            fontweight="bold",
        )

    axes[1].plot(
        xlabels,
        sens["uniform_ruc_rate_to_close_gap_per_mile"] * 100,
        marker="o",
        linewidth=2.4,
        label="Uniform RUC",
        color="#4F9D69",
    )
    axes[1].plot(
        xlabels,
        sens["ev_only_ruc_rate_to_close_gap_per_mile"] * 100,
        marker="o",
        linewidth=2.4,
        label="EV-only RUC",
        color="#D95F02",
    )
    axes[1].set_title("RUC Rate Sensitivity")
    axes[1].set_ylabel("Cents per mile")
    axes[1].tick_params(axis="x", rotation=25)
    axes[1].grid(axis="y", alpha=0.22)
    axes[1].legend(frameon=False)
    save(fig, "06_vmt_sensitivity.png")


def write_index() -> None:
    lines = [
        "# Measurement Visualizations",
        "",
        "Generated from `data/processed/` CSV outputs.",
        "",
        "| Measurement | Figure |",
        "|---|---|",
        "| Baseline gas tax rates `theta^(0)` | `01_tax_rates_theta.png` |",
        "| Fuel efficiency per class `g_k(s)` | `02_efficiency_gk.png` |",
        "| Number of vehicles per class `N_k(s)` | `03_vehicle_counts_Nk.png` |",
        "| VMT per class `V_k(s)` | `04_vmt_by_class_Vk.png` |",
        "| VMT fallback diagnostic | `05_vmt_vs_vehicle_share.png` |",
        "| VMT sensitivity / RUC impact | `06_vmt_sensitivity.png` |",
        "",
        "The VMT figures are the most important for the current research task.",
    ]
    (OUT_DIR / "README.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    setup()
    plot_tax_rates()
    plot_efficiency()
    plot_fleet()
    plot_vmt()
    plot_vmt_vs_fleet_share()
    plot_vmt_sensitivity()
    write_index()
    print(f"Wrote measurement visualizations to {OUT_DIR}")


if __name__ == "__main__":
    main()
