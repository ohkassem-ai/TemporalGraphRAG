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

## Wind, and a salt cavern on the Gulf of Suez

`site` in `params.py` picks the plant's location and `allow_wind` lets the optimiser add a wind farm next to the
PV (cases `W_*`, run with `python run_study.py wind --workers 4`).

- **Sites**: Benban (24.45 N, 32.72 E) as before, and the Gulf of Suez coast west of Ras Ghareb (PV at
  28.30 N, 32.90 E; wind at the NASA POWER grid point 28.35 N, 33.00 E), next to the Masdar/Infinity
  200 MW and Suez Wind farms. Ras Ghareb solar uses PVGIS-SARAH3 with Benban's ground calibration
  (2,556 kWh/kWp against 2,604 at Benban).
- **Wind output** (`wind_resource.py`): NASA POWER hourly MERRA-2 wind at 10 m and 50 m, 2005-2023,
  extrapolated to hub height with each hour's own shear exponent (clipped to 0-0.30), corrected for air density,
  run through a generic power curve set by the rotor's specific power, smoothed for turbulence and spread across
  the farm, less 14.7 % losses (wakes 8 %, electrical 2.5 %, availability 3 %, performance 2 %).
  Ras Ghareb: 110 m hub, 300 W/m2 (7.2-7.8 MW turbines with 182 m rotors, as being built there), speed scale
  1.0, net capacity factor 45 %; developers' expected output for the farms around it is 45-52 %.
  Benban: 120 m hub, 230 W/m2, speed scale 0.89, net capacity factor 42 %. No wind farm or public measurement
  exists near Benban, so the scale can only be set from other models (`verify/wind/xcheck.py`, which reads ERA5
  at 100 m from the Open-Meteo archive and the Global Wind Atlas v4 rasters for Egypt):

  | Source, mean wind at 100 m 2005-2023 | Benban m/s | Ras Ghareb m/s | Benban scale | Benban net CF |
  |---|---|---|---|---|
  | MERRA-2 (NASA POWER), carried to 100 m the model's way | 7.82 | 8.11 | 1.00 | 50 % |
  | Global Wind Atlas v4 | 6.97 | 10.31 | 0.89 | 42 % |
  | ERA5 | 5.91 | 7.52 | 0.76 | 31 % |
  | ERA5, Benban/Ras Ghareb ratio on the farm-checked Ras Ghareb level | 6.38 | 8.11 | 0.82 | 36 % |
  | Global Wind Atlas, the same ratio method | 5.48 | 8.11 | 0.70 | 26 % |

  The central 0.89 matches the atlas's Benban figure, but the atlas also puts Ras Ghareb at 10.3 m/s, 27 % above
  the level its farms are expected to deliver (scale 1.0 on MERRA-2, 45 %), so it probably overstates Benban as
  well. Taking out each model's Ras Ghareb error leaves Benban at 0.70-0.82 (26-36 %): the central case is the top
  of the range. Cases at 0.70, 0.78 and 1.0 are run. MERRA-2 and ERA5 agree on the diurnal shape (night wind
  well above midday) and their hourly series correlate at 0.77. The Benban night-time wind needs a year of mast
  or lidar measurement before it can be relied on.
- **Wind cost**: 1,100 USD/kW installed plus the 3 % integration allowance, 32 USD/kW-yr O&M plus 0.4 %
  insurance. EBRD project summaries for the Gulf of Suez farms approved 2023-26 give 1,041-1,289 USD/kW of
  total project cost, including financing costs (Suez Wind 1.1 GW 1,041; Masdar/Infinity 200 MW 1,084; Red Sea Wind 650 MW 1,283; Alcazar
  2 x 250 MW 1,284-1,289); Shadwan 900 MW at 802 is not yet approved.
- **Salt cavern** (Ras Ghareb): 30 USD per usable kg installed, 2 % a year O&M and 0.4 kg of cushion gas per
  usable kg bought once at the hydrogen price. 30 USD/kg is a large cavern (3,000 t and more); one small cavern
  costs 80-200 USD/kg because wells, leaching plant and brine line are fixed costs, so the cases also run 60 and
  100 USD/kg and one with the cavern held at 2,500 t or more. The Gulf of Suez rift holds Upper Miocene rock salt
  (South Gharib and Zeit Formations), but its depth, thickness and purity at any onshore plot near Ras Ghareb
  are not known from public sources, the salt is interbedded with anhydrite and shale, and the area has been
  drilled for oil since 1938. A cavern there would be the first in Egypt and depends on an appraisal well.
- **Sweeps** (`sweep.py CASE VARIABLE V1,V2,...`): the case re-sized with one capacity fixed at each value, on the
  weather years its robust sizing ended with: the battery-size and wind-size curves in the report.

- **Wind and PV at different sites** (`wind_site`, `wind_grid_charge_per_mwh`, `wind_grid_loss`): the wind farm on
  the Gulf of Suez near Ras Ghareb, everything else at Benban, the two joined through the national grid. The
  wind output is cut by the loss (3 %) and each MWh of wind used pays the grid charge (5 USD/MWh, assumed, indexed
  with inflation) in both the LP and the cash flows. Cases `W_split_cavern_robust` and `P_split_cavern_own_robust`.
- **Cheaper wind**: `*_wc850_robust` re-size the Benban, Ras Ghareb and split plants at 850 USD/kW, near
  Shadwan's 802.

Every wind case chooses wind, PV, battery, electrolyser and store together for the lowest cost, so the mix it
returns is the best one for its site; the wind-size sweeps show how flat the cost is around it.

`build_wind.py RAW_DIR` rebuilds `data/*_wind_nasa_2005_2023.csv.gz` and the Ras Ghareb solar files from raw
NASA POWER and PVGIS downloads.

## Peak sales to the grid, and the cost over the plant's life

- **Peak sales** (`export_mw_max`, cases `P_*`): the plant may sell up to 50 MW (100 MW in `*_x100`) above the
  firm 100 MW from 18:00 to 22:00 local time (19:00 to 23:00 under summer time), through a grid connection costing
  60 USD/kW with 1 % a year O&M, sized by the optimiser. `export_price_per_mwh = None` pays the exports the plant's
  own tariff: `run_study.run_case` solves the tariff and the design together by fixed-point (Dinkelbach)
  iteration, crediting exports at `export_lp_price` and re-pricing from the 19-year mean until the change is below
  0.5 USD/MWh; `case_assumptions(name)` reloads the price a stored design was sized at. A number fixes the price
  (cases at 120, 200 and 260 USD/MWh) and the exports become a separate revenue stream. The LP exports only when
  the price beats the marginal cost of the source, so on own-tariff terms the energy comes from PV and battery
  headroom, not from turbine fuel (about 174 USD/MWh of diesel or hydrogen at diesel parity).
- **LCOE**: the year-1 price, indexed at 2.3 % a year, that sets the after-tax NPV at the WACC (8.27 %) to zero, over
  25 years of operation after a 2-year build (years after 25, for longer lives, at 9.25 %). The report's LCOE counts every kWh sold, firm and peak. The tariff
  for a 14 % equity return is higher because the 70 % debt is repaid over 18 years.
- **Hydrogen sales**: the firm plants sell only what is left after the load, the battery and the turbine's
  reserve: 2.3-2.4 kt a year without wind at 2.17 USD/kg (about 5-6 % of revenue, 5-6 USD/MWh off the LCOE), 3.6 kt
  at the late-2026 price. Left to choose a level daily contract, the Benban plants sign little or none; plants with
  no turbine to serve sell 16-19 kt. See the report's "Hydrogen sold as fuel" table.
- **Equipment lives inside the 25 years**: PV inverters replaced in year 14 and modules topped up each year for
  0.5 %/yr degradation; battery cells topped up each year (1.2 USD/kWh-yr), DC blocks replaced in year 20
  (55 USD/kWh) and inverters in year 15; electrolyser stacks every 80,000 h (16 % of capex, charged per MWh);
  LM6000 overhauls in its 9 USD/MWh running cost plus 20 USD/kW-yr. Parts that outlast 25 years (modules, caverns,
  turbine casing, grid connection) get no residual value, and 2 % of capex is spent on decommissioning.
  `fin_life` from 30 to 50 re-prices a plant over a longer life (next section).

## Lives of 30 to 50 years: refurbishment and refinancing

`fin_life` sets the operating life. A 25-year plant is unchanged by everything below except the wind fade, which
applies from year 1. Values were set with a review panel of three specialists (PV and wind; storage, hydrogen and
turbine; finance and tax), each proposal challenged by a second reviewer, from recalled sources: web search was not
available, and only PwC's Egypt tax summary was read online. Low-high ranges are given where the panel gave them.

- **Rules** (`params.py`, life block): a periodic replacement is made only if 5 operating years follow it
  (`repl_min_left`; 8 for battery DC blocks and PCS after year 25, `bess_late_min_left`, otherwise the old blocks
  are kept with 2.5 USD/kWh-yr augmentation and the PCS gets a 5 USD/kW refresh); a life-extension package only if
  10 do (`ext_min_left`); a full repowering only if 15 do (`repower_min_left`). Otherwise the part runs to the end,
  repaired out of O&M. The 8-year rule for battery blocks is a technical limit, not a cost choice: on the model's
  costs alone, keeping the year-20 blocks to year 50 with heavier augmentation would look about 0.4 USD/MWh cheaper,
  but those cells would be 30 years old and past about 10,000 cycles, beyond any warranty or record.
- **PV runs on** (`pv_repower = False`): no full repowering. Module fade is 0.7 %/yr in years 26-35 and 0.9 %/yr
  after (range 0.5-1.4), made up by augmentation; failed modules are swapped string by string at 0.3 %, 1 % and 2 %
  of the DC a year in years 26-30, 31-40 and 41-50 (pessimistic 0.5/2.0/3.5) at 160 USD/kWdc plus 7 % owner's
  costs, and each kWdc swapped for a higher-power module adds 0.5 kWdc, which is credited against augmentation.
  Inverters in years 14, 28 and 42 (10 % more after year 25 for the grid code then); tracker drives in year 25
  (15 USD/kWdc) and year 40 (10); transformer oil in year 25 (1 USD/kWac); string cables and connectors in year 30
  (8 USD/kWdc); MV transformers in year 35 (15 USD/kWac); piles 3 USD/kWdc at Benban, 20 at Ras Ghareb. PV kit
  bought after year 25 costs 1 %/yr less in real terms from 2026, floor 75 %. `pv_repower = True` is the stress case:
  new modules in year 30 at 180 USD/kWdc; it costs about 0.7-0.8 USD/MWh more at 45-50 years.
- **Wind**: life-extension packages of 40 USD/kW (to 30 years) or 75 (to 35-40) in year 25, a second at 120 USD/kW
  in year 35 for 40 years (range 60-250); for 45-50 years a repowering in year 30 at 75 % of greenfield before
  owner's costs (range 70-95 %), turbines 0.5 %/yr cheaper in real terms to a floor of 85 %, with a quarter of a
  year's wind lost while it is staged (charged at 85 USD/MWh). No turbine runs past 40 without a repowering. Output
  fades 0.2 %/yr from year 1 (range 0.1-0.5) and availability falls 1 point in years 21-30 and 2 after, both reset
  by a repowering; the lost energy is charged at 60 USD/MWh. The optimiser does not see the fade.
- **Storage, hydrogen, turbine**: battery DC blocks again in year 40 (50 USD/kWh), battery MV transformers in year 35
  (10 USD/kW); electrolyser balance of plant, rectifier and controls (17 % of electrolyser capex) and compressors
  (60 % of theirs) in year 25, transformers in year 35, controls again in year 40; fuel store in year 30 (steel tubes
  6 %, rock cavern 8 %, diesel tank 15 %) or year 25 (salt cavern 20 %, a well workover); LM6000 package in year 30
  (14 %), or a 4 % controls and inspection event when only 5-9 years follow; common facilities 1.5 % of MW-scaled
  capex in year 30 and 1 % in year 40 (0.3 % for protection and SCADA only when 5-9 years follow); export connection
  15 % in year 30; 0.5 % of capex for the grid code in year 26. Fixed O&M ageing from year 26 by part: PV +10/20/30 %
  (years 26/31/41), wind +30/40/55 % (26/31/36; less after a repowering), electrolyser and LM6000 +15 %, battery
  +5 %, the rest +10 %.
- **Costs and accounting**: every event after year 25, and every refurbishment, carries 7 % owner's costs
  (`refurb_owner_frac`) and 10 % contingency and customs (`refurb_contingency`). Refurbishments and repowering are
  capitalised and written off straight line over min(6, years left) (`Fin.dep_years_capital`: Egypt's 25 % declining
  balance with the 30 % first-year allowance, in present-value terms); periodic replacements are expensed in every
  year, as in the 25-year model. Tax losses expire after 5 years (`Fin.loss_cf_years`). USD 2.7 m is spent over
  years 21-23 to arrange a second contract, and again over years 36-38 for a third.
- **Contracts** (`Fin.ppa*`): the first PPA ends in year 25; a second is signed in year 23 and runs to year 40 (or
  the end of life); a third, signed in year 38, covers years 41-50. The later ones pay `ppa2_share` (60 %, range
  35-90 %) of the first contract's indexed price in the tariff calculations. Neither the PPA nor the NREA usufruct
  gives a right to renew.
- **LCOE over a long life**: one indexed price for the whole life, with years 26 on discounted at `Fin.wacc_late`
  (9.25 %, range 8.3-10.5 %: no development-bank loans or guarantees for an extension, and Egypt's USD bonds yield
  8.6-9.5 %). `report_data` also reports it with the WACC for all years, with a tariff flat in nominal USD, and as
  an expected value with an 80 % chance of the extension (`finance.lcoe_expected`; otherwise the plant closes at 25).
- **Extension price**: `finance.extension_price` gives the year-1-indexed price the years after 25 must earn for the
  extension, valued as its own decision at `Fin.wacc_ext` (9.25 %), to break even, if years 1 to 25 earn the
  25-year LCOE.
- **Financing structures** (`report_data.structures()`; `Fin.refi_*`, `relever_*`, `early_refi_*`, `mra_years`):
  - S1: equity pays for the refurbishments.
  - S2: loans for 70 % of each year's refurbishments, and from year 23 of its one-off replacements, where the loan
    comes to USD 20 m or more in 2026 dollars (a spend of about USD 29 m) and can run at least five years, at 8.5 %
    over up to 10 years, maturing 2 years before the contract in force ends, with a 1.75 % fee and USD 0.75 m of
    costs. No maintenance reserve: it applies only while a sculpted loan after COD is outstanding (S3 and S4).
  - S3 (headline): also re-levered in year 23 with a loan of up to 10 years at 8.5%, sculpted so that contracted
    electricity cash flow (hydrogen left out) at the second contract's price covers all debt service 1.40 times;
    proceeds to equity. While it runs, a maintenance reserve is funded from cash flow over the 3 years before each
    event and released to pay it.
  - S4 (upside only): also the first loan refinanced at the end of year 5 into a loan to year 21 at 8 %, sculpted to
    1.35, with a 1.75 % fee and USD 1 m of costs, and no larger than the cash left after funding the reserve can
    serve (the reserve is never funded by shareholders); the tariff is raised where needed to keep the first loan
    covered 1.35 times until then, if the early loan is drawn at that tariff.

  The LCOE is the same under all four, since it is set on cash flow before debt. Only the tariff for a 14 % equity
  return changes, and little: at 14 % a dollar earned in year 30 is worth about 1.7 cents at financial close.
  Cover is measured on cash flow before reserve funding, with replacements paid from the reserve or a loan added
  back.
- **Re-sized designs**: `verify/life/reopt_one_year.py` sizes the diesel-backed and rock-cavern plants on 2009 for
  25, 35 and 50 years and prices each design over each life. A longer life lowers the optimiser's capacity costs by
  only 3 to 5 %, so the designs change little.
- **Not modelled**: the battery augmentation pause after a block replacement is kept at 5 years (the panel suggested
  2); electrolyser stacks are charged per MWh, not per operating hour with a calendar floor; no plant output is
  lost while a battery block campaign or a PV or LM6000 refurbishment is under way; no residual value at the end;
  Egypt's thin-capitalisation limit (interest deductible on debt up to twice equity, Law 151 of 2026) is not
  applied to the re-levering; dividends to foreign holders pay 10 % withholding tax, outside the
  14 % equity return; a payout as large as the re-levering needs a capital reduction or shareholder-loan
  repayments under Companies Law 159/1981; land for augmentation to year 50 (about 30 % more rows) must be secured
  at the start.

## Fuel prices: import parity, long run and late 2026

Every sale and purchase is priced at what the state pays for imported fuel, before the subsidy it then gives
consumers. Hydrogen is sold, and the turbine's diesel bought, at import-parity diesel (energy for energy:
1 kg = 3.343 L); power is compared with, and the IRR tables pay it, the cost of power from imported LNG (combined
cycle 93 USD/MWh, thermal fleet 120 at long-run prices). The subsidised levels, the regulated grid cost on gas at
4 USD/MMBtu (about 50 USD/MWh) and diesel at the pump price of EGP 20.50 (about 0.37 USD/L), sit in
`benchmark_subsidised` and are shown for reference only; `S_diesel_0.37*` and `L_diesel_turbine_pump_robust` show
what those prices would do. `report_data.import_parity` gives each main plant's equity and project IRR if paid
the LNG power cost at long-run and late-2026 import prices (hydrogen and diesel at the matching diesel price), the
state's yearly saving against the fleet, and the fuel imports it avoids (8.4 MMBtu of LNG per MWh, plus diesel
replaced by hydrogen sold, less diesel burned). `report_data.h2_sales` tabulates hydrogen made, burned and sold.

Surplus can also be sold as electricity at the fuel it saves: `G_diesel_x80_robust` and `G_cavern_x80_robust`
export up to 50 MW above the firm 100 MW in any hour at 80 USD/MWh, a combined cycle's 6.4 MMBtu of LNG at the
long-run import price (`export_start_h=0`, `export_end_h=24`), against about 43 USD a MWh of surplus earns as
hydrogen at 2.17 USD/kg before the electrolyser is paid for.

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
python verify/wind/xcheck.py ERA5_DIR GWA_DIR   # Benban and Ras Ghareb wind against ERA5 100 m and the Global Wind Atlas
python report_data.py && python make_report.py   # results/summary.json, results/RESULTS.md, report/index.html
```

A single-year design takes 10 s (PV + battery) to 5 minutes (tower cases); a robustly sized case takes 5 to 15
minutes. Results are written to `results/cases/<name>.json`. Each validation row carries a signature of the
design it was run on (`design_sig`); `report_data.py` ignores rows whose signature no longer matches the case, and
`run_study.py validate` re-runs them. A robustly sized case that is still short in some year is written with
`robust_ok: false` and flagged in the report tables.

`build_resource.py` and `build_nasa.py` rebuild the weather files in `data/` from raw PVGIS and NASA POWER
downloads (hosts `re.jrc.ec.europa.eu` and `power.larc.nasa.gov`). The wind cross-check reads ERA5 from
`archive-api.open-meteo.com` and the Global Wind Atlas from `globalwindatlas.info` (files served by
`gwa.cdn.nazkamapps.com`); the download URLs are in the script's docstring.

## Files

| File | Purpose |
|---|---|
| `params.py` | Assumptions (costs, efficiencies, finance terms, benchmark tariffs) |
| `solar_resource.py` | Weather loading, calibration, PV and CSP hourly profiles, turbine derate |
| `wind_resource.py` | Hourly wind-farm output per MW from NASA POWER wind, both sites |
| `optimize.py` | Capacity and dispatch linear programme (HiGHS interior point) |
| `finance.py` | Cash-flow model: LCOE, required tariff, IRR, DSCR, lender's case |
| `model.py` | Cost roll-up, `optimise()`, `simulate()`, `financials()` |
| `run_study.py` | Case definitions, robust sizing, batch runner, multi-year validation |
| `dispatch_extra.py` | Hourly dispatch and monthly turbine statistics for the report |
| `sweep.py` | Tariff against a fixed battery or wind size, everything else re-optimised |
| `build_wind.py`, `build_resource.py`, `build_nasa.py` | Rebuild the files in `data/` from raw downloads |
| `report_data.py`, `make_report.py`, `report_src/` | Build the report page and the results table |
| `data/` | Hourly weather, 2005 to 2023: PVGIS-SARAH3 and NASA POWER solar at both sites, NASA POWER wind |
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
| Wind | 1,100 USD/kW, 32 USD/kW-yr; Ras Ghareb net capacity factor 45 %, Benban 42 % | EBRD project summaries for Gulf of Suez farms approved 2023-26 (1,041-1,289 USD/kW; Shadwan, not yet approved, 802); developers' expected output 45-52 % near Ras Ghareb; Benban unvalidated | fetched from EBRD in December 2026 |
| Salt cavern | 30 USD per usable kg, 2 %/yr O&M, cushion gas 0.4 kg/kg | Large caverns 20-60 USD/kg; one cavern under 1,000 t 80-200; Gulf of Suez Miocene halite confirmed regionally, not at a plot | geology fetched (Wikipedia); costs recalled |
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
- Refurbishment costs, wear-out rates and timings for lives beyond 25 years are recalled, not quoted. Lives beyond
  25 years assume a second contract (and a third past 40) and renewed land, licence and grid rights; only the cost of
  arranging them is counted, and the price they pay (60 % of the first) is a judgement.
