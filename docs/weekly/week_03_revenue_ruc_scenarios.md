# Week 3: Revenue, Calibration, And RUC Scenarios

## Purpose

This week connected the optimized VMT methods to gasoline-tax revenue and Road User Charge scenarios.

The main chain was:

```text
VMT by class -> fuel efficiency -> gasoline gallons -> gas-tax revenue -> revenue gap -> RUC rate
```

The key idea is:

**Vehicles are not miles. Miles are not gallons. Gallons are what produce gasoline-tax revenue.**

## What I Built

| Work completed | Why it mattered |
|---|---|
| Converted class VMT into gasoline gallons | Connected travel activity to taxable fuel |
| Excluded diesel from gasoline-tax validation | CDTFA gasoline data is gasoline-only |
| Compared 2026 revenue across VMT methods | Showed how VMT assumptions affect revenue |
| Validated FY 2024-2025 against CDTFA actuals | Checked model realism |
| Calibrated FY 2025-2026 gasoline gallons | Reduced overestimation |
| Built RUC cents-per-mile scenarios | Translated revenue gaps into policy options |

## Gasoline-Revenue Method

Gasoline revenue only includes gasoline-taxable fuel use:

```text
gasoline gallons =
  gasoline VMT / gasoline MPG
  + hybrid VMT / hybrid MPG
  + other VMT / other MPG
```

```text
gasoline-tax revenue = gasoline gallons * gasoline tax rate
```

Diesel was excluded because CDTFA FuelGasJetStats is gasoline-only. Battery electric vehicles were set to zero gasoline gallons.

## 2026 Revenue By VMT Method

| VMT method | Gasoline gallons | Gasoline revenue | Interpretation |
|---|---:|---:|---|
| Baseline | 13.97B | $8.66B | Simple comparison case |
| EMFAC | 13.10B | $8.12B | Preferred statewide estimate |
| County spatial | 14.00B | $8.68B | Best spatial/report method |
| Grid spatial | 13.86B | $8.59B | Best map/grid method |
| Multiplier | 13.97B | $8.66B | Sensitivity result |

EMFAC produces lower gasoline revenue because it assigns more miles to diesel and BEV classes. Diesel is not counted in gasoline-tax revenue, and BEVs use no gasoline.

## CDTFA Validation

The model was checked against actual FY 2024-2025 CDTFA gasoline data.

| Item | Actual CDTFA |
|---|---:|
| Taxable gasoline gallons | 13.336B |
| Gas tax rate | $0.596/gallon |
| Gasoline revenue | $7.944B |

The uncalibrated model estimated:

| Item | Modeled value |
|---|---:|
| Gasoline gallons | 13.911B |
| Gasoline revenue | $8.291B |
| Difference vs CDTFA | +$0.347B / +4.4% |

This was close enough to be useful, but it was high. That is why calibration was needed before forecasting.

## FY 2025-2026 Calibration

The calibrated forecast used actual FY 2024-2025 CDTFA gasoline gallons as the anchor, then applied the model's estimated year-to-year change.

```text
FY 2025-2026 gallons =
FY 2024-2025 actual CDTFA gallons
* VMT change
* fuel-intensity change
```

| Fiscal year | Gasoline-taxable VMT | Weighted MPG | Gasoline gallons | Tax rate | Revenue |
|---|---:|---:|---:|---:|---:|
| FY 2024-2025 actual base | 301.22B | 21.65 | 13.336B | $0.596 | $7.944B |
| FY 2025-2026 forecast | 302.97B | 21.71 | 13.379B | $0.612 | $8.188B |

Best current forecast: **FY 2025-2026 gasoline-tax revenue = $8.188B**.

## RUC Scenario Setup

The RUC scenarios compare current gasoline-tax revenue against an all-gasoline ICE counterfactual.

Using the preferred EMFAC method:

| Item | Value |
|---|---:|
| Current modeled gasoline-tax revenue | $8.12B |
| All-ICE revenue target | $10.03B |
| Revenue gap | $1.91B |

The cents-per-mile rate depends on who is asked to pay the gap.

## RUC Scenario Results

| Scenario | Who pays? | Rate |
|---|---|---:|
| Gas tax stays; all vehicles fill gap | All vehicle miles | 0.568 c/mi |
| Gas tax stays; BEVs only fill gap | Battery electric miles only | 7.964 c/mi |
| Gas tax stays; BEV + hybrid fill gap | BEV and hybrid miles | 3.570 c/mi |
| Gas tax stays; non-gasoline classes fill gap | Diesel, hybrid, BEV, and Other miles | 2.315 c/mi |
| Gas tax removed; full RUC replacement | All vehicle miles | 2.978 c/mi |

The smaller the group paying the RUC, the higher the cents-per-mile rate must be.

## Fairness / Equalization Scenario

This scenario asks what each class would need to pay so every class contributes the same amount per mile as a gasoline ICE vehicle.

Gasoline ICE benchmark: **2.978 c/mi**.

| Class | Current fuel tax per mile | Extra RUC needed |
|---|---:|---:|
| Gasoline | 2.978 c/mi | 0.000 c/mi |
| Diesel | 1.950 c/mi | 1.029 c/mi |
| Hybrid | 1.788 c/mi | 1.190 c/mi |
| Battery Electric | 0.000 c/mi | 2.978 c/mi |
| Other | 2.454 c/mi | 0.524 c/mi |

This is a cleaner fairness framing than simply filling a budget gap because it asks every class to reach the same per-mile contribution.

## Main Takeaways

1. EMFAC is the strongest statewide VMT method because it estimates activity, not just registrations.
2. Diesel must be excluded from gasoline-tax validation because CDTFA gasoline data is gasoline-only.
3. DMV-weighted fuel efficiency made the gasoline-gallons estimate more realistic.
4. The raw FY 2024-2025 model was high by 4.4%, so calibration was necessary.
5. The best FY 2025-2026 gasoline-tax forecast is $8.188B.
6. Under EMFAC, the 2026 revenue gap is $1.91B.
7. RUC rates depend heavily on who pays: all-vehicle gap filling is 0.568 c/mi, while BEV-only gap filling is 7.964 c/mi.

## Final Presentation Line

The RUC result is not one fixed number. The rate depends on the policy design: who pays, whether the gas tax stays, and whether the goal is gap filling, full replacement, or equal treatment per mile.

