# Firm 100 MW solar + hydrogen plant at Benban, Egypt

Techno-economic design model for a solar plant that delivers a flat 100 MW around the clock, comparing PV and
CSP tower generation, battery and hydrogen storage, a hydrogen-fired LM6000, and hydrogen sales at diesel energy
parity. It produces the least-cost design, its LCOE, the tariff needed for a target equity IRR, and project and
equity IRR at benchmark tariffs.

## How it works

1. **Weather** (`solar_resource.py`): hourly PVGIS-SARAH3 data for 24.45 N, 32.72 E, 2005 to 2023, with satellite
   outages repaired and the series scaled to ground-measured long-term values (GHI 2,370, DNI 2,500 kWh/m2/yr).
   NASA POWER hourly data for the same years is an independent, more pessimistic stress test.
2. **Generation profiles**: pvlib single-axis tracking PV (bifacial, DC/AC 1.25, 2,604 kWh/kWp); a compact
   molten-salt tower model calibrated to NREL SAM runs at the site.
3. **Sizing and dispatch** (`optimize.py`): one linear programme per weather year chooses the capacity of PV,
   heliostat field, salt storage, steam turbine, battery power and energy, electrolyser, hydrogen store and
   LM6000, and schedules all 8,760 hours, so that the firm load is met in every hour at the lowest tariff.
   Capacity costs enter as the flat annual revenue each unit needs to give the target equity IRR. A second pass
   with the plant fixed removes pointless battery cycling from the schedule so that reported throughput is real.
4. **Finance** (`finance.py`): nominal USD cash flows over 2 construction and 25 operating years with
   capitalised interest during construction, annuity debt, straight-line tax depreciation, loss carry-forward,
   replacements, escalating O&M and hydrogen price, and a flat electricity tariff.
5. **Validation**: each fixed design is re-dispatched on all 19 weather years (and on the NASA series) with
   unserved energy priced at 10,000 USD/MWh.
6. **Robust sizing** (`run_study.robust_design`): plants that lean on stored hydrogen are sized on the design
   year, re-dispatched on all 19 years, and re-sized with the worst failing year added until no year is short.

`params.py` holds every assumption; `model.py` joins the pieces; `run_study.py` defines and runs the cases.

## Running it

```bash
pip install numpy pandas scipy pvlib highspy
python run_study.py all --workers 4        # every design case, then the multi-year validation
python run_study.py only F_recommended     # one case
python run_study.py validate               # re-dispatch the main designs on 2005-2023
python report_data.py && python make_report.py    # results/summary.json and report/index.html
```

A single-year design takes 10 s (PV + battery) to 5 minutes (hydrogen cases); a robustly sized case takes 15 to
40 minutes. Results are written to `results/cases/<name>.json`.

`build_resource.py` and `build_nasa.py` rebuild the weather files in `data/` from raw PVGIS and NASA POWER
downloads (hosts `re.jrc.ec.europa.eu` and `power.larc.nasa.gov`).

## Files

| File | Purpose |
|---|---|
| `params.py` | Assumptions (costs, efficiencies, finance terms, benchmark tariffs) |
| `solar_resource.py` | Weather loading, calibration, PV and CSP hourly profiles, turbine derate |
| `optimize.py` | Capacity and dispatch linear programme (HiGHS interior point) |
| `finance.py` | Cash-flow model: LCOE, required tariff, IRR, DSCR |
| `model.py` | Cost roll-up, `optimise()`, `simulate()`, `financials()` |
| `run_study.py` | Case definitions, batch runner, multi-year validation |
| `report_data.py`, `make_report.py`, `report_src/` | Build the report page |
| `data/` | Hourly weather, 2005 to 2023 (PVGIS-SARAH3 and NASA POWER) |
| `results/` | Case results, validation, summary |
| `verify/` | Scripts and outputs of the independent audit |

## Sources and their status

Web search was available for the site, PV, battery, tower and diesel-price research. The search allowance ran
out before the electrolyser, turbine, benchmark and financing research, so those inputs are recalled from
published sources up to mid-2026 and were not re-checked online in this study.

| Input | Base | Basis | Status |
|---|---|---|---|
| Resource | GHI 2,370, DNI 2,500 kWh/m2/yr | PVGIS-SARAH3 scaled to ground measurements at Benban / Kom Ombo; NASA POWER cross-check | sourced online |
| PV | 450 USD/kWdc, 8 USD/kWac-yr | Egyptian projects 2024-26 at 0.41-0.49 USD/Wdc (Dandara, Obelisk, Nefer Minya) | sourced online |
| Battery | 110 USD/kWh + 150 USD/kW + 10 % owner's | 2025-26 utility LFP pricing; Egyptian 2-hour disclosures are higher per kWh | sourced online |
| CSP tower | NREL SAM default cost set | SAM and PySAM runs at the site; Chinese towers about 58 % of this; IRENA 2024 CSP 3,677 USD/kW | sourced online |
| Egyptian diesel | EGP 20.50/L, about 0.37 USD/L | Regulated pump price, 2026 | sourced online |
| Electrolyser | 49 kWh/kg (owner's figure), 1,200 USD/kW | Chinese pressurised alkaline built in Egypt; plant-level consumption is typically 52-56 kWh/kg | recalled |
| Hydrogen storage | 750 USD per usable kg (steel tubes) | Buried pipe about 500, lined rock cavern about 100 USD/kg | recalled |
| LM6000 on hydrogen | 50 MW, 37.5 % average efficiency, 1,515 USD/kW | SAC water-injected variants rated for 100 % H2; no commercial 100 % H2 reference yet | recalled |
| Benchmarks | 50 / 93 / 120 / 138 / 240 USD/MWh | Regulated gas price, LNG at about 12.5 USD/MMBtu, diesel genset arithmetic | recalled |
| Finance | 70 % debt at 7.5 % / 18 yr, 14 % equity hurdle, 22.5 % tax | DFI-led Egyptian renewable financings | recalled |

## Limits

- Dispatch has perfect foresight within each year. `verify/dispatch` shows that a 36-hour solar forecast is
  enough to reproduce it, and what operation without a forecast costs.
- Equipment forced outages are not simulated; the hydrogen turbine and its fuel reserve are the cover.
- Hourly steps; no minimum loads, start costs or standby consumption for the electrolyser and turbine.
- The hydrogen price is an assumption supplied with the brief (diesel energy parity, sold at the plant gate).
- A 100 % hydrogen LM6000 and a lined rock cavern for hydrogen are not yet commercially proven.
