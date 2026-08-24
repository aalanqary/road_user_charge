from __future__ import annotations

from pathlib import Path

import pandas as pd

from .emfac import (
    apply_emfac_inventory_distribution,
    find_default_emfac_inventory_path,
    load_emfac_inventory_vmt,
)

DATA_DIR = Path("data/processed")


def load_model_inputs(
    data_dir: Path = DATA_DIR,
    emfac_vmt_csv: str | Path | None = None,
    prefer_emfac: bool = True,
    emfac_vmt_unit: str = "auto",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    missing = []
    for filename in ["vmt_by_class.csv", "fleet_by_class.csv", "tax_rates_by_year.csv"]:
        if not (data_dir / filename).exists():
            missing.append(str(data_dir / filename))
    if missing:
        raise FileNotFoundError(
            "Missing processed inputs. Run `python ruc_task_pipeline.py --end-year 2026` first. "
            + "Missing: "
            + ", ".join(missing)
        )

    vmt = pd.read_csv(data_dir / "vmt_by_class.csv")
    annual_vmt_archive = Path("reports/archive/ruc_summary/data/vmt_by_class.csv")
    if vmt["year"].nunique() <= 1 and annual_vmt_archive.exists():
        vmt = pd.read_csv(annual_vmt_archive)

    fleet = pd.read_csv(data_dir / "fleet_by_class.csv")
    if prefer_emfac:
        emfac_path = Path(emfac_vmt_csv) if emfac_vmt_csv else find_default_emfac_inventory_path()
        if emfac_path is not None:
            emfac = load_emfac_inventory_vmt(emfac_path, vmt_unit=emfac_vmt_unit)
            vmt = apply_emfac_inventory_distribution(vmt, fleet, emfac)

    tax = pd.read_csv(data_dir / "tax_rates_by_year.csv")
    efficiency_path = data_dir / "efficiency_by_class_weighted.csv"
    if not efficiency_path.exists():
        efficiency_path = data_dir / "efficiency_by_class.csv"
    efficiency = pd.read_csv(efficiency_path)
    return vmt, fleet, tax, efficiency
