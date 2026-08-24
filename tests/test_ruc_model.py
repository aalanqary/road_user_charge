from __future__ import annotations

import math
import unittest

import pandas as pd

from src.ruc_model.baseline_revenue import compute_all_ice_baseline
from src.ruc_model.current_revenue import compute_current_revenue
from src.ruc_model.emfac import apply_emfac_inventory_distribution, load_emfac_inventory_vmt
from src.ruc_model.periods import parse_period, period_years
from src.ruc_model.projections import linear_forecast
from src.ruc_model.ruc_rates import compute_ruc_rates
from src.ruc_model.vmt import collapse_to_period, projected_calendar_inputs


class RucModelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.efficiency = pd.DataFrame(
            [
                {"class": "Gasoline", "mpg_or_mpge": 20.0, "gasoline_gallons_per_mile": 0.05},
                {"class": "Diesel", "mpg_or_mpge": 25.0, "gasoline_gallons_per_mile": 0.04},
                {"class": "Hybrid", "mpg_or_mpge": 40.0, "gasoline_gallons_per_mile": 0.025},
                {"class": "Battery Electric", "mpg_or_mpge": 100.0, "gasoline_gallons_per_mile": 0.0},
                {"class": "Other", "mpg_or_mpge": 25.0, "gasoline_gallons_per_mile": 0.04},
            ]
        )
        self.period_tax = pd.Series({"state_gas_tax_per_gal": 0.60})
        self.period_vmt = pd.DataFrame(
            [
                {"class": "Gasoline", "estimated_vmt": 1000.0, "vehicle_count": 100, "vehicle_share": 0.50, "annual_miles_per_vehicle": 10.0, "total_vmt": 2000.0, "period": "test", "period_type": "calendar"},
                {"class": "Diesel", "estimated_vmt": 200.0, "vehicle_count": 20, "vehicle_share": 0.10, "annual_miles_per_vehicle": 10.0, "total_vmt": 2000.0, "period": "test", "period_type": "calendar"},
                {"class": "Hybrid", "estimated_vmt": 400.0, "vehicle_count": 40, "vehicle_share": 0.20, "annual_miles_per_vehicle": 10.0, "total_vmt": 2000.0, "period": "test", "period_type": "calendar"},
                {"class": "Battery Electric", "estimated_vmt": 300.0, "vehicle_count": 30, "vehicle_share": 0.15, "annual_miles_per_vehicle": 10.0, "total_vmt": 2000.0, "period": "test", "period_type": "calendar"},
                {"class": "Other", "estimated_vmt": 100.0, "vehicle_count": 10, "vehicle_share": 0.05, "annual_miles_per_vehicle": 10.0, "total_vmt": 2000.0, "period": "test", "period_type": "calendar"},
            ]
        )

    def test_period_parsing(self) -> None:
        self.assertEqual(parse_period("2026"), (2026, 2026))
        self.assertEqual(parse_period("2024-2025"), (2024, 2025))
        self.assertEqual(period_years("2020-2022"), [2020, 2021, 2022])

    def test_linear_forecast_uses_known_or_projects(self) -> None:
        series = pd.Series([10.0, 20.0, 30.0], index=[2020, 2021, 2022])
        self.assertEqual(linear_forecast(series, 2021), 20.0)
        self.assertAlmostEqual(linear_forecast(series, 2023), 40.0)

    def test_baseline_revenue_all_ice(self) -> None:
        baseline = compute_all_ice_baseline(self.period_vmt, self.period_tax, self.efficiency)
        self.assertAlmostEqual(baseline["total_vmt"], 2000.0)
        self.assertAlmostEqual(baseline["all_ice_gallons"], 100.0)
        self.assertAlmostEqual(baseline["target_revenue"], 60.0)

    def test_current_revenue_excludes_diesel_and_bev(self) -> None:
        class_results, current = compute_current_revenue(self.period_vmt, self.period_tax, self.efficiency)
        diesel = class_results[class_results["class"].eq("Diesel")].iloc[0]
        bev = class_results[class_results["class"].eq("Battery Electric")].iloc[0]
        self.assertEqual(diesel["modeled_gasoline_gallons"], 0.0)
        self.assertEqual(bev["modeled_gasoline_gallons"], 0.0)
        self.assertAlmostEqual(current["modeled_gasoline_gallons"], 64.0)
        self.assertAlmostEqual(current["current_revenue"], 38.4)

    def test_ruc_rates_use_revenue_gap_and_charge_bases(self) -> None:
        class_results, current = compute_current_revenue(self.period_vmt, self.period_tax, self.efficiency)
        baseline = compute_all_ice_baseline(self.period_vmt, self.period_tax, self.efficiency)
        rates = compute_ruc_rates(class_results, baseline["target_revenue"], current["current_revenue"])
        lookup = rates.set_index("scenario_id")
        gap = 21.6
        self.assertAlmostEqual(lookup.loc["all_vehicles_gap", "ruc_cents_per_mile"], gap / 2000.0 * 100)
        self.assertAlmostEqual(lookup.loc["bev_only_gap", "ruc_cents_per_mile"], gap / 300.0 * 100)
        self.assertAlmostEqual(lookup.loc["full_replacement_all_vmt", "ruc_cents_per_mile"], 60.0 / 2000.0 * 100)

    def test_vmt_projection_and_period_collapse(self) -> None:
        vmt = pd.DataFrame(
            [
                {"year": 2020, "class": vehicle_class, "vehicle_count": count, "total_vmt": 1000.0}
                for vehicle_class, count in [
                    ("Gasoline", 80),
                    ("Diesel", 5),
                    ("Hybrid", 8),
                    ("Battery Electric", 4),
                    ("Other", 3),
                ]
            ]
            + [
                {"year": 2021, "class": vehicle_class, "vehicle_count": count, "total_vmt": 1100.0}
                for vehicle_class, count in [
                    ("Gasoline", 78),
                    ("Diesel", 5),
                    ("Hybrid", 9),
                    ("Battery Electric", 5),
                    ("Other", 3),
                ]
            ]
        )
        tax = pd.DataFrame(
            [
                {"year": 2020, "state_gas_tax_per_gal": 0.50, "federal_gas_tax_per_gal": 0.18, "combined_gas_tax_per_gal": 0.68, "state_diesel_tax_per_gal": 0.40, "federal_diesel_tax_per_gal": 0.24, "combined_diesel_tax_per_gal": 0.64},
                {"year": 2021, "state_gas_tax_per_gal": 0.52, "federal_gas_tax_per_gal": 0.18, "combined_gas_tax_per_gal": 0.70, "state_diesel_tax_per_gal": 0.41, "federal_diesel_tax_per_gal": 0.24, "combined_diesel_tax_per_gal": 0.65},
            ]
        )
        calendar_vmt, calendar_tax = projected_calendar_inputs([2020, 2021], vmt, pd.DataFrame(), tax)
        self.assertEqual(len(calendar_vmt), 10)
        self.assertTrue(math.isclose(calendar_vmt.groupby("year")["estimated_vmt"].sum().loc[2020], 1000.0))
        period_vmt, period_tax = collapse_to_period(calendar_vmt, calendar_tax, "2020-2021", "fiscal")
        self.assertEqual(len(period_vmt), 5)
        self.assertAlmostEqual(period_tax["state_gas_tax_per_gal"], 0.51)

    def test_single_row_tax_input_uses_default_historical_schedule(self) -> None:
        vmt = pd.DataFrame(
            [
                {"year": 2020, "class": vehicle_class, "vehicle_count": count, "total_vmt": 1000.0}
                for vehicle_class, count in [
                    ("Gasoline", 80),
                    ("Diesel", 5),
                    ("Hybrid", 8),
                    ("Battery Electric", 4),
                    ("Other", 3),
                ]
            ]
            + [
                {"year": 2021, "class": vehicle_class, "vehicle_count": count, "total_vmt": 1100.0}
                for vehicle_class, count in [
                    ("Gasoline", 78),
                    ("Diesel", 5),
                    ("Hybrid", 9),
                    ("Battery Electric", 5),
                    ("Other", 3),
                ]
            ]
        )
        single_row_latest_tax = pd.DataFrame(
            [
                {
                    "year": 2026,
                    "state_gas_tax_per_gal": 0.62,
                    "federal_gas_tax_per_gal": 0.184,
                    "combined_gas_tax_per_gal": 0.804,
                    "state_diesel_tax_per_gal": 0.472,
                    "federal_diesel_tax_per_gal": 0.244,
                    "combined_diesel_tax_per_gal": 0.716,
                }
            ]
        )
        _, calendar_tax = projected_calendar_inputs([2020, 2021], vmt, pd.DataFrame(), single_row_latest_tax)
        _, period_tax = collapse_to_period(pd.DataFrame(
            [
                {"year": 2020, "class": "Gasoline", "vehicle_count": 1, "vehicle_share": 1, "estimated_vmt": 1000, "annual_miles_per_vehicle": 1000, "total_vmt": 1000},
                {"year": 2021, "class": "Gasoline", "vehicle_count": 1, "vehicle_share": 1, "estimated_vmt": 1100, "annual_miles_per_vehicle": 1100, "total_vmt": 1100},
            ]
        ), calendar_tax, "2020-2021", "fiscal")
        self.assertAlmostEqual(period_tax["state_gas_tax_per_gal"], 0.4985)

    def test_emfac_inventory_distribution_becomes_main_vmt_model(self) -> None:
        vmt = pd.DataFrame(
            [
                {"year": 2026, "class": vehicle_class, "vehicle_count": count, "total_vmt": 1000.0}
                for vehicle_class, count in [
                    ("Gasoline", 80),
                    ("Diesel", 5),
                    ("Hybrid", 8),
                    ("Battery Electric", 4),
                    ("Other", 3),
                ]
            ]
        )
        fleet = vmt.assign(vehicle_share=lambda df: df["vehicle_count"] / df["vehicle_count"].sum())
        emfac = pd.DataFrame(
            [
                {"year": 2026, "class": "Gasoline", "emfac_vmt_raw": 400.0, "emfac_vmt_total": 1000.0, "emfac_vmt_share": 0.40, "method": "emfac_inventory_year", "emfac_source": "test"},
                {"year": 2026, "class": "Diesel", "emfac_vmt_raw": 300.0, "emfac_vmt_total": 1000.0, "emfac_vmt_share": 0.30, "method": "emfac_inventory_year", "emfac_source": "test"},
                {"year": 2026, "class": "Hybrid", "emfac_vmt_raw": 100.0, "emfac_vmt_total": 1000.0, "emfac_vmt_share": 0.10, "method": "emfac_inventory_year", "emfac_source": "test"},
                {"year": 2026, "class": "Battery Electric", "emfac_vmt_raw": 150.0, "emfac_vmt_total": 1000.0, "emfac_vmt_share": 0.15, "method": "emfac_inventory_year", "emfac_source": "test"},
                {"year": 2026, "class": "Other", "emfac_vmt_raw": 50.0, "emfac_vmt_total": 1000.0, "emfac_vmt_share": 0.05, "method": "emfac_inventory_year", "emfac_source": "test"},
            ]
        )
        emfac_vmt = apply_emfac_inventory_distribution(vmt, fleet, emfac)
        tax = pd.DataFrame(
            [
                {"year": 2026, "state_gas_tax_per_gal": 0.60, "federal_gas_tax_per_gal": 0.18, "combined_gas_tax_per_gal": 0.78, "state_diesel_tax_per_gal": 0.45, "federal_diesel_tax_per_gal": 0.24, "combined_diesel_tax_per_gal": 0.69},
            ]
        )
        calendar_vmt, _ = projected_calendar_inputs([2026], emfac_vmt, fleet, tax)
        lookup = calendar_vmt.set_index("class")
        self.assertEqual(set(calendar_vmt["method"]), {"emfac_inventory_class_vmt"})
        self.assertAlmostEqual(lookup.loc["Diesel", "estimated_vmt"], 300.0)
        self.assertAlmostEqual(lookup.loc["Battery Electric", "estimated_vmt"], 150.0)
        self.assertTrue(math.isclose(calendar_vmt["estimated_vmt"].sum(), 1000.0))

    def test_load_emfac_inventory_vmt_normalizes_carb_fuel_export(self) -> None:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            path = f"{tmp}/emfac.csv"
            pd.DataFrame(
                [
                    {"Calendar Year": 2026, "Fuel": "Gasoline", "Total VMT": 600.0},
                    {"Calendar Year": 2026, "Fuel": "Plug-in Hybrid", "Total VMT": 50.0},
                    {"Calendar Year": 2026, "Fuel": "Electricity", "Total VMT": 75.0},
                    {"Calendar Year": 2026, "Fuel": "Natural Gas", "Total VMT": 25.0},
                ]
            ).to_csv(path, index=False)
            emfac = load_emfac_inventory_vmt(path)

        lookup = emfac.set_index("class")
        self.assertAlmostEqual(lookup.loc["Gasoline", "emfac_vmt_raw"], 600.0)
        self.assertAlmostEqual(lookup.loc["Hybrid", "emfac_vmt_raw"], 50.0)
        self.assertAlmostEqual(lookup.loc["Battery Electric", "emfac_vmt_raw"], 75.0)
        self.assertAlmostEqual(lookup.loc["Other", "emfac_vmt_raw"], 25.0)
        self.assertAlmostEqual(emfac["emfac_vmt_share"].sum(), 1.0)


if __name__ == "__main__":
    unittest.main()
