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
    wind_specific_power: float | None = None # W per m2 of rotor; None = the site's turbine class
    wind_max_mw: float = 3000.0
    wind_site: str | None = None         # wind farm at another site than the PV (None = same site), e.g. Gulf of Suez wind
                                         # with Benban PV; the two then meet through the national grid
    wind_grid_charge_per_mwh: float = 0.0    # use-of-system charge on each MWh of wind carried from the other site
                                             # (assumed; year-1 USD, indexed with inflation)
    wind_grid_loss: float = 0.0          # transmission loss on wind from the other site, share of its output

    # ---- running past 25 years: replacements and life-extension refurbishments (year-1 USD) -------------
    # A periodic replacement is made only if repl_min_left operating years follow it; a life-extension refurbishment
    # only if ext_min_left do. Otherwise the part runs to the end, repaired out of O&M. Refurbishments are
    # capitalised and refinanced (Fin.refi_*); periodic replacements stay expensed. None of this changes a 25-year
    # plant. Values set with a review panel, from recalled sources (web search was not available).
    repl_min_left: int = 5
    ext_min_left: int = 10
    capital_after_year: int = 25         # replacements after this year exist only because of the longer life:
                                         # capitalised and refinanced like the refurbishments
    pv_repower_year: int = 30            # modules, tracker drives and DC cabling replaced
    pv_repower_per_kwdc: float = 180.0
    wind_repower_year: int = 30          # new turbines and towers on reinforced foundations; roads, cables reused
    wind_repower_frac: float = 0.75      # of the wind farm's capital cost
    ely_bop_refurb_year: int = 25        # rectifiers, transformers, separators, pumps, controls, compressors
    ely_bop_refurb_frac: float = 0.30    # of electrolyser + compressor capital cost
    gt_life_ext_year: int = 30           # controls, generator rewind, enclosure and auxiliaries, fuel system
    gt_life_ext_frac: float = 0.30
    h2_store_refurb_year: int = 30       # valves, wellheads, re-certification, cavern well workover
    h2_store_refurb_frac: float = 0.15
    bop_refurb_year: int = 30            # substation transformers, switchgear, SCADA, buildings
    bop_refurb_frac: float = 0.015       # of every component's capital cost (half the 3% common-facilities allowance)
    grid_x_refurb_frac: float = 0.25     # export connection at bop_refurb_year
    csp_refurb_frac: float = 0.15        # CSP field drives, receiver, power-block overhaul at bop_refurb_year
    fom_age_year: int = 26               # fixed O&M rises by fom_age_uplift from this year on
    fom_age_uplift: float = 0.10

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
    ely_pv_only: bool = False            # electrolyser fed by concurrent PV surplus only: no forecast needed to operate
    # "existing LCOE" ladder for firm power in Egypt, USD/MWh (see README.md; estimates, not quoted tariffs)
    benchmark_tariffs: dict = field(default_factory=lambda: {
        "Grid cost of supply (subsidised gas)": 50.0,
        "CCGT on imported LNG": 93.0,
        "Thermal fleet at LNG parity": 120.0,
        "Diesel genset, Egyptian pump price": 138.0,
        "Diesel genset, import-parity diesel": 212.0,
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
        receivable_days=45.0, commitment_fee=0.0075, dsra_months=6.0, dsra_lc_fee=0.0175, decommissioning_frac=0.02))

    # ---- derived ---------------------------------------------------------------------------------------
    @property
    def h2_price_per_kg(self) -> float:
        """Diesel-energy-parity hydrogen price (LHV basis)."""
        return self.diesel_price_per_l * H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L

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
