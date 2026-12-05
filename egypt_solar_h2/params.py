"""Base-case assumptions for the Benban firm solar + hydrogen plant (USD, 2026-27 price level).

The basis and check status of each group of inputs is in README.md, "Sources and their status". Capex figures are overnight costs including EPC,
owner's and development costs but excluding interest during construction (the finance model adds IDC).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from finance import Fin

H2_LHV_KWH_PER_KG = 33.33
DIESEL_LHV_KWH_PER_L = 9.97          # 35.9 MJ/L (density 0.835 kg/L x 43.0 MJ/kg)


@dataclass
class Assumptions:
    # ---- duty ---------------------------------------------------------------------------------------
    firm_mw: float = 100.0               # flat baseload delivered at the grid connection, 8,760 h/yr
    peak_mw: float = 0.0                 # extra firm block during system-peak hours
    peak_start_h: int = 18               # local clock hour (inclusive)
    peak_end_h: int = 22                 # local clock hour (exclusive)
    peak_months: tuple = tuple(range(1, 13))
    max_unserved_frac: float = 0.0       # 0 = every hour of the design weather year is served
    # ---- power sold to the grid above the firm load, in the evening peak only ---------------------------
    export_mw_max: float = 0.0           # largest export connection the optimiser may build (0 = no exports)
    export_start_h: int = 18             # local clock hour (inclusive): the summer evening peak, 19:00-23:00 under
    export_end_h: int = 22               # Egyptian summer time, is 18:00-22:00 on the model's UTC+2 clock
    export_price_per_mwh: float | None = None   # year-1 USD/MWh, indexed like the tariff; None = paid the plant's own
                                                # tariff, so the LCOE is spread over every MWh sold
    export_lp_price: float = 0.0         # with export_price_per_mwh None: the tariff the optimiser credits exports at
                                         # (set by the run's fixed-point iteration, see run_study.run_case)
    grid_export_capex_per_kw: float = 60.0   # extra transformer, bay and line capacity for the export
    grid_export_fom_pct: float = 0.01
    # ---- use every MWh: no PV or wind curtailed ------------------------------------------------------------
    no_curtail: bool = False             # sizing: every MWh the PV and wind could make goes to load, battery,
                                         # electrolyser or export (strict); re-dispatch of a fixed design on another
                                         # weather year: curtailment allowed at a 1,000 USD/MWh penalty, so any
                                         # residual that no sink can take is reported rather than made infeasible

    # ---- PV (single-axis tracking, bifacial TOPCon) ---------------------------------------------------
    pv_capex_per_kwdc: float = 450.0     # all-in overnight, Egypt 2026 (EPC ~400 + owner's ~50)
    pv_dc_ac: float = 1.25
    pv_fom_per_kwac: float = 8.0         # USD/kWac-yr, insurance and asset management included
    pv_degradation: float = 0.005        # /yr, offset by adding modules (augmentation) so output stays flat
    pv_augment_cost_frac: float = 0.6    # cost of added DC capacity relative to initial all-in $/Wdc
    pv_inverter_repl_per_kwac: float = 25.0
    pv_inverter_repl_year: int = 14
    pv_max_mwac: float = 3000.0          # land / grid cap that keeps the LP bounded

    # ---- site and wind ---------------------------------------------------------------------------------
    site: str = "benban"                 # "benban" (Kom Ombo, Aswan) or "ras_ghareb" (Gulf of Suez coast: wind, rock salt)
    allow_wind: bool = False             # wind farm offered to the optimiser
    wind_capex_per_kw: float = 1100.0    # overnight, before financing costs: EBRD total project costs, financing included, of
                                         # the Gulf of Suez wind farms approved 2023-2026 (2.45 GW) run 1,041-1,289 USD/kW;
                                         # the 900 MW Shadwan farm, not yet approved, 802 (see README)
    wind_fom_per_kw: float = 32.0        # USD/kW-yr full-service O&M (recalled: 25-45); insurance is added on top
    wind_speed_scale: float | None = None    # multiplies hub-height wind speed; None = the site's calibrated value
    wind_source: str = "merra2"          # "merra2" (NASA POWER, calibrated) or "era5" (ERA5's own hourly shape, held to the
                                         # Ras Ghareb level; wind_speed_scale then multiplies that level)
    wind_specific_power: float | None = None # W per m2 of rotor; None = the site's turbine class
    wind_max_mw: float = 3000.0
    wind_site: str | None = None         # wind farm at another site than the PV (None = same site), e.g. Gulf of Suez wind
                                         # with Benban PV; the two then meet through the national grid
    wind_grid_charge_per_mwh: float = 0.0    # use-of-system charge on each MWh of wind carried from the other site
                                             # (assumed; year-1 USD, indexed with inflation)
    wind_grid_loss: float = 0.0          # transmission loss on wind from the other site, share of its output

    # ---- running past 25 years: replacements, life-extension packages and repowering (year-1 USD) ---------
    # A periodic replacement is made only if repl_min_left operating years follow it, a life-extension package only if
    # ext_min_left do, and a full repowering (new PV modules, new wind turbines) only if repower_min_left do: a repower
    # with less left loses most of its value, and running on with heavier maintenance is cheaper. Otherwise the part
    # runs to the end, repaired out of O&M. Refurbishments and repowering are capitalised; periodic replacements are
    # expensed, as in the 25-year model. Every event after capital_after_year carries owner's costs and contingency
    # and can be refinanced (Fin.refi_*). None of this changes a 25-year plant. Values set with a review panel from
    # recalled sources (web search was not available); the low-high ranges are in the README.
    repl_min_left: int = 5
    ext_min_left: int = 10
    repower_min_left: int = 15
    capital_after_year: int = 25
    refurb_owner_frac: float = 0.07      # engineering, OEM supervision, permits, testing, insurance during the works
    refurb_contingency: float = 0.10     # brownfield contingency (5 %) and customs and unrecoverable VAT on imports (5 %)
    grid_code_uplift: float = 0.10       # inverters and battery PCS bought after year 25 must meet the grid code then
    # PV: the modules run on to the end of life. Faster fade is made up by augmentation, failed modules are swapped
    # string by string at a rising rate, and trackers, cabling and transformers are renewed. A full repower is kept only
    # as a stress case (pv_repower=True: a serial defect, or an insurer's or safety demand)
    pv_repower: bool = False
    pv_repower_year: int = 30            # new modules on the old trackers, string cabling, MV transformers
    pv_repower_per_kwdc: float = 180.0   # 170 modules, removal, disposal, installation, adapters, cabling + 12/kWac transformers
    pv_swap_rates: tuple = ((26, 0.003), (31, 0.010), (41, 0.020))   # share of DC swapped a year (years 1-25 in O&M)
    pv_swap_per_kwdc: float = 160.0      # module 110-120, string re-cabling and connectors, labour, handling, disposal
    pv_swap_aug_credit: float = 0.5      # a new higher-power module on the same tracker space adds 0.5 kWdc per kWdc swapped
    pv_mv_trafo_year: int = 35           # inverter-station transformers and ring-main units, if 10 years follow
    pv_mv_trafo_per_kwac: float = 15.0
    pv_trafo_oil_per_kwac: float = 1.0   # oil regeneration in year 25, if 5 years follow
    pv_cable_year: int = 30              # DC string cable and connector campaign, if 10 years follow
    pv_cable_per_kwdc: float = 8.0
    pv_tracker2_year: int = 40           # second drive, motor and controller campaign, if 7 years follow
    pv_tracker2_per_kwdc: float = 10.0
    # real price of PV kit, and of wind turbines in a repowering, bought after year 25 (2026 = 1): falling yearly to a floor
    pv_real_decline: float = 0.01
    pv_real_floor: float = 0.75
    wind_real_decline: float = 0.005
    wind_real_floor: float = 0.85
    cod_year_offset: int = 2             # operating year 1 is about 2029: years since 2026 = operating year + this
    pv_tracker_refurb_per_kwdc: float = 15.0   # drives, motors, controllers, bearings, dampers, connectors
    pv_tracker_refurb_year: int = 25     # at the repowering instead when there is one
    pv_tracker_min_left: int = 7
    pv_structure_per_kwdc: float = 3.0   # piles and torque tubes at year 30 if 10 years follow: dry Aswan desert ...
    pv_structure_coast_per_kwdc: float = 20.0  # ... and the chloride-rich coastal soil of Ras Ghareb
    pv_degradation_26: float = 0.007     # module fade, made up by augmentation, years 26-35 (no repowering) ...
    pv_degradation_36: float = 0.009     # ... and from year 36; none after a repowering, which restores the DC margin
    # wind: life-extension packages up to 40 years, a repowering for 45-50
    wind_ext_year: int = 25              # assessment and certification, blades, bearings and gearbox on condition, converters
    wind_ext_short_per_kw: float = 40.0  # to run to year 30, or to bridge to a repowering in year 30
    wind_ext_long_per_kw: float = 75.0   # to run to year 35
    wind_ext2_year: int = 35
    wind_ext2_per_kw: float = 120.0      # a second package to run to year 40: 90 if the turbines pass, plus expected blades,
                                         # main bearings and gearboxes (50-70 % chance of certification at 35)
    wind_repower_year: int = 30
    wind_repower_frac: float = 0.75      # of greenfield, before owner's costs: turbines and towers, new foundations, collector
                                         # cables, dismantling, permits; substation, grid connection, roads, land reused
    wind_repower_gap: float = 0.25       # share of a year's wind energy lost while the repowering is staged over 12-18 months
    wind_gap_usd_mwh: float = 85.0       # half made up by the turbine on bought fuel (about 170 USD/MWh), half by spilled PV
    # wind output: fades 0.2 %/yr from year 1 and availability falls 1 point in years 21-30 and 2 points after, both
    # reset by a repowering. The optimiser does not see it; the lost energy is charged at the firm plant's cost of
    # making it up (shifted PV and turbine fuel)
    wind_fade: float = 0.002
    wind_avail_loss: tuple = ((21, 0.01), (31, 0.02))
    wind_fade_usd_mwh: float = 60.0
    # battery: DC blocks again in year 40 (cheaper), MV transformers in year 35. After year 25 blocks and PCS are
    # replaced only if bess_late_min_left years follow; otherwise the old blocks are kept, failed ones swapped and
    # augmentation raised to the end, and the PCS gets a fan and capacitor refresh
    bess_repl2_per_kwh: float = 50.0
    bess_augment_late_per_kwh_yr: float = 1.0  # after the first replacement, with cheaper cells
    bess_late_min_left: int = 8
    bess_augment_old_per_kwh_yr: float = 2.5   # old blocks kept past 20 years
    bess_pcs_refresh_per_kw: float = 5.0
    bess_trafo_year: int = 35
    bess_trafo_per_kw: float = 10.0
    # electrolyser: mechanical balance of plant and compressors in year 25, transformers in year 35
    ely_bop_refurb_year: int = 25
    ely_bop_refurb_frac: float = 0.17    # of electrolyser capex: separators, lye coolers and pumps, valves, dryers, cooling
                                         # (12 %), rectifier power electronics, controls, safety system, gas detection (5 %)
    h2_comp_refurb_frac: float = 0.60    # of compressor capex: rebuilt or replaced
    ely_trafo_year: int = 35
    ely_trafo_frac: float = 0.03         # rectifier and step-down transformers
    ely_controls_year: int = 40
    ely_controls_frac: float = 0.025     # controls and instruments again, if 5 years follow
    # fuel store, by kind: (year, share of store capex); valves and seals again in year 45 for steel tubes
    store_refurb_tubes: tuple = (30, 0.06)    # valves, instruments, coatings, fitness-for-service inspection (the
                                              # tubes see under 10 full cycles a year, so fatigue does not limit them)
    store_refurb_rock: tuple = (30, 0.08)     # liner inspection, shaft piping, valves, monitoring (5 %); draining and
                                              # refilling with hydrogen sales forgone, in summer when the turbine is idle (3 %)
    store_refurb_salt: tuple = (25, 0.20)     # well workover (4-8 M USD a well on a 20-30 M USD store), wellhead, safety
                                              # valve, sonar survey, dehydration unit
    store_refurb_diesel: tuple = (30, 0.15)   # tank floors and coatings, pumps, unloading
    store_tube_valves: tuple = (45, 0.03)
    # LM6000: life-extension package in year 30, step-up transformer in year 40
    gt_life_ext_year: int = 30
    gt_life_ext_frac: float = 0.14       # generator rewind, controls, enclosure and auxiliaries, fuel skid, step-up
                                         # transformer refurbished; the engine has run under 15,000 h by then. The 3-4 month
                                         # outage falls in summer, when the turbine hardly runs, so no stand-in unit
    gt_keepalive_frac: float = 0.04      # controls, protection and inspection instead, when 5-9 years follow year 30
    # common facilities (share of every component's capex): substation protection, SCADA, buildings; HV transformer
    bop_refurb_year: int = 30
    bop_refurb_frac: float = 0.015       # of MW-scaled capex (not battery energy or the fuel store)
    bop_controls_frac: float = 0.003     # protection, SCADA, telecoms and cyber refresh in year 30 when 5-9 years follow
    bop_refurb2_year: int = 40
    bop_refurb2_frac: float = 0.010
    grid_x_refurb_frac: float = 0.15     # export connection at bop_refurb_year
    csp_refurb_frac: float = 0.15        # CSP field drives, receiver, power-block overhaul at bop_refurb_year
    # arranging the extension: second contract, licence, grid connection agreement, ESIA update, lenders' due diligence,
    # spread over the three years before it is signed (Fin.ppa2_sign); again before a third contract (Fin.ppa3_sign)
    ext_dev_usd: float = 2.7e6
    ext_gridcode_frac: float = 0.005     # plant controller and reactive-power upgrade to the grid code then, of capex, year 26
    # fixed O&M ageing: extra share of fixed O&M from the given year on, by component
    fom_age_year: int = 26
    fom_age_uplift: float = 0.10         # common facilities, CSP, store, export connection
    fom_age_pv: tuple = ((26, 0.10), (31, 0.20), (41, 0.30))
    fom_age_pv_repowered: tuple = ((26, 0.10), (41, 0.20))
    fom_age_wind: tuple = ((26, 0.30), (31, 0.40), (36, 0.55))
    fom_age_wind_repowered: tuple = ((26, 0.30), (31, -0.15), (41, 0.0), (46, 0.15))
    fom_age_bess: tuple = ((26, 0.05),)
    fom_age_ely: tuple = ((26, 0.15),)
    fom_age_gt: tuple = ((26, 0.15),)

    # ---- CSP molten-salt tower (NREL SAM default cost set; non-Chinese projects have cost this or more) ----
    csp_heliostat_per_m2: float = 127.0  # installed heliostat field
    csp_site_per_m2: float = 16.0        # site improvement
    csp_rec_tower_per_kwt: float = 155.0 # tower + receiver per kWt of receiver design output
    csp_tes_per_kwht: float = 22.0       # two-tank molten salt, 290/574 C
    csp_pb_per_kwe: float = 1330.0       # steam cycle + BOP, dry cooled, per kWe gross
    csp_indirect: float = 0.209          # 7 % contingency x 13 % EPC and owner's cost
    csp_cost_mult: float = 1.0           # 0.58 reproduces Chinese domestic tower costs
    csp_fom_pct: float = 0.011           # of capex per year (= ~$66/kWe-yr on a SM 2.4 / 10 h plant)
    csp_vom_per_mwh: float = 3.5
    csp_pb_gross_eff: float = 0.412      # design-point gross cycle efficiency at 42 C ambient (dry cooling)
    csp_pb_eff_curve: tuple = ((25.0, 0.437), (32.5, 0.431), (37.5, 0.423), (42.5, 0.413), (47.5, 0.403))
    csp_net_to_gross: float = 0.91       # parasitics
    csp_yield_factor: float = 0.96       # plant availability, as in SAM's annual energy (0.86 = mature-plant record)
    pv_yield_factor: float = 1.0         # multiplier on modelled PV output (sensitivity to the solar resource)
    tes_loss_per_day: float = 0.0075
    heater_per_kw: float = 60.0          # electric molten-salt heater (PV -> TES), optional
    heater_eff: float = 0.98
    allow_heater: bool = False

    # ---- BESS (LFP, AC coupled) ------------------------------------------------------------------------
    bess_energy_per_kwh: float = 110.0   # EPC, usable AC kWh at beginning of life
    bess_power_per_kw: float = 150.0     # PCS, MV transformers, grid share
    bess_owner_adder: float = 0.10
    bess_rte: float = 0.86               # AC-AC incl. auxiliaries in hot climate, lifetime average
    bess_fom_pct: float = 0.012          # of capex per year: O&M, service agreement, insurance; excl. augmentation
    bess_augment_per_kwh_yr: float = 1.2 # keeps usable energy at nameplate (1.5 %/yr fade x ~$80/kWh)
    bess_repl_year: int = 20             # cells reach end of life (about 7,000 cycles): DC blocks replaced once
    bess_repl_per_kwh: float = 55.0      # year-1 dollars; augmentation stops after the replacement
    bess_pcs_repl_year: int = 15
    bess_pcs_repl_per_kw: float = 30.0
    bess_availability: float = 0.975     # share of battery blocks in service on average
    bess_min_hours: float = 2.0
    bess_max_hours: float = 12.0

    # ---- electrolysis, compression, storage ------------------------------------------------------------
    ely_kwh_per_kg: float = 49.0         # owner-specified system consumption (optimistic at AC plant level: 50-55)
    ely_capex_per_kw: float = 1500.0     # pressurised alkaline, Chinese supply installed abroad (low end of 1,500-2,400)
    ely_availability: float = 0.97
    ely_fom_pct: float = 0.02            # 30 USD/kW-yr
    ely_stack_life_h: float = 80000.0
    ely_stack_repl_frac: float = 0.16    # of installed capex per stack replacement (240 USD/kW)
    water_cost_per_kg_h2: float = 0.02   # 18 L raw water per kg at ~$1/m3
    h2_comp_kwh_per_kg: float = 1.4      # 16-30 bar -> 200-250 bar storage
    h2_comp_capex_per_kw_ely: float = 60.0   # reciprocating compressors, per kW of electrolyser input
    h2_loss_frac: float = 0.005          # compression / handling losses
    h2_store_per_kg: float = 830.0       # per USABLE kg: steel tubes at ~$600/kg gross, 72 % usable between 250 and 50 bar
    h2_store_fom_pct: float = 0.01
    h2_cushion_kg_per_kg: float = 0.0    # cushion gas bought once per usable kg of a cavern (salt: about 0.4), at the
                                         # hydrogen sale price; it stays in the cavern for the plant's life
    h2_reserve_hours: float = 0.0        # H2 inventory always held back = this many hours of full GT output

    # ---- LM6000 on 100 % hydrogen (SAC combustor, water injection, SPRINT, evaporative inlet cooling) ----------
    gt_unit_mw_iso: float = 50.0         # LM6000 PC SPRINT class, 50 Hz, ISO net
    gt_eff_lhv: float = 0.375            # dispatch-average net efficiency on H2 (39 % full load ISO; 40 % on gas)
    gt_capex_per_kw: float = 1515.0      # turnkey simple cycle incl. H2 fuel skid, demin plant, evap cooler, owner's
    gt_fom_per_kw: float = 20.0
    gt_vom_per_mwh: float = 9.0          # hot-section / overhaul reserve, demin water, start costs
    gt_derate_per_c: float = 0.007       # SPRINT machine: output loss per degC of compressor-inlet air above 15 degC
    gt_evap_cooling: bool = True         # inlet air cooled towards wet bulb: T_in = 0.45 T_amb + 3.3 (Aswan dry air)
    gt_inlet_chill_to: float | None = None
    gt_units: int | None = None          # None = let the LP size, then round to whole units
    gt_fuel_buy_diesel_per_l: float | None = None   # dual-fuel turbine: price of diesel it may buy (None = hydrogen only)
    gt_fuel_delivery_m3_per_day: float | None = None   # most diesel that road tankers can bring in a day (None = no limit);
                                                       # with a limit the optimiser sizes the tank to bridge long runs
    fuel_tank_separate: bool = False     # hybrid: bought diesel goes into its own tank (fuel_tank_t), hydrogen into the
                                         # hydrogen store; the turbine burns either. False: one store holds both
    diesel_tank_per_kg: float = 5.0      # USD per kg of hydrogen-equivalent tank capacity (about 1.50 USD per litre)
    diesel_tank_fom_pct: float = 0.01
    gt_fuel_buy_max_t_per_yr: float | None = None   # most diesel bought a year, tonnes of hydrogen-equivalent (None = no
                                         # cap): the hybrid's limit on imported fuel
    h2_sell_as_made: bool = False        # all hydrogen made is sold in the hour it is made (pipeline to a neighbour):
                                         # none is stored or burned; the turbine runs on bought fuel only

    # ---- common ----------------------------------------------------------------------------------------
    integration_adder: float = 0.03      # common facilities, plant controller, internal HV network, spares
    csp_constr_adder: float = 0.06       # a tower takes 36 months to build, not 24: extra interest and equity carry
    insurance_pct: float = 0.004         # of capex per year, on blocks whose O&M figure excludes insurance
    site_aux_frac: float = 0.01          # house load (transformer no-load losses, controls, standby) per MW of firm load
    land_levy: float = 0.02              # NREA usufruct: share of electricity revenue

    # ---- prices and benchmarks -----------------------------------------------------------------------
    # Hydrogen is sold at the energy-equivalent price of diesel, measured at the plant gate. Central case 0.65
    # USD/L: a long-run import-parity price at the port, before inland haulage (each 0.05 USD/L of haulage adds
    # about 0.26 USD/MWh to the diesel-backed plant). Late-2026 spot is about 1.00 USD/L, see spot_diesel_per_l.
    diesel_price_per_l: float = 0.65     # USD/L, see scenarios
    h2_sale_cap_t: float | None = None   # annual offtake cap; None = unlimited
    h2_sale_daily: bool = False          # sell under a daily contract: the same tonnage every day (sized by the optimiser)
    h2_sale_band: float = 0.0            # a day's sales may range within +/- this share of the contract
    h2_sale_flat: bool = False
    # a separate, firm use: hydrogen delivered to a freight train every day, at the plant gate. Sizing meets it in full
    # on every day of every sizing year; a re-dispatch that misses part of a day counts the shortfall like a missed
    # contract day (the robust sizing then adds that year). The plant's other sales stay as they are.
    h2_train_tpd: float = 0.0            # tonnes of hydrogen a day (0 = no train)
    h2_train_price_per_kg: float | None = None   # what the train pays; None = diesel energy parity, like other sales
    ely_pv_only: bool = False            # electrolyser fed by concurrent PV surplus only: no forecast needed to operate
    # "existing LCOE" ladder for firm power in Egypt, USD/MWh (see README.md; estimates, not quoted tariffs). Every
    # comparison, IRR and sale is priced at what the state pays for imported fuel, before any subsidy it then gives
    # consumers: power at the cost of LNG-fired generation, hydrogen and the turbine's diesel at import-parity diesel.
    benchmark_tariffs: dict = field(default_factory=lambda: {
        "CCGT on imported LNG": 93.0,
        "Thermal fleet at LNG parity": 120.0,
        "Diesel genset, import-parity diesel": 212.0,
    })
    # Subsidised levels, shown for reference only: regulated gas at 4 USD/MMBtu to power stations, diesel at the pump
    # price of EGP 20.50 (about 0.37 USD/L). The state pays the gap to import parity; no sale in the study is priced here.
    benchmark_subsidised: dict = field(default_factory=lambda: {
        "Grid cost of supply (subsidised gas)": 50.0,
        "Diesel genset, Egyptian pump price": 138.0,
    })
    # The ladder above is at long-run fuel prices: LNG 12.5 USD/MMBtu, import-parity diesel 0.65 USD/L (Brent near 70).
    # Build-up: combined cycle 6.4 MMBtu/MWh + 13 USD/MWh non-fuel; fleet 8.4 MMBtu/MWh + 15; diesel genset
    # 0.264 L/kWh (38 % efficiency) + 40.
    # Spot prices in late 2026 are far higher (FRED series DCOILBRENTEU, DDFUELUSGULF, PNGASJPUSDM, PNGASEUUSDM, read on
    # 4 December 2026): Brent 98.28 USD/bbl and US Gulf Coast diesel 3.737 USD/gal = 0.987 USD/L on 1 December 2026;
    # LNG in Asia 28.98 and gas in Europe 28.63 USD/MMBtu, October 2026 averages (17.2 and 15.1 in June 2026).
    spot_lng_per_mmbtu: float = 29.0
    spot_diesel_per_l: float = 1.00
    benchmark_tariffs_spot: dict = field(default_factory=lambda: {
        "CCGT on imported LNG": 29.0 * 6.4 + 13.0,                  # 199
        "Thermal fleet at LNG parity": 29.0 * 8.4 + 15.0,           # 259
        "Diesel genset, import-parity diesel": 1.00 / (DIESEL_LHV_KWH_PER_L * 0.38) * 1000.0 + 40.0,   # 304
    })

    # Everything is priced in today's money: the tariff and the hydrogen price both rise with inflation.
    fin: Fin = field(default_factory=lambda: Fin(
        target_equity_irr=0.14, gearing=0.70, debt_rate=0.075, debt_tenor=18, inflation=0.023, tariff_escalation=0.023,
        revenue_levy_nondeductible=0.0025,      # health-insurance contribution on revenue (deductible since Law 155 of 2026; kept non-deductible, about +0.1% on the tariff)
        receivable_days=45.0, commitment_fee=0.0075, dsra_months=6.0, dsra_lc_fee=0.0175, decommissioning_frac=0.02,
        loss_cf_years=5,                        # tax losses carried forward 5 years (Law 91/2005; PwC Egypt tax summary)
        # past 25 years: later contracts pay 60 % of the first contract's indexed price (range 35-90 %: a written-down
        # plant bargaining with the single buyer), and years 26-50 are discounted at the extension's own cost of capital,
        # 9.25 % (range 8.3-10.5 %: no DFI loans or guarantees, an ageing asset, Egypt's USD bonds yield 8.6-9.5 %)
        ppa2_share=0.60, wacc_late=0.0925, wacc_ext=0.0925))

    # ---- derived ---------------------------------------------------------------------------------------
    @property
    def h2_price_per_kg(self) -> float:
        """Diesel-energy-parity hydrogen price (LHV basis)."""
        return self.diesel_price_per_l * H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L

    @property
    def h2_train_price(self) -> float:
        """Plant-gate price of the train's hydrogen, USD/kg."""
        return self.h2_price_per_kg if self.h2_train_price_per_kg is None else self.h2_train_price_per_kg

    @property
    def gt_kg_h2_per_mwh(self) -> float:
        return 1000.0 / (H2_LHV_KWH_PER_KG * self.gt_eff_lhv)

    @property
    def export_price_lp(self) -> float:
        """Price at which the optimiser credits a MWh exported in the peak window (year-1 USD/MWh)."""
        if self.export_mw_max <= 0.0:
            return 0.0
        return self.export_lp_price if self.export_price_per_mwh is None else self.export_price_per_mwh

    def with_(self, **kw) -> "Assumptions":
        fin_kw = {k[4:]: v for k, v in kw.items() if k.startswith("fin_")}
        rest = {k: v for k, v in kw.items() if not k.startswith("fin_")}
        a = replace(self, **rest)
        if fin_kw:
            a = replace(a, fin=replace(self.fin, **fin_kw))
        return a


BASE = Assumptions()
