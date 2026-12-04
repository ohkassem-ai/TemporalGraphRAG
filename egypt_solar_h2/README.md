# Firm 100 MW solar plant at Benban, Egypt: PV, tower, battery, hydrogen and an LM6000

Techno-economic design model for a solar plant that delivers a flat 100 MW around the clock. It compares PV and a
CSP tower, battery and hydrogen storage, an LM6000 turbine on hydrogen or diesel, and hydrogen sales at diesel
energy parity. For each plant it gives the least-cost sizing, the LCOE, the tariff needed for a target equity
IRR, and project and equity IRR at benchmark tariffs.

- Results table: [`results/RESULTS.md`](results/RESULTS.md) (written by `make_report.py`)
- Report page: `report/index.html`
- All numbers quoted in the report: `results/report_facts.json`

## How it works

1. **Weather** (`solar_resource.py`): hourly PVGIS-SARAH3 data for 24.45 N, 32.72 E, 2005 to 2023, with satellite
   outages repaired and the series scaled to ground-measured long-term values (GHI 2,370, DNI 2,500 kWh/m2/yr).
   NASA POWER hourly data for the same years is an independent, more pessimistic stress test.
2. **Generation profiles**: pvlib single-axis tracking PV (bifacial, DC/AC 1.25, 2,604 kWh/kWp); a compact
   molten-salt tower model calibrated to NREL SAM runs at the site.
3. **Sizing and dispatch** (`optimize.py`): a linear programme chooses the capacity of PV, heliostat field, salt
   storage, steam turbine, battery power and energy, electrolyser, fuel store and LM6000, and schedules every
   hour, so that the firm load (plus 1 % house load) is met in every hour at the lowest tariff. Capacity costs
   enter as the annual revenue each unit needs to give the target equity IRR. A second pass with the plant fixed
   removes pointless battery cycling so that reported throughput is real.
4. **Robust sizing** (`run_study.robust_design`): headline plants are sized on the 2009 weather year,
   re-dispatched on all 19 years with the turbine's fuel reserve held back, and re-sized with the worst failing
   year added as a second scenario until no year is short. The operating results quoted for these plants are the
   19-year average.
5. **Finance** (`finance.py`): nominal USD cash flows over 2 construction and 25 operating years: capitalised
   interest and commitment fee, 70 % annuity debt, straight-line tax depreciation, loss carry-forward,
   replacements, working capital, a debt-service reserve letter of credit, land and health levies and
   decommissioning. The tariff and the hydrogen price rise with inflation (2.3 %/yr), so every tariff and LCOE is
   in 2026 money and comparable with today's benchmark costs; the equivalent price fixed for 25 years is about
   16 % higher and is reported next to it.
6. **Checks**: `verify/` holds independent re-derivations of the optimiser, dispatch, finance and resource
   models, an equipment-outage test, and an hour-by-hour simulation that runs the plant on a solar forecast
   instead of the optimiser's perfect foresight (`verify/lean_rules/forecast_rule.py`).

`params.py` holds every assumption; `model.py` joins the pieces; `run_study.py` defines and runs the cases.

## Fuel options for the turbine

- **Hydrogen made on site**: electrolyser at 49 kWh/kg plus compression, stored in steel tubes (830 USD per usable
  kg), buried pipe (500) or a lined rock cavern (100). Surplus hydrogen is sold at the plant gate at the energy
  price of diesel (1 kg = 3.343 L; 0.65 USD/L gives 2.17 USD/kg).
- **Bought diesel** (`gt_fuel_buy_diesel_per_l`): the same LM6000 as a dual-fuel machine with a diesel tank. No
  electrolyser is needed. Cases `L_diesel_*`.

## Running it

```bash
pip install numpy pandas scipy pvlib highspy
python run_study.py all --workers 4          # every case, then the multi-year validation (about 2 hours on 4 cores)
python run_study.py only F_recommended       # one case; add --force to overwrite
python run_study.py validate --workers 4     # re-dispatch the main designs on 2005-2023 and on NASA weather
python dispatch_extra.py                     # hourly dispatch and monthly turbine hours of the diesel-backed plant
python verify/outage/outage_check.py F_recommended B_pv_battery L_diesel_turbine_robust L_lean_cavern_robust
python verify/lean_rules/forecast_rule.py L_diesel_turbine_robust 48 0.8 0.15 300   # horizon, skill, margin, buffer
python report_data.py && python make_report.py   # results/summary.json, results/RESULTS.md, report/index.html
```

A single-year design takes 10 s (PV + battery) to 5 minutes (tower cases); a robustly sized case takes 5 to 15
minutes. Results are written to `results/cases/<name>.json`.

`build_resource.py` and `build_nasa.py` rebuild the weather files in `data/` from raw PVGIS and NASA POWER
downloads (hosts `re.jrc.ec.europa.eu` and `power.larc.nasa.gov`).

## Files

| File | Purpose |
|---|---|
| `params.py` | Assumptions (costs, efficiencies, finance terms, benchmark tariffs) |
| `solar_resource.py` | Weather loading, calibration, PV and CSP hourly profiles, turbine derate |
| `optimize.py` | Capacity and dispatch linear programme (HiGHS interior point) |
| `finance.py` | Cash-flow model: LCOE, required tariff, IRR, DSCR, lender's case |
| `model.py` | Cost roll-up, `optimise()`, `simulate()`, `financials()` |
| `run_study.py` | Case definitions, robust sizing, batch runner, multi-year validation |
| `dispatch_extra.py` | Hourly dispatch and monthly turbine statistics for the report |
| `report_data.py`, `make_report.py`, `report_src/` | Build the report page and the results table |
| `data/` | Hourly weather, 2005 to 2023 (PVGIS-SARAH3 and NASA POWER) |
| `results/` | Case results, validation, summary; `results/pre_audit/` is the first-draft snapshot |
| `verify/` | Scripts and outputs of the independent checks |

`results/pre_audit/` keeps the results of the first draft, before the audit changed inputs, price basis and
sizing method. The audit scripts under `verify/dispatch`, `verify/finance`, `verify/lp`, `verify/resource`,
`verify/inputs`, `verify/redteam` and `verify/check_*` were run against that snapshot; `verify/outage` and
`verify/lean_rules/forecast_*.json` are for the current designs.

## Sources and their status

Web search was available for the site, PV, battery, tower and diesel-price research. The search allowance ran
out before the electrolyser, turbine, benchmark and financing research, so those inputs are recalled from
published sources up to mid-2026 and were not re-checked online in this study.

| Input | Base | Basis | Status |
|---|---|---|---|
| Resource | GHI 2,370, DNI 2,500 kWh/m2/yr | PVGIS-SARAH3 scaled to ground measurements at Benban / Kom Ombo; NASA POWER cross-check | sourced online |
| PV | 450 USD/kWdc, 8 USD/kWac-yr, 2,604 kWh/kWp | Egyptian projects 2024-26 at 0.41-0.49 USD/Wdc; yield is at the top of the published range | sourced online |
| Battery | 110 USD/kWh + 150 USD/kW + 10 % owner's cost; 86 % round trip; 97.5 % available; cells replaced in year 20 at 55 USD/kWh | 2025-26 utility LFP pricing | sourced online |
| CSP tower | NREL SAM 2025 default cost set + 6 % for a 36-month build; 96 % available | SAM and PySAM runs at the site; Chinese towers about 58 % of this | sourced online |
| Egyptian diesel | EGP 20.50/L, about 0.37 USD/L | Regulated pump price, 2026 | sourced online |
| Electrolyser | 49 kWh/kg (owner's figure), 1,500 USD/kW installed, 97 % available | Low end of published figures for Chinese pressurised alkaline installed abroad; plant-level consumption is typically 52-56 kWh/kg | recalled |
| Hydrogen storage | 830 USD per usable kg (steel tubes) | Buried pipe about 500, lined rock cavern about 100 USD/kg | recalled |
| LM6000 | 50 MW ISO, 37.5 % average efficiency, 1,515 USD/kW; 80 kg H2 or 267 L diesel per MWh | Water-injected combustor variants are rated for 100 % H2; no commercial 100 % H2 reference yet; diesel operation is standard | recalled |
| Hydrogen and diesel price | 0.65 USD/L diesel (import parity), hydrogen 2.17 USD/kg at the gate | Owner's premise of diesel parity; scenarios at 0.37, 0.80 and 1.00 USD/L | premise |
| Benchmarks | 50 / 93 / 120 / 138 / 200 USD/MWh | Regulated gas price, LNG at about 12.5 USD/MMBtu, diesel gensets at 0.37 and 0.65 USD/L | recalled |
| Finance | 70 % debt at 7.5 % / 18 yr, 14 % equity hurdle, 22.5 % tax, 2.3 % inflation | DFI-led Egyptian renewable financings | recalled |

## Limits

- The optimiser has perfect foresight within each year. `verify/lean_rules/forecast_rule.py` shows what the
  diesel-backed plant does on a 48-hour forecast of limited skill: with one turbine it can fall short in a few
  tens of hours over 19 years on unforecast dust days; with two turbines it is never short.
- Average equipment availability is in the sizing; coincident forced outages are tested in `verify/outage` but
  not costed.
- Hourly steps; no minimum loads, start costs or standby consumption for the electrolyser and turbine.
- The hydrogen price is a premise of the brief (diesel energy parity at the plant gate). Lenders would want it
  under contract; `finance.bank_case` shows the tariff if debt is sized on electricity revenue alone.
- A 100 % hydrogen LM6000 and a lined rock cavern for hydrogen are not yet commercially proven.
- Grid connection beyond the fence, VAT and customs duty are not costed.
