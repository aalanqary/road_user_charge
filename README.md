# California Road User Charge Analysis

This repository contains a reproducible first-pass data pipeline for analyzing a California Road User Charge (RUC). The work estimates vehicle miles traveled (VMT) by vehicle/fuel class, converts gasoline-taxable miles into gallons and revenue, and compares Road User Charge scenarios in cents per mile.

The core modeling chain is:

```text
EMFAC inventory VMT by class -> fuel efficiency -> gasoline gallons -> gas-tax revenue -> RUC cents per mile
```

The reusable model is organized around four questions:

```text
1. VMT model: how many miles are driven by each vehicle class?
2. Baseline revenue model: what revenue target should be matched?
3. Current revenue model: how much gasoline-tax revenue does the current fleet produce?
4. RUC rate model: what cents-per-mile rate reaches the target?
```

## What This Models

- Baseline all-gasoline ICE revenue.
- Current modeled gasoline-tax revenue.
- Revenue gaps from electrification and higher fuel efficiency.
- RUC scenarios such as all-vehicle, BEV-only, BEV + hybrid, non-gasoline class, and full gas-tax replacement.
- VMT methods including the main CARB EMFAC statewide class VMT model, a vehicle-share fallback, county spatial VMT, grid spatial VMT, and mileage multiplier sensitivity.

## Public Repository Layout

| Path | Purpose | Publish status |
|---|---|---|
| `src/ruc_model/` | Reusable model modules for inputs, VMT, baseline revenue, current revenue, RUC rates, and reporting. | Public |
| `ruc_task_pipeline.py` | Main task-sheet data pipeline. | Public |
| `build_phase2_vmt_revenue_model.py` | Phase 2 VMT, gasoline revenue, and RUC scenario model. | Public |
| `build_ruc_policy_scenarios.py` | Policy scenario outputs by VMT method. | Public |
| `build_gasoline_gallons_bridge_forecast.py` | FY 2025-2026 CDTFA-anchored gasoline gallons forecast. | Public |
| `run_ruc_model.py` | Reusable front door for calendar-year, fiscal-year, and future-period RUC evaluations. | Public |
| `build_*`, `compare_*`, `evaluate_*`, `generate_*`, `visualize_*` | Supporting analysis/report scripts. | Public |
| `docs/` | Clean weekly summaries and documentation guide. | Public |
| `reports/` | Clean presentation brief and selected public figures. | Public |
| `data/assumptions/` | Small templates/assumption inputs used by the pipeline. | Public |
| `data/raw/` | Downloaded source datasets, PDFs, and raw exports. | Ignored |
| `data/processed/` | Generated CSV outputs. | Ignored |
| `outputs/` | Generated model runs from `run_ruc_model.py`. | Ignored |
| `figures/` | Local/generated legacy figures. | Ignored |
| `.venv/` | Local Python environment. | Ignored |

Raw and processed data are intentionally excluded from Git to avoid publishing bulky local artifacts. The report folder includes selected lightweight outputs that are useful for review.

## Main Written Outputs

- `docs/README.md` is the documentation guide.
- `docs/weekly/week_01_data_measurements.md` summarizes the first-pass data measurements and baseline model.
- `docs/weekly/week_02_vmt_methods.md` summarizes the VMT method work, including EMFAC, county, grid, and multiplier methods.
- `docs/weekly/week_03_revenue_ruc_scenarios.md` summarizes the revenue model, CDTFA calibration, and RUC scenarios.
- `reports/presentation_brief.md` contains presentation-ready notes and talking points.
- `reports/figures/` contains selected visual outputs for measurement and VMT method comparison.

## Setup

Create and activate a local virtual environment, then install requirements:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Rebuild Outputs

Run the main offline task pipeline:

```bash
.venv/bin/python ruc_task_pipeline.py --offline
```

To make CARB EMFAC the main VMT class distribution model, export annual inventory activity from the EMFAC emissions-inventory tool with `Calendar Year`, `Fuel` or class, and `Total VMT`/`VMT`, then save it as:

```text
data/raw/emfac_vmt_export.csv
```

The pipeline and reusable runner will auto-detect that file. You can also pass it explicitly:

```bash
.venv/bin/python ruc_task_pipeline.py --emfac-vmt-csv data/raw/emfac_vmt_export.csv
```

Generate the summary report:

```bash
.venv/bin/python generate_ruc_report.py
```

Generate the DOCX brief:

```bash
.venv/bin/python create_ruc_docx_brief.py
```

Generate measurement visualizations:

```bash
.venv/bin/python visualize_measurements.py
```

Run the Phase 2 VMT/revenue/RUC model:

```bash
.venv/bin/python build_phase2_vmt_revenue_model.py
```

## Run The Reusable Model

Use `run_ruc_model.py` when you want to evaluate a specific calendar year, fiscal year, or year range without manually running every analysis script.

First make sure the processed base inputs exist:

```bash
.venv/bin/python ruc_task_pipeline.py --end-year 2026
```

Then run one of these:

```bash
# One calendar year, using EMFAC class VMT distribution when available
.venv/bin/python run_ruc_model.py --period 2026 --period-type calendar --target all_ice

# Historical fiscal year
.venv/bin/python run_ruc_model.py --period 2024-2025 --period-type fiscal --target all_ice

# Future fiscal year projection
.venv/bin/python run_ruc_model.py --period 2029-2030 --period-type fiscal --target all_ice

# Multi-year calendar average
.venv/bin/python run_ruc_model.py --period 2020-2024 --period-type calendar --target all_ice
```

Each run writes:

```text
outputs/<period-type>_<period>/
  calendar_projection_inputs.csv
  vmt_by_class.csv
  baseline_revenue.csv
  current_revenue_by_class.csv
  ruc_rates.csv
  summary.csv
  summary.md
```

Historical processed values are used when available. Future years are projected with a simple linear trend for statewide VMT, fleet counts/shares, and tax rates. Fuel efficiency stays at the latest available class-level value unless you update the efficiency input.

By default, `run_ruc_model.py` uses the EMFAC inventory VMT class distribution when `data/raw/emfac_vmt_export.csv` or `data/raw/emfac_vmt_export_by_fuel.csv` exists. Future class distributions are projected from EMFAC class VMT shares and normalized back to the statewide VMT control. Use `--vmt-model vehicle-share` only when you intentionally want the older DMV vehicle-count share fallback.

## Test The Model

Run the unit tests:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The tests cover period parsing, projection behavior, all-ICE baseline revenue, current gasoline-tax revenue, RUC rate calculations, period collapsing, and historical tax-rate fallback behavior.

## Data And Privacy Notes

- No API keys, tokens, or credentials are required for the checked-in scripts.
- `.env`, credential files, private keys, local virtual environments, raw data, and generated processed data are ignored by `.gitignore`.
- Before publishing, run a secret scan and confirm `git status --ignored` still shows `data/raw/`, `data/processed/`, `.venv/`, and caches as ignored.
