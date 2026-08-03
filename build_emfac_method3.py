from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pandas as pd
import requests

from ruc_task_pipeline import DMV_DATASETS


RAW_DIR = Path("data/raw")
ATTEMPT_DIR = RAW_DIR / "emfac_attempts"
EMFAC_HANDLER_URL = "https://emfac.arb.ca.gov/handler/request_emfac.php"
EMFAC_YEAR = 2026

EMFAC202Y_VEHICLE_CATEGORIES = [
    "LDA",
    "LDT1",
    "LDT2",
    "MDV",
    "MCY",
    "MH",
    "LHD1 Public",
    "LHD1 Other",
    "LHD2 Public",
    "LHD2 Other",
    "T6 Public Class 4",
    "T6 Public Class 5",
    "T6 Public Class 6",
    "T6 Public Class 7",
    "T6 Utility Class 5",
    "T6 Utility Class 6",
    "T6 Utility Class 7",
    "T6 Instate Tractor Class 6",
    "T6 Instate Delivery Class 4",
    "T6 Instate Delivery Class 5",
    "T6 Instate Delivery Class 6",
    "T6 Instate Other Class 4",
    "T6 Instate Other Class 5",
    "T6 Instate Other Class 6",
    "T6 Instate Tractor Class 7",
    "T6 Instate Delivery Class 7",
    "T6 Instate Other Class 7",
    "T6 CAIRP Class 4",
    "T6 CAIRP Class 5",
    "T6 CAIRP Class 6",
    "T6 CAIRP Class 7",
    "T6 OOS Class 4",
    "T6 OOS Class 5",
    "T6 OOS Class 6",
    "T6 OOS Class 7",
    "T6TS",
    "T7 Public Class 8",
    "T7 CAIRP Class 8",
    "T7 Utility Class 8",
    "T7 NNOOS Class 8",
    "T7 NOOS Class 8",
    "T7 Other Port Class 8",
    "T7 POAK Class 8",
    "T7 POLA Class 8",
    "T7 Single Concrete/Transit Mix Class 8",
    "T7 Single Dump Class 8",
    "T7 Single Other Class 8",
    "T7 Tractor Class 8",
    "T7 SWCV Class 8",
    "T7IS",
    "PTO",
    "UBUS",
    "SBUS",
    "Motor Coach",
    "OBUS",
]

EMFAC_FUELS = [
    {"id": 1, "name": "Gasoline"},
    {"id": 2, "name": "Diesel"},
    {"id": 3, "name": "Electricity"},
    {"id": 4, "name": "Natural Gas"},
    {"id": 5, "name": "Plug-in Hybrid"},
    {"id": 6, "name": "Fuel Cell Electric Vehicle"},
]


def build_payload(year: int = EMFAC_YEAR) -> dict:
    form = {
        "output": "Emissions",
        "regionType": "Statewide",
        "modelVersion": "emfac2025",
        "modelVersionNumber": {"label": "v2.1.1", "value": "emfac2025_webdb_v2_1_1"},
        "region": [{"id": 1, "name": "Statewide"}],
        "calendarYears": [year],
        "season": "Annual",
        "vehicleCategoryMode": "emfac202y",
        "vehicleCategory": EMFAC202Y_VEHICLE_CATEGORIES,
        "modelYearMode": "Aggregate",
        "modelYears": [],
        "modelYearStart": max(year - 45, 1965),
        "modelYearEnd": min(year + 1, 2051),
        "modelYearStartSelected": max(year - 45, 1965),
        "modelYearEndSelected": min(year + 1, 2051),
        "speedMode": "Aggregate",
        "speed": list(range(5, 95, 5)),
        "fuel": EMFAC_FUELS,
        "unit": "year",
        "outputCols": {
            "activities": ["Population", "Total VMT", "CVMT", "EVMT"],
            "pollutants": [],
            "processes": [],
            "tableColumns": None,
        },
        "showMap": True,
        "version": "2026-04-14",
        "calendarYearMode": "Select",
        "calendarYearStartSelected": 2000,
        "calendarYearEndSelected": 2050,
        "modelVersionNumberLabel": "v2.1.1",
        "modelVersionNumberValue": "emfac2025_webdb_v2_1_1",
        "vehicleCategoryAll": True,
        "modelYearAll": True,
        "speedAll": True,
        "fuelAll": True,
        "output_format": "csv",
    }
    request_hash = hashlib.sha1(json.dumps(form, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"form": form, "hash": request_hash}


def fetch_emfac_csv(payload: dict) -> bytes:
    response = requests.post(
        EMFAC_HANDLER_URL,
        json=payload,
        headers={
            "Origin": "https://emfac.arb.ca.gov",
            "Referer": "https://emfac.arb.ca.gov/emissions-inventory/",
            "User-Agent": "Mozilla/5.0",
        },
        timeout=180,
    )
    response.raise_for_status()
    if "csv" not in response.headers.get("content-type", "").lower():
        raise RuntimeError(f"Expected CSV response from EMFAC, got {response.headers.get('content-type')}")
    return response.content


def read_emfac_csv(content: bytes) -> pd.DataFrame:
    text = content.decode("utf-8", errors="replace")
    lines = text.splitlines()
    header_idx = next(i for i, line in enumerate(lines) if line.startswith("Region,"))
    return pd.read_csv(io.StringIO(text), skiprows=header_idx)


def fetch_dmv_fuel_counts(year: int = EMFAC_YEAR) -> pd.Series:
    response = requests.get(DMV_DATASETS[year], allow_redirects=True, timeout=120)
    response.raise_for_status()
    df = pd.read_csv(io.BytesIO(response.content), low_memory=False)
    df.columns = df.columns.str.strip()
    fuel_col = next(c for c in df.columns if "fuel" in c.lower())
    count_col = next(
        (c for c in df.columns if "vehicle" in c.lower() and "count" in c.lower()),
        df.select_dtypes("number").columns[-1],
    )
    df[count_col] = pd.to_numeric(df[count_col], errors="coerce").fillna(0)
    return df.groupby(fuel_col)[count_col].sum()


def harmonize_emfac_to_model_classes(emfac_by_fuel: pd.DataFrame, dmv_counts: pd.Series) -> pd.DataFrame:
    fuel_vmt = emfac_by_fuel.set_index("Fuel")["Total VMT"]
    gasoline_count = float(dmv_counts.get("Gasoline", 0))
    hybrid_gasoline_count = float(dmv_counts.get("Hybrid Gasoline", 0))
    gas_pool_count = gasoline_count + hybrid_gasoline_count
    if gas_pool_count <= 0:
        raise ValueError("Cannot split EMFAC gasoline VMT without gasoline and hybrid gasoline DMV counts.")

    gasoline_vmt = float(fuel_vmt.get("Gasoline", 0))
    gas_ice_share = gasoline_count / gas_pool_count
    hybrid_gasoline_share = hybrid_gasoline_count / gas_pool_count
    phev_vmt = float(fuel_vmt.get("Plug-in Hybrid", 0))

    rows = [
        {
            "Calendar Year": EMFAC_YEAR,
            "Fuel": "Gasoline",
            "Total VMT": gasoline_vmt * gas_ice_share,
            "notes": "EMFAC gasoline VMT split between gasoline ICE and hybrid gasoline using DMV counts.",
        },
        {
            "Calendar Year": EMFAC_YEAR,
            "Fuel": "Diesel",
            "Total VMT": float(fuel_vmt.get("Diesel", 0)),
            "notes": "Direct EMFAC diesel VMT.",
        },
        {
            "Calendar Year": EMFAC_YEAR,
            "Fuel": "Hybrid",
            "Total VMT": gasoline_vmt * hybrid_gasoline_share + phev_vmt,
            "notes": "Hybrid gasoline share of EMFAC gasoline VMT plus EMFAC plug-in hybrid VMT.",
        },
        {
            "Calendar Year": EMFAC_YEAR,
            "Fuel": "Electricity",
            "Total VMT": float(fuel_vmt.get("Electricity", 0)),
            "notes": "Direct EMFAC electricity VMT.",
        },
        {
            "Calendar Year": EMFAC_YEAR,
            "Fuel": "Other",
            "Total VMT": float(fuel_vmt.get("Natural Gas", 0)) + float(fuel_vmt.get("Fuel Cell Electric Vehicle", 0)),
            "notes": "Natural gas plus fuel-cell electric VMT grouped into Other.",
        },
    ]
    return pd.DataFrame(rows)


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ATTEMPT_DIR.mkdir(parents=True, exist_ok=True)

    payload = build_payload()
    (ATTEMPT_DIR / "request_payload.json").write_text(json.dumps(payload, indent=2))

    content = fetch_emfac_csv(payload)
    (ATTEMPT_DIR / "response.bin").write_bytes(content)
    (RAW_DIR / "emfac_2026_statewide_full.csv").write_bytes(content)

    full = read_emfac_csv(content)
    by_fuel = (
        full.groupby(["Calendar Year", "Fuel"], as_index=False)["Total VMT"]
        .sum()
        .sort_values(["Calendar Year", "Fuel"])
    )
    by_fuel["source"] = (
        "CARB EMFAC2025 v2.1.1 Emissions Inventory; statewide; annual; "
        "all EMFAC202Y vehicle categories; aggregate model year and speed"
    )
    by_fuel.to_csv(RAW_DIR / "emfac_vmt_export_by_fuel.csv", index=False)

    dmv_counts = fetch_dmv_fuel_counts()
    harmonized = harmonize_emfac_to_model_classes(by_fuel, dmv_counts)
    harmonized.to_csv(RAW_DIR / "emfac_vmt_export.csv", index=False)

    print("Wrote EMFAC raw and harmonized VMT files.")
    print("\nRaw EMFAC by fuel:")
    print(by_fuel[["Fuel", "Total VMT"]].to_string(index=False))
    print("\nHarmonized to model classes:")
    print(harmonized.to_string(index=False))


if __name__ == "__main__":
    main()
