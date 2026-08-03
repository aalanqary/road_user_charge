# Week 2: VMT Method Development

## Purpose

This week focused on improving the weakest part of the first-pass model: **VMT by class**.

VMT means vehicle miles traveled. It matters because both gasoline-tax revenue and RUC rates depend on how many miles each vehicle class drives.

The core question was:

```text
How should total California VMT be distributed across gasoline, diesel, hybrid, battery electric, and other vehicles?
```

## What I Built

| Work completed | Why it mattered |
|---|---|
| Compared multiple VMT methods | Avoided relying on one assumption |
| Added CARB EMFAC statewide class VMT | Improved the statewide class split |
| Built county spatial VMT | Created a clean geographic reporting method |
| Built grid spatial VMT | Created a more detailed map/grid method |
| Added mileage multiplier sensitivity | Showed how assumptions affect results |
| Improved fuel efficiency weighting | Made MPG better match California's fleet |

## VMT Methods Compared

| Method | Name | Best use | Main limitation |
|---|---|---|---|
| 1 | Equal annual miles / vehicle-share baseline | Simple baseline | Assumes every class drives the same amount |
| 2 | CARB EMFAC statewide class VMT | Best statewide class split | Model-based, not spatial by itself |
| 3 | County spatial VMT | Best clean geographic report method | County registration mix is still a proxy |
| 4 | Grid spatial VMT | Detailed map/grid method | More approximate |
| 5 | Mileage multiplier sensitivity | Stress-test assumptions | Depends on chosen multipliers |

## Key VMT Results

All methods were scaled to the same 2026 statewide VMT total: **336.92B miles**.

| Class | Baseline | EMFAC | County spatial | Grid spatial | Multiplier |
|---|---:|---:|---:|---:|---:|
| Gasoline | 263.91B | 254.27B | 264.93B | 260.42B | 263.25B |
| Diesel | 13.70B | 28.27B | 14.02B | 16.36B | 15.03B |
| Hybrid | 27.71B | 29.57B | 27.01B | 25.78B | 29.03B |
| Battery Electric | 19.15B | 24.02B | 18.45B | 19.01B | 17.19B |
| Other | 12.45B | 0.79B | 12.51B | 15.35B | 12.42B |

## What EMFAC Changed

CARB EMFAC was the biggest statewide improvement because it estimates vehicle activity, not just vehicle counts.

In the simple baseline, each class gets the same annual miles per vehicle. EMFAC changed that by assigning:

- more VMT to diesel vehicles,
- more VMT to battery electric vehicles,
- slightly less VMT to gasoline vehicles.

That matters for revenue because diesel is not gasoline-tax revenue, and BEVs use zero gasoline.

## County And Grid Spatial Methods

The county method used Caltrans Public Road Data / HPMS county VMT controls and split each county's VMT using DMV class shares. This is the cleanest method for explaining geography.

Top county VMT totals:

| County | Estimated VMT |
|---|---:|
| Los Angeles | 76.51B |
| San Diego | 28.80B |
| Orange | 24.82B |
| San Bernardino | 23.69B |
| Riverside | 22.52B |

The grid method used Caltrans traffic count points and a 0.25-degree grid. This is better for map-style outputs, but it is more approximate than the county method.

## Improved Fuel Efficiency

The first MPG pass used broad EPA averages. This week improved the inputs by weighting EPA MPG records with California DMV vehicle counts.

| Class | Weighted MPG / MPGe | Gasoline gallons per mile |
|---|---:|---:|
| Gasoline | 20.82 MPG | 0.04803 |
| Diesel | 24.21 MPG | 0.04130 |
| Hybrid | 34.68 MPG | 0.02884 |
| Battery Electric | 104.76 MPGe | 0.00000 |
| Other | 25.26 MPG | 0.03958 |

This made the fuel-use calculation more California-specific.

## Method Judgment

| Need | Best method |
|---|---|
| Main statewide class VMT estimate | EMFAC |
| Geographic reporting | County spatial VMT |
| Detailed map/grid output | Grid spatial VMT |
| Transparent comparison | Equal-miles baseline |
| Assumption stress test | Mileage multiplier sensitivity |

## Main Takeaway

The second week turned VMT from one simple fallback into a defensible method comparison. The strongest statewide method became EMFAC, while the county and grid methods gave spatial ways to describe where VMT occurs.

## Next Step

The next step was to connect the optimized VMT methods to gasoline gallons, gasoline-tax revenue, CDTFA validation, and RUC cents-per-mile scenarios.

