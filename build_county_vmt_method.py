from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
from pypdf import PdfReader

from ruc_task_pipeline import CLASS_ORDER


DATA_DIR = Path("data/processed")
RAW_DIR = Path("data/raw")
PRD_PDF = RAW_DIR / "prd2023.pdf"
ZCTA_COUNTY = RAW_DIR / "tab20_zcta520_county20_natl.txt"

CA_COUNTIES = [
    "ALAMEDA", "ALPINE", "AMADOR", "BUTTE", "CALAVERAS", "COLUSA", "CONTRA COSTA", "DEL NORTE",
    "EL DORADO", "FRESNO", "GLENN", "HUMBOLDT", "IMPERIAL", "INYO", "KERN", "KINGS", "LAKE",
    "LASSEN", "LOS ANGELES", "MADERA", "MARIN", "MARIPOSA", "MENDOCINO", "MERCED", "MODOC",
    "MONO", "MONTEREY", "NAPA", "NEVADA", "ORANGE", "PLACER", "PLUMAS", "RIVERSIDE",
    "SACRAMENTO", "SAN BENITO", "SAN BERNARDINO", "SAN DIEGO", "SAN FRANCISCO", "SAN JOAQUIN",
    "SAN LUIS OBISPO", "SAN MATEO", "SANTA BARBARA", "SANTA CLARA", "SANTA CRUZ", "SHASTA",
    "SIERRA", "SISKIYOU", "SOLANO", "SONOMA", "STANISLAUS", "SUTTER", "TEHAMA", "TRINITY",
    "TULARE", "TUOLUMNE", "VENTURA", "YOLO", "YUBA",
]


def parse_prd_county_vmt() -> pd.DataFrame:
    reader = PdfReader(str(PRD_PDF))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    rows = []
    for county in CA_COUNTIES:
        match = re.search(rf"^{re.escape(county)}\s+TOTAL\s+(.+)$", text, re.M)
        if not match:
            raise ValueError(f"Missing county total in PRD PDF: {county}")
        nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.\d+", match.group(1))]
        if len(nums) >= 6:
            maintained_miles = nums[2]
            dvmt_thousand = nums[5]
        elif len(nums) == 2:
            maintained_miles = nums[0]
            dvmt_thousand = nums[1]
        elif len(nums) == 3:
            maintained_miles = nums[0]
            dvmt_thousand = nums[-1]
        elif len(nums) == 4:
            maintained_miles = nums[1]
            dvmt_thousand = nums[-1]
        else:
            raise ValueError(f"Unexpected PRD total format for {county}: {match.group(0)}")
        rows.append(
            {
                "county": county.title(),
                "prd_maintained_miles": maintained_miles,
                "prd_dvmt_thousand": dvmt_thousand,
                "prd_annual_vmt": dvmt_thousand * 1000.0 * 365.0,
            }
        )
    return pd.DataFrame(rows)


def load_zcta_county_crosswalk() -> pd.DataFrame:
    rel = pd.read_csv(
        ZCTA_COUNTY,
        sep="|",
        dtype={"GEOID_ZCTA5_20": str, "GEOID_COUNTY_20": str},
        encoding="utf-8-sig",
        low_memory=False,
    )
    rel = rel[rel["GEOID_COUNTY_20"].astype(str).str.startswith("06")].copy()
    rel["area_part"] = pd.to_numeric(rel["AREALAND_PART"], errors="coerce").fillna(0)
    rel = rel.sort_values(["GEOID_ZCTA5_20", "area_part"], ascending=[True, False])
    primary = rel.drop_duplicates("GEOID_ZCTA5_20")
    primary["zip_code"] = primary["GEOID_ZCTA5_20"].astype(str).str.zfill(5)
    primary["county"] = primary["NAMELSAD_COUNTY_20"].str.replace(" County", "", regex=False).str.title()
    return primary[["zip_code", "county", "GEOID_COUNTY_20", "area_part"]]


def latest_statewide_vmt_total() -> float:
    vmt = pd.read_csv(DATA_DIR / "vmt_by_class.csv")
    latest_year = int(vmt["year"].max())
    latest = vmt[vmt["year"].eq(latest_year)]
    return float(latest["total_vmt"].iloc[0])


def build_county_vmt() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    county_controls = parse_prd_county_vmt()
    total_control = latest_statewide_vmt_total()
    county_controls["county_vmt_control"] = (
        county_controls["prd_annual_vmt"] / county_controls["prd_annual_vmt"].sum() * total_control
    )

    dmv = pd.read_csv(DATA_DIR / "dmv_zip_fleet_by_class.csv", dtype={"zip_code": str})
    crosswalk = load_zcta_county_crosswalk()
    dmv = dmv.merge(crosswalk[["zip_code", "county"]], on="zip_code", how="inner")
    county_fleet = (
        dmv.groupby(["county", "class"], as_index=False)
        .agg(vehicle_count=("vehicle_count", "sum"))
    )
    totals = county_fleet.groupby("county", as_index=False)["vehicle_count"].sum().rename(
        columns={"vehicle_count": "county_vehicle_count"}
    )
    county_fleet = county_fleet.merge(totals, on="county", how="left")
    county_fleet["county_fleet_share"] = np.where(
        county_fleet["county_vehicle_count"] > 0,
        county_fleet["vehicle_count"] / county_fleet["county_vehicle_count"],
        0,
    )

    grid = pd.MultiIndex.from_product(
        [county_controls["county"].sort_values(), CLASS_ORDER],
        names=["county", "class"],
    ).to_frame(index=False)
    county_class = grid.merge(county_fleet, on=["county", "class"], how="left")
    county_class = county_class.merge(county_controls, on="county", how="left")
    for col in ["vehicle_count", "county_vehicle_count", "county_fleet_share"]:
        county_class[col] = county_class[col].fillna(0)
    county_class["estimated_vmt"] = county_class["county_vmt_control"] * county_class["county_fleet_share"]
    county_class["method"] = "prd_county_vmt_x_dmv_zcta_county_fleet_share"

    validation = pd.DataFrame(
        [
            {
                "check": "all_58_counties_parsed_from_prd",
                "value": len(county_controls),
                "passes": len(county_controls) == 58,
            },
            {
                "check": "county_class_vmt_sums_to_statewide_control",
                "value": float(county_class["estimated_vmt"].sum() - total_control),
                "passes": abs(float(county_class["estimated_vmt"].sum() - total_control)) < 1e-2,
            },
            {
                "check": "dmv_zip_rows_matched_to_county",
                "value": float(len(dmv)),
                "passes": len(dmv) > 0,
            },
            {
                "check": "prd_annual_vmt_before_2026_scaling",
                "value": float(county_controls["prd_annual_vmt"].sum()),
                "passes": True,
            },
        ]
    )
    return county_controls, county_class, validation


def write_doc(county_controls: pd.DataFrame, county_class: pd.DataFrame, validation: pd.DataFrame) -> None:
    totals = county_class.groupby("class", as_index=False)["estimated_vmt"].sum()
    top = county_class.groupby("county", as_index=False)["estimated_vmt"].sum().sort_values("estimated_vmt", ascending=False).head(10)
    lines = [
        "# County VMT Method",
        "",
        "This method estimates VMT by county and vehicle class.",
        "",
        "## Method",
        "",
        "- Caltrans Public Road Data / HPMS gives 2023 county DVMT totals.",
        "- County VMT shares are scaled to the project's latest statewide VMT total.",
        "- Census ZCTA-to-county relationship file maps DMV ZIP fleet counts to counties.",
        "- DMV county fleet shares split each county's VMT into vehicle classes.",
        "",
        "No EMFAC is used in this county spatial method.",
        "",
        "## Class Totals",
        "",
        "| Class | VMT | Share |",
        "|---|---:|---:|",
    ]
    total = totals["estimated_vmt"].sum()
    for _, row in totals.sort_values("class").iterrows():
        lines.append(f"| {row['class']} | {row['estimated_vmt'] / 1e9:.2f}B | {row['estimated_vmt'] / total * 100:.2f}% |")
    lines.extend(["", "## Highest-VMT Counties", "", "| County | VMT |", "|---|---:|"])
    for _, row in top.iterrows():
        lines.append(f"| {row['county']} | {row['estimated_vmt'] / 1e9:.2f}B |")
    lines.extend(["", "## Validation", "", "| Check | Value | Passes |", "|---|---:|---:|"])
    for _, row in validation.iterrows():
        lines.append(f"| {row['check']} | {row['value']:.6g} | {row['passes']} |")
    lines.extend(
        [
            "",
            "## Files",
            "",
            "- `data/processed/prd_county_vmt_controls.csv`",
            "- `data/processed/county_vmt_by_class.csv`",
            "- `data/processed/county_vmt_validation.csv`",
        ]
    )
    Path("docs/COUNTY_VMT_METHOD.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    county_controls, county_class, validation = build_county_vmt()
    county_controls.to_csv(DATA_DIR / "prd_county_vmt_controls.csv", index=False)
    county_class.to_csv(DATA_DIR / "county_vmt_by_class.csv", index=False)
    validation.to_csv(DATA_DIR / "county_vmt_validation.csv", index=False)
    write_doc(county_controls, county_class, validation)
    print("Wrote county VMT method.")
    print((county_class.groupby("class")["estimated_vmt"].sum() / 1e9).to_string())


if __name__ == "__main__":
    main()
