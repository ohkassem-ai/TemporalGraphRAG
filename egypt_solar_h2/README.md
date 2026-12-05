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
   models, an equipment-outage test, an hour-by-hour simulation that runs the plant on a solar forecast
   instead of the optimiser's perfect foresight (`verify/lean_rules/forecast_rule.py`), and a continuous
   19-year run in which hydrogen stores carry over each year boundary (`verify/chain/`).

`params.py` holds every assumption; `model.py` joins the pieces; `run_study.py` defines and runs the cases.

## Fuel options for the turbine

- **Hydrogen made on site**: electrolyser at 49 kWh/kg plus compression, stored in steel tubes (830 USD per usable
  kg), buried pipe (500) or a lined rock cavern (100). Surplus hydrogen is sold at the plant gate at the energy
  price of diesel (1 kg = 3.343 L; 0.65 USD/L gives 2.17 USD/kg).
- **Bought diesel** (`gt_fuel_buy_diesel_per_l`): the same LM6000 as a dual-fuel machine with a diesel tank. No
  electrolyser is needed. Diesel arrives by road at no more than `gt_fuel_delivery_m3_per_day` (100 m3/day,
  about three tankers), so the optimiser sizes the tank to ride through a dust spell; the tank costs
  1.50 USD per litre of capacity plus its first fill. Cases `L_diesel_*`; `L_diesel_peak_robust` adds a
  contracted 40 MW block from 18:00 to 22:00, and `L_diesel_h2_free_*` leave the optimiser free to add an
  electrolyser (the hydrogen then shares the fuel tank in the model; a real plant would sell it as made).

## Fuel prices: long run and late 2026

The central case uses long-run planning prices: diesel 0.65 USD/L (hydrogen 2.17 USD/kg) and LNG
12.5 USD/MMBtu. Spot prices in late 2026 are far higher: US Gulf Coast diesel 0.99 USD/L on 1 December 2026 and
LNG in Asia / gas in Europe about 29 USD/MMBtu in October 2026 (FRED series DDFUELUSGULF, PNGASJPUSDM,
PNGASEUUSDM). `params.py` holds both sets (`benchmark_tariffs`, `benchmark_tariffs_spot`), the cases
`*_d100_robust` re-size the main plants at diesel 1.00 USD/L, and the report shows both.

## Running it

```bash
pip install numpy pandas scipy pvlib highspy
python run_study.py all --workers 4          # every case, then the multi-year validation (about 2 hours on 4 cores)
python run_study.py only F_recommended       # one case; add --force to overwrite
python run_study.py validate --workers 4     # re-dispatch the main designs on 2005-2023 and on NASA weather
python dispatch_extra.py                     # hourly dispatch and monthly turbine hours of the diesel-backed plant
python verify/outage/outage_check.py F_recommended B_pv_battery L_diesel_turbine_robust L_lean_cavern_robust
python verify/outage/extra_checks.py         # two-turbine plant with one unit out; one-turbine plant at 48 MW
python verify/chain/chained_years.py L_lean_cavern_robust F_recommended   # 2005-2023 as one continuous run
python verify/chain/winter_years.py L_lean_cavern_robust F_recommended    # July-to-June years, each winter in one piece
python verify/lean_rules/forecast_rule.py L_diesel_turbine_robust 48 0.8 0.15 300   # horizon, skill, margin, buffer
python verify/lean_rules/forecast_rule.py L_diesel_turbine_robust 48 0.8 0.15 300 1.0 0.02 24 1   # + start failures
python report_data.py && python make_report.py   # results/summary.json, results/RESULTS.md, report/index.html
```

A single-year design takes 10 s (PV + battery) to 5 minutes (tower cases); a robustly sized case takes 5 to 15
minutes. Results are written to `results/cases/<name>.json`. Each validation row carries a signature of the
design it was run on (`design_sig`); `report_data.py` ignores rows whose signature no longer matches the case, and
`run_study.py validate` re-runs them. A robustly sized case that is still short in some year is written with
`robust_ok: false` and flagged in the report tables.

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
`verify/inputs`, `verify/redteam` and `verify/check_*` were run against that snapshot; `verify/outage`,
`verify/chain` and `verify/lean_rules/forecast_*.json` are for the current designs.

## Sources and their status

Web search was available for the site, PV, battery, tower and diesel-price research. The search allowance ran
out before the electrolyser, turbine, benchmark and financing research, so those inputs were first recalled from
published sources up to mid-2026. On 4 December 2026 a second pass compared the inputs with pages fetched
directly from FRED, the US Treasury, PwC tax summaries, Damodaran's country-risk tables and Wikipedia.

| Input | Base | Basis | Status |
|---|---|---|---|
| Resource | GHI 2,370, DNI 2,500 kWh/m2/yr | PVGIS-SARAH3 scaled to ground measurements at Benban / Kom Ombo; NASA POWER cross-check | sourced online |
| PV | 450 USD/kWdc, 8 USD/kWac-yr, 2,604 kWh/kWp | Egyptian projects 2024-26 at 0.41-0.49 USD/Wdc; the Benban park's reported output implies 2,100-2,500 kWh/kWp, so the yield used is above the park's | sourced online |
| Battery | 110 USD/kWh + 150 USD/kW + 10 % owner's cost; 86 % round trip; 97.5 % available; cells replaced in year 20 at 55 USD/kWh | 2025-26 utility LFP pricing; 2025 world average system price about 120 USD/kWh | sourced online |
| CSP tower | NREL SAM 2025 default cost set + 6 % for a 36-month build; 96 % available | SAM and PySAM runs at the site; towers outside China 7,150-8,860 USD/kW; Chinese towers about 58 % of SAM (not re-checked) | sourced online |
| Egyptian diesel | EGP 20.50/L, about 0.37 USD/L | Regulated pump price, 2026 | sourced online in the first pass |
| Electrolyser | 49 kWh/kg (owner's figure), 1,500 USD/kW installed, 97 % available | Published figures for working plants are 50-55 kWh/kg, so 49 is at the optimistic end; Chinese stack life quoted at 60,000 h against 80,000 h here | premise; cost recalled |
| Hydrogen storage | 830 USD per usable kg (steel tubes) | Buried pipe about 500, lined rock cavern about 100 USD/kg | recalled |
| LM6000 | 50 MW ISO, 37.5 % average efficiency, 1,515 USD/kW; 80 kg H2 or 267 L diesel per MWh | 50 MW needs spray intercooling (basic unit about 43 MW); about 48 MW at the site; no commercial 100 % H2 reference yet; diesel operation is standard | recalled |
| Common facilities | 3 % added to the capital cost of every component | Allowance for shared buildings, plant controller, internal HV network and spares (`integration_adder`); capital costs in the report include it | allowance, not sourced |
| Hydrogen and diesel price | 0.65 USD/L diesel, hydrogen 2.17 USD/kg at the gate | Owner's premise of diesel parity at a long-run price; scenarios at 0.37, 0.80 and 1.00 USD/L; spot 0.99 USD/L on 1 Dec 2026 | premise; spot checked |
| Benchmarks | 50 / 93 / 120 / 138 / 212 USD/MWh long run; 199 / 259 / 304 at late-2026 prices | Regulated gas 4 USD/MMBtu, LNG 12.5 (long run) and 29 (Oct 2026) USD/MMBtu, diesel gensets at 0.37, 0.65 and 1.00 USD/L | spot prices checked; heat rates and regulated prices recalled |
| Finance | 70 % debt at 7.5 % / 18 yr, 14 % equity hurdle, 22.5 % tax, 2.3 % inflation | 7.5 % is 2.4 points over the 10-year US Treasury (5.08 % on 3 Dec 2026): development-bank terms. Tax rate and health levy confirmed (PwC, Aug 2026) | tax and base rates checked; loan terms recalled |

Not in the model, found by the second pass: Egypt's thin-capitalisation limit is now 2:1 (Law 151 of 2026), which
disallows part of the interest at 70 % gearing (about +0.5 % on the tariff); the health levy became deductible in
August 2026 (about -0.1 %); tax losses expire after five years (no effect with straight-line depreciation).

## Limits

- Sizing and validation close each weather year on itself (a store ends 31 December where it started on
  1 January). `verify/chain/` re-runs the hydrogen plants with the years in sequence.
- The optimiser has perfect foresight within each year. `verify/lean_rules/forecast_rule.py` shows what the
  diesel-backed plant does on a 48-hour forecast of limited skill: with one turbine it can fall short in a few
  tens of hours over 19 years on unforecast dust days; with two turbines it is never short. The same script
  tracks the diesel tank and can draw random turbine start failures.
- Average availability of PV, battery and electrolyser is in the sizing; the turbine's is not. Coincident forced
  outages are tested in `verify/outage` and by the start-failure simulation, but not costed.
- Tariffs are in first-operating-year dollars with no inflation between the 2026 cost base and the start of
  operation, which overstates them by 2 to 5 % in 2026 money.
- Hourly steps; no ramps, minimum loads, start-up fuel or standby consumption for the electrolyser and turbine
  (start maintenance is in the turbine's variable O&M).
- The hydrogen price is a premise of the brief (diesel energy parity at the plant gate). Lenders would want it
  under contract; `finance.bank_case` shows the tariff if debt is sized on electricity revenue alone.
- A 100 % hydrogen LM6000 and a lined rock cavern for hydrogen are not yet commercially proven. Benban stands
  on Nubian sandstone; the nearest granite is around Aswan, about 40 km away.
- Grid connection beyond the fence, VAT and customs duty are not costed.
