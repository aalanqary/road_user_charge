# Week 1: Data Measurements And First-Pass RUC Model

## Purpose

This week established the first working version of the California Road User Charge model. The goal was to collect the basic inputs needed to estimate gasoline-tax revenue loss and translate that loss into a cents-per-mile Road User Charge.

The model chain was:

```text
vehicle counts -> VMT by class -> fuel efficiency -> gasoline gallons -> gas-tax revenue -> RUC rate
```

RUC means **Road User Charge**, which is a per-mile fee for road use.

## What I Built

| Work completed | Why it mattered |
|---|---|
| Collected California and federal fuel-tax rates | Needed to convert gallons into revenue |
| Cleaned vehicle counts by fuel class | Needed to understand the California fleet mix |
| Added EPA fuel-efficiency inputs | Needed to convert miles into gasoline gallons |
| Built a first-pass VMT allocation | Needed class-level miles for revenue and RUC calculations |
| Created initial revenue and RUC outputs | Made the model usable for discussion |

## Core Inputs

### Gas Tax Rates

| Tax input | 2026 value | Use |
|---|---:|---|
| California gasoline tax | $0.620/gallon | Main state revenue model |
| Federal gasoline tax | $0.184/gallon | Optional comparison |
| California diesel tax | $0.472/gallon | Future diesel-specific work |
| Federal diesel tax | $0.244/gallon | Future diesel-specific work |

### Vehicle Counts

| Class | 2026 vehicles | Fleet share |
|---|---:|---:|
| Gasoline | 24,291,590 | 78.33% |
| Diesel | 1,260,625 | 4.06% |
| Hybrid | 2,550,727 | 8.22% |
| Battery Electric | 1,762,928 | 5.68% |
| Other | 1,146,224 | 3.70% |
| **Total** | **31,012,094** | **100.00%** |

### First-Pass Fuel Efficiency

| Class | MPG / MPGe | Gasoline gallons per mile |
|---|---:|---:|
| Gasoline | 20.19 | 0.04954 |
| Diesel | 23.98 | 0.04169 |
| Hybrid | 37.27 | 0.02683 |
| Battery Electric | 93.57 MPGe | 0.00000 |
| Other | 37.07 | 0.02698 |

For gasoline-tax revenue, battery electric vehicles produce zero gasoline gallons.

## First-Pass VMT Method

The first VMT method used a transparent fallback:

```text
class VMT = statewide VMT * vehicle class share
```

This means each class gets the same average annual miles per vehicle. It is simple and reproducible, but it is not the final behavioral claim.

| Class | Estimated 2026 VMT | Annual miles per vehicle |
|---|---:|---:|
| Gasoline | 263.91B | 10,864 |
| Diesel | 13.70B | 10,864 |
| Hybrid | 27.71B | 10,864 |
| Battery Electric | 19.15B | 10,864 |
| Other | 12.45B | 10,864 |
| **Total** | **336.92B** |  |

## First-Pass Results

| Result | 2026 estimate |
|---|---:|
| All-ICE baseline state gas-tax revenue | $10.35B |
| Actual modeled state gas-tax revenue | $8.78B |
| Estimated revenue gap | $1.57B |
| Uniform RUC to close gap | 0.467 cents/mile |
| EV-only RUC to close gap | 8.215 cents/mile |

## Main Takeaway

The first week produced a working model and showed why VMT by class matters. The same revenue gap looks small if spread across all vehicle miles, but much larger if only EVs pay. The biggest weakness was that the VMT split still assumed every vehicle class drives the same number of miles per year.

## Next Step

The next improvement was to replace or test the simple vehicle-share VMT method using stronger class-specific VMT approaches, especially CARB EMFAC and spatial methods.

