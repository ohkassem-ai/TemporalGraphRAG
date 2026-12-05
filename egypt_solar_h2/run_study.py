"""Run the study: architectures, the recommended plant, sensitivities and multi-year validation.

Each case is one sizing LP on the stress weather year (2009, the hardest of 2005-2023); results are written to
results/cases/<name>.json as they finish. Validation re-dispatches fixed designs on every weather year.

    python run_study.py core | sens | validate | all      [--workers N]
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

import model as M
from params import BASE

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results", "cases")
DESIGN_YEAR = 2009
YEARS = list(range(2005, 2024))
ARCH_FULL = "CSP tower + PV + battery + H2 turbine"
ARCH_PBH = "PV + battery + H2 turbine"
ARCH_PB = "PV + battery (no H2)"

# The reference plant: PV + battery + electrolyser + one hydrogen LM6000 with 8 h of fuel always in reserve.
REC = dict(gt_units=1, h2_reserve_hours=8.0)
# single-year designs whose behaviour over the whole record is reported
VALIDATE = ("B_pv_battery_2009", "C_pv_battery_h2_free_2009", "F_recommended_2009")
# independent weather series (NASA POWER: deeper dust days); the reserve may be used here
VALIDATE_NASA = ("F_recommended", "B_pv_battery", "C_pv_battery_h2_free", "L_dual_fuel_robust", "L_lean_cavern_robust",
                 "L_diesel_turbine_robust", "W_bb_cavern_robust", "W_bb_diesel_robust", "W_bb_pv_battery_robust",
                 "W_rg_salt_robust", "W_rg_salt_no_sales_robust")


def cases() -> dict:
    """robust=True: sized on a growing set of weather years until the plant holds the load in all of 2005-2023
    with its reserve untouched. Other cases are sized on the 2009 design year only and are compared with the
    2009-only twin of the reference plant."""
    c = {}
    R = dict(robust=True)
    # ---- architectures (hydrogen at the central gate price) --------------------------------------------------
    c["A_pv_h2_no_battery"] = dict(arch="PV + H2 turbine (no battery)")
    c["B_pv_battery"] = dict(arch=ARCH_PB, **R)
    c["B_pv_battery_2009"] = dict(arch=ARCH_PB)
    c["C_pv_battery_h2_free"] = dict(arch=ARCH_PBH, **R)
    c["C_pv_battery_h2_free_2009"] = dict(arch=ARCH_PBH)
    c["D_csp_h2"] = dict(arch="CSP tower + H2 turbine")
    c["E_full_hybrid_free"] = dict(arch=ARCH_FULL)
    c["F_recommended"] = dict(arch=ARCH_PBH, over=REC, hourly=True, **R)
    c["F_recommended_2009"] = dict(arch=ARCH_PBH, over=REC)
    c["F_two_turbines"] = dict(arch=ARCH_PBH, over=dict(gt_units=2, h2_reserve_hours=8.0), **R)
    c["F_peak_block"] = dict(arch=ARCH_PBH, over=dict(**REC, peak_mw=40.0), **R)
    c["F_no_h2_sales"] = dict(arch=ARCH_PBH, over=dict(**REC, h2_sale_cap_t=0.0), hourly=True, **R)
    # operating rules that need no weather forecast: the electrolyser takes concurrent PV surplus only
    c["F_pv_only_electrolysis"] = dict(arch=ARCH_PBH, over=dict(**REC, ely_pv_only=True))
    # the hydrogen buyer takes a constant flow all year instead of whatever is produced
    c["F_flat_h2_offtake"] = dict(arch=ARCH_PBH, over=dict(**REC, h2_sale_flat=True))
    # CSP variants in the full hybrid
    # one real tower: 110 MWe-gross steam turbine, solar multiple 2.4, 10 h of salt storage (SAM reference plant)
    pb = 110.0 / BASE.csp_pb_gross_eff
    one_tower = dict(pb_mwt=pb, csp_field_mwt=2.4 * pb, tes_mwht=10.0 * pb)
    c["E_one_tower_forced"] = dict(arch=ARCH_FULL, over=REC, lower=one_tower)
    c["E_csp_china_cost"] = dict(arch=ARCH_FULL, over=dict(**REC, csp_cost_mult=0.58))
    c["E_csp_china_cost_heater"] = dict(arch=ARCH_FULL, over=dict(**REC, csp_cost_mult=0.58, allow_heater=True))
    # tower cost at which CSP starts to displace PV + battery
    for m in (0.45, 0.35):
        c[f"E_csp_cost_x{m:.2f}"] = dict(arch=ARCH_FULL, over=dict(**REC, csp_cost_mult=m))
    # tower hardware as the poor-weather reserve instead of the hydrogen loop: salt store, steam turbine, electric
    # heater fed by PV surplus, no hydrogen at all
    c["X_tower_reserve_china"] = dict(arch=ARCH_FULL, over=dict(csp_cost_mult=0.58, h2_sale_cap_t=0.0, gt_units=0,
                                                                allow_heater=True))
    c["X_tower_reserve_sam"] = dict(arch=ARCH_FULL, over=dict(h2_sale_cap_t=0.0, gt_units=0, allow_heater=True))
    # ---- hydrogen price scenarios (diesel-equivalent price at the plant gate) -----------------------------------
    for d in (0.37, 0.80, 1.00):         # Egyptian pump price; delivered price with no delivery cost; high-price world
        c[f"S_diesel_{d:.2f}"] = dict(arch=ARCH_PBH, over={**REC, "diesel_price_per_l": d}, **R)
        c[f"S_diesel_{d:.2f}_free"] = dict(arch=ARCH_PBH, over=dict(diesel_price_per_l=d), **R)
    # a buyer who takes at most 5,000 t a year at the higher price
    c["S_diesel_0.80_cap5kt"] = dict(arch=ARCH_PBH, over={**REC, "diesel_price_per_l": 0.80, "h2_sale_cap_t": 5000.0}, **R)
    # ---- sensitivities around the reference plant (2009 designs, compared with F_recommended_2009) -----------
    s = {}
    s["S_bess_low"] = dict(bess_energy_per_kwh=85.0, bess_power_per_kw=80.0, bess_owner_adder=0.06)
    s["S_bess_high"] = dict(bess_energy_per_kwh=140.0, bess_power_per_kw=230.0, bess_owner_adder=0.15)
    s["S_pv_low"] = dict(pv_capex_per_kwdc=380.0)
    s["S_pv_high"] = dict(pv_capex_per_kwdc=560.0)
    s["S_pv_yield_m4"] = dict(pv_yield_factor=0.96)      # yield at the NASA POWER level
    s["S_pv_yield_m8"] = dict(pv_yield_factor=0.92)      # yield at the low end of published Benban figures
    s["S_ely_low"] = dict(ely_capex_per_kw=1000.0, ely_fom_pct=0.03, ely_stack_repl_frac=0.24)      # same O&M in USD
    s["S_ely_high"] = dict(ely_capex_per_kw=2000.0, ely_fom_pct=0.015, ely_stack_repl_frac=0.12)
    s["S_ely_53p5"] = dict(ely_kwh_per_kg=53.5)
    s["S_equity_11"] = dict(fin_target_equity_irr=0.11)
    s["S_equity_17"] = dict(fin_target_equity_irr=0.17)
    s["S_debt_6"] = dict(fin_debt_rate=0.06)
    s["S_debt_9"] = dict(fin_debt_rate=0.09)
    s["S_gt_combined_cycle"] = dict(gt_eff_lhv=0.50, gt_capex_per_kw=2500.0, gt_unit_mw_iso=65.0)
    s["S_store_high"] = dict(h2_store_per_kg=1200.0)
    s["S_reserve_24h"] = dict(h2_reserve_hours=24.0)
    s["S_gearing_50"] = dict(fin_gearing=0.50)
    s["S_gearing_60"] = dict(fin_gearing=0.60)
    s["S_gearing_80"] = dict(fin_gearing=0.80)
    s["S_h2_price_flat"] = dict(fin_h2_escalation=0.0)   # hydrogen price does not rise with inflation
    for k, v in s.items():
        c[k] = dict(arch=ARCH_PBH, over={**REC, **v})
    # ---- cheaper ways to hold the rare-event fuel -------------------------------------------------------------
    c["L_lean_cavern_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 100.0}, **R)
    c["L_lean_300_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 300.0}, **R)
    c["L_lean_500_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 500.0}, **R)
    c["L_lean_cavern_no_sales_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 100.0, "h2_sale_cap_t": 0.0}, **R)
    # surplus solar to hydrogen to the turbine and nowhere else, with buried-pipe storage
    c["L_lean_500_no_sales_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 500.0, "h2_sale_cap_t": 0.0}, **R)
    # Proxy for a dual-fuel LM6000 with a diesel tank: holding the rare-event fuel costs next to nothing. Hydrogen is
    # priced at diesel energy parity, so burning bought diesel costs the same per MWh as burning hydrogen that
    # could have been sold; the turbine's fuel use is then the diesel the plant would buy.
    c["L_dual_fuel_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 5.0}, **R)
    # The same machine with no hydrogen anywhere: PV + battery + an LM6000 on bought diesel (import-parity price).
    # Sales from the fuel tank are switched off so that bought fuel can only be burned.
    # Diesel arrives by road tanker, at most 100 m3 a day (three tankers), so the optimiser sizes the tank (5 USD per
    # kg of hydrogen-equivalent, about 1.50 USD per litre, plus its first fill) to carry long runs; 8 hours of
    # fuel stay untouched as reserve.
    DSL = {"h2_store_per_kg": 5.0, "gt_fuel_delivery_m3_per_day": 100.0, "h2_sale_cap_t": 0.0}
    c["L_diesel_turbine_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={
        **REC, **DSL, "gt_fuel_buy_diesel_per_l": 0.65}, **R)
    c["L_diesel_two_turbines_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={
        "gt_units": 2, "h2_reserve_hours": 8.0, **DSL, "gt_fuel_buy_diesel_per_l": 0.65}, **R)
    # the one-turbine diesel plant with a contracted 40 MW block on top, 18:00 to 22:00 every day
    c["L_diesel_peak_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={
        **REC, **DSL, "gt_fuel_buy_diesel_per_l": 0.65, "peak_mw": 40.0}, **R)
    # the same single machine buying diesel at the Egyptian pump price
    c["L_diesel_turbine_pump_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={
        **REC, **DSL, "gt_fuel_buy_diesel_per_l": 0.37}, **R)
    # ---- the same plants at late-2026 spot fuel prices: diesel about 1.00 USD/L, hydrogen 3.34 USD/kg -----------
    c["L_diesel_turbine_d100_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={
        **REC, **DSL, "gt_fuel_buy_diesel_per_l": 1.00}, **R)
    c["L_dual_fuel_d100_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 5.0, "diesel_price_per_l": 1.00}, **R)
    c["L_lean_cavern_d100_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 100.0, "diesel_price_per_l": 1.00}, **R)
    c["L_dual_fuel_no_sales_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 5.0, "h2_sale_cap_t": 0.0}, **R)
    # ---- the diesel-backed plant with the optimiser free to add an electrolyser on its surplus ------------------
    # The turbine may burn bought diesel or the plant's own hydrogen, and hydrogen may be sold at the gate. The single
    # fuel store stands for the diesel tank: at energy parity, hydrogen sold as it is made and diesel bought when
    # needed cost the same as burning the plant's own hydrogen, so no hydrogen store is costed here.
    HYB = {"h2_store_per_kg": 5.0, "gt_fuel_delivery_m3_per_day": 100.0}
    c["L_diesel_h2_free_robust"] = dict(arch=ARCH_PBH, over={**REC, **HYB, "gt_fuel_buy_diesel_per_l": 0.65}, **R)
    c["L_diesel_h2_free_d100_robust"] = dict(arch=ARCH_PBH, over={
        **REC, **HYB, "gt_fuel_buy_diesel_per_l": 1.00, "diesel_price_per_l": 1.00}, **R)
    # ---- wind, and a salt cavern for the hydrogen ---------------------------------------------------------------
    # Ras Ghareb, on the Gulf of Suez coast: the wind farms of the Gulf of Suez are there, and the Miocene rock salt of
    # the Gulf of Suez rift is the nearest geology in which a hydrogen cavern can be leached. Salt cavern: 30 USD per
    # usable kg installed (leaching, wells, brine line, surface plant; 15-60 by size), 2 % a year O&M, and 0.4 kg of
    # cushion gas per usable kg bought once at the hydrogen price.
    RG = {"site": "ras_ghareb", "allow_wind": True}
    SALT = {"h2_store_per_kg": 30.0, "h2_store_fom_pct": 0.02, "h2_cushion_kg_per_kg": 0.4}
    c["W_rg_salt_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT}, hourly=True, **R)
    c["W_rg_salt_no_sales_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, "h2_sale_cap_t": 0.0}, hourly=True, **R)
    c["W_rg_salt_no_wind_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, "allow_wind": False}, **R)
    c["W_rg_salt_wind_only_robust"] = dict(arch=ARCH_PBH, fixed=dict(pv_mwac=0.0), over={**REC, **RG, **SALT}, **R)
    c["W_rg_salt_d100_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, "diesel_price_per_l": 1.00}, **R)
    c["W_rg_diesel_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={
        **REC, **RG, **DSL, "gt_fuel_buy_diesel_per_l": 0.65}, **R)
    c["W_rg_pv_battery_robust"] = dict(arch=ARCH_PB, over=dict(RG), **R)
    c["W_rg_free_robust"] = dict(arch=ARCH_PBH, over={**RG, **SALT}, **R)          # turbine, store and sales all optional
    # Benban with wind: the reanalysis shows a night-time wind that complements PV; no salt there, so a lined rock
    # cavern (100 USD/kg) or diesel holds the turbine's fuel.
    BB = {"site": "benban", "allow_wind": True}
    c["W_bb_cavern_robust"] = dict(arch=ARCH_PBH, over={**REC, **BB, "h2_store_per_kg": 100.0}, hourly=True, **R)
    c["W_bb_cavern_no_sales_robust"] = dict(arch=ARCH_PBH, over={**REC, **BB, "h2_store_per_kg": 100.0, "h2_sale_cap_t": 0.0}, **R)
    c["W_bb_diesel_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={
        **REC, **BB, **DSL, "gt_fuel_buy_diesel_per_l": 0.65}, **R)
    c["W_bb_steel_robust"] = dict(arch=ARCH_PBH, over={**REC, **BB}, **R)          # steel tubes, as the base hydrogen plant
    c["W_bb_pv_battery_robust"] = dict(arch=ARCH_PB, over=dict(BB), max_years=6, **R)    # four sizing years left 2018 short
    # the wind resource at Benban: ERA5 level and MERRA-2 level; at Ras Ghareb a 9.5 m/s site; a small salt cavern
    c["W_bb_cavern_w078_robust"] = dict(arch=ARCH_PBH, over={**REC, **BB, "h2_store_per_kg": 100.0, "wind_speed_scale": 0.78}, **R)
    c["W_bb_cavern_w100_robust"] = dict(arch=ARCH_PBH, over={**REC, **BB, "h2_store_per_kg": 100.0, "wind_speed_scale": 1.00}, **R)
    c["W_rg_salt_w115_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, "wind_speed_scale": 1.15}, **R)
    # 0.70: the Global Wind Atlas puts Benban's 100 m wind at 0.675 of Ras Ghareb's; with Ras Ghareb held at the level
    # its farms deliver, Benban comes out at 0.70 of MERRA-2 (verify/wind/xcheck.py)
    c["W_bb_cavern_w070_robust"] = dict(arch=ARCH_PBH, over={**REC, **BB, "h2_store_per_kg": 100.0, "wind_speed_scale": 0.70}, **R)
    c["W_rg_salt_60_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, "h2_store_per_kg": 60.0}, **R)
    # The plant wants only a few hundred tonnes of storage, and one small cavern costs 80-200 USD per usable kg because
    # its wells, leaching plant and brine line are a fixed cost: priced at 100, like the lined rock cavern at Benban.
    # And a full-size cavern (2,500 t usable, the size of the Clemens Dome cavern in Texas) at 30 USD/kg, to see
    # what the plant does with seasonal storage once it has it.
    c["W_rg_salt_100_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, "h2_store_per_kg": 100.0}, max_years=6,
                                     hourly=True, **R)
    c["W_rg_salt_big_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT}, lower=dict(h2_store_t=2500.0), hourly=True, **R)
    # ---- hydrogen sold under a daily contract: the same tonnage every day of every weather year -----------------
    # The optimiser sizes the contract with the plant; the store carries hydrogen from the months it is made to the
    # months it is short, and what the store cannot hold is either not made or burned in the LM6000 in place of
    # battery output. A day the plant cannot deliver counts as a failure in the robust sizing, like a short hour.
    # Left free, the optimiser may choose a contract of zero (all hydrogen to the turbine); the cases with a contract
    # fixed at a level show what holding it costs, and sweep.py over h2_sale_tpd gives the whole curve.
    DAILY = {"h2_sale_daily": True}
    c["W_rg_salt_daily_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, **DAILY}, **R)
    c["W_rg_salt_daily5_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, **DAILY}, fixed=dict(h2_sale_tpd=5.0),
                                        hourly=True, **R)
    c["W_rg_salt_daily_d100_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, **DAILY, "diesel_price_per_l": 1.00}, **R)
    c["W_bb_cavern_daily_robust"] = dict(arch=ARCH_PBH, over={**REC, **BB, "h2_store_per_kg": 100.0, **DAILY}, hourly=True, **R)
    c["W_bb_cavern_daily10_robust"] = dict(arch=ARCH_PBH, over={**REC, **BB, "h2_store_per_kg": 100.0, **DAILY},
                                           fixed=dict(h2_sale_tpd=10.0), hourly=True, **R)
    c["L_lean_cavern_daily_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 100.0, **DAILY}, **R)
    # ---- surplus sold to the grid instead of to an electrolyser ---------------------------------------------
    # Proxy: an "electrolyser" that is only a grid connection (60 USD/kW, no losses) whose product is worth
    # 20 USD/MWh flat in nominal terms, the level of recent Egyptian PV tariffs. No hydrogen, no turbine.
    c["X_surplus_export_20"] = dict(arch=ARCH_PBH, over=dict(
        gt_units=0, ely_capex_per_kw=60.0, h2_comp_capex_per_kw_ely=0.0, ely_fom_pct=0.01, ely_stack_repl_frac=0.0,
        water_cost_per_kg_h2=0.0, h2_comp_kwh_per_kg=0.0, h2_loss_frac=0.0, ely_availability=1.0,
        diesel_price_per_l=0.2931 * 0.98, fin_h2_escalation=0.0), **R)     # 0.98: the 2 % levy on electricity revenue
    # ---- CSP + hydrogen turbine when 5 % of the energy may be missed (fair test of the tower without the 100 % rule)
    c["D_csp_h2_95pct"] = dict(arch="CSP tower + H2 turbine", over=dict(max_unserved_frac=0.05))
    c["B_pv_battery_95pct"] = dict(arch=ARCH_PB, over=dict(max_unserved_frac=0.05))
    # ---- value of firmness: share of the year's energy that may be left to the grid (2009 designs) -----------
    for f in (0.001, 0.005, 0.01, 0.03, 0.05):
        c[f"R_pv_battery_unserved_{f:.3f}"] = dict(arch=ARCH_PB, over=dict(max_unserved_frac=f))
    for f in (0.001, 0.005, 0.01, 0.03, 0.05):
        c[f"R_h2_unserved_{f:.3f}"] = dict(arch=ARCH_PBH, over=dict(max_unserved_frac=f))
    # ---- power sold to the grid above the 100 MW in the evening peak (18:00-22:00), from any source -------------
    # "own": exports are paid the plant's own tariff, so the LCOE is spread over every MWh sold; the optimiser
    # credits them at the tariff it lands on (fixed-point loop in run_case, started at the plant's present tariff).
    # "pNNN": exports earn a fixed peak price: 120 = the thermal fleet at long-run LNG parity (the report's
    # benchmark), 200 = above the LM6000's fuel cost on diesel or hydrogen at diesel parity (about 183 incl. VOM),
    # 260 = the thermal fleet at late-2026 spot LNG.
    # The export connection may be up to 50 MW, the LM6000's rating, so the plant delivers up to 150 MW at the peak;
    # the "_x100" cases allow 100 MW.
    XP = {"export_mw_max": 50.0}
    DSL1 = {**REC, **DSL, "gt_fuel_buy_diesel_per_l": 0.65}
    CAV1 = {**REC, "h2_store_per_kg": 100.0}
    c["P_diesel_own_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, **XP}, export_guess=82.6, hourly=True, **R)
    c["P_cavern_own_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **XP}, export_guess=92.6, hourly=True, **R)
    c["P_cavern_ns_own_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "h2_sale_cap_t": 0.0, **XP}, export_guess=94.8, **R)
    c["P_bbw_diesel_own_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, **BB, **XP}, export_guess=76.5, **R)
    c["P_bbw_cavern_own_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **BB, **XP}, export_guess=86.2, **R)
    c["P_rg_salt_own_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, **XP}, export_guess=93.6, **R)
    c["P_diesel_own_x100_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, "export_mw_max": 100.0},
                                         export_guess=80.0, **R)
    c["P_cavern_own_x100_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "export_mw_max": 100.0}, export_guess=90.0, **R)
    # ---- wind and solar combined for the hydrogen plant ---------------------------------------------------------
    # Split site: PV, battery, electrolyser, rock cavern and LM6000 at Benban; the wind farm on the Gulf of Suez near
    # Ras Ghareb, where wind is measured and farms are being built; the two meet through the national grid, paying an
    # assumed use-of-system charge of USD 5 per MWh of wind and losing 3% of it on the way.
    SPLIT = {"site": "benban", "allow_wind": True, "wind_site": "ras_ghareb", "wind_grid_charge_per_mwh": 5.0,
             "wind_grid_loss": 0.03}
    c["W_split_cavern_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **SPLIT}, hourly=True, **R)
    c["W_split_diesel_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, **SPLIT}, max_years=6,
                                      hourly=True, **R)
    # the diesel twin of the Benban plant at the central wind level
    c["W_bb_diesel_w078_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, **BB, "wind_speed_scale": 0.78}, **R)
    # ================= the clean case matrix (basis CB1) ==================================================
    # Benban wind at its central level, 0.78 of MERRA-2 (verify/wind/xcheck.py): set explicitly in every case
    BB78 = {**BB, "wind_speed_scale": 0.78}
    # ASM: the diesel-backed plant with an electrolyser whose hydrogen is sold in the hour it is made; its tank holds
    # diesel only. Differs from L_diesel_turbine_robust only by the electrolyser the optimiser may add.
    ASM = {**REC, "h2_store_per_kg": 5.0, "gt_fuel_delivery_m3_per_day": 100.0, "gt_fuel_buy_diesel_per_l": 0.65,
           "h2_sell_as_made": True}
    # HYBRID: hydrogen first: the plant's own hydrogen in a rock cavern does the turbine's routine duty; bought diesel in a
    # separate tank is capped at a yearly tonnage (hydrogen-equivalent; the diesel plant burns about 1,285 t a year)
    HYBRID = {**REC, "h2_store_per_kg": 100.0, "fuel_tank_separate": True, "diesel_tank_per_kg": 5.0,
           "gt_fuel_buy_diesel_per_l": 0.65, "gt_fuel_delivery_m3_per_day": 100.0, "gt_fuel_buy_max_t_per_yr": 320.0}
    D100 = {"diesel_price_per_l": 1.00}                      # hydrogen sold at late-2026 diesel parity (3.34 USD/kg)
    D100B = {"diesel_price_per_l": 1.00, "gt_fuel_buy_diesel_per_l": 1.00}   # ... and diesel bought at 1.00
    M6 = dict(max_years=6)
    # priority 1
    c["L_diesel_h2asmade_robust"] = dict(arch=ARCH_PBH, over=ASM, hourly=True, **R)
    c["L_diesel_h2asmade_e20_robust"] = dict(arch=ARCH_PBH, over=ASM, fixed=dict(ely_mw=20.0), hourly=True, **R)
    c["L_diesel_h2asmade_d100_robust"] = dict(arch=ARCH_PBH, over={**ASM, **D100B}, hourly=True, **R)
    c["L_hybrid_cap320_robust"] = dict(arch=ARCH_PBH, over=HYBRID, hourly=True, **M6, **R)
    # priority 2
    c["W_split_cavern_no_sales_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **SPLIT, "h2_sale_cap_t": 0.0}, **M6, **R)
    c["W_bb_cavern_w078_no_sales_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **BB78, "h2_sale_cap_t": 0.0}, **M6, **R)
    c["W_split_h2asmade_robust"] = dict(arch=ARCH_PBH, over={**ASM, **SPLIT}, hourly=True, **M6, **R)
    c["L_hybrid_cap130_robust"] = dict(arch=ARCH_PBH, over={**HYBRID, "gt_fuel_buy_max_t_per_yr": 130.0}, **M6, **R)
    c["L_hybrid_cap320_pipe_robust"] = dict(arch=ARCH_PBH, over={**HYBRID, "h2_store_per_kg": 500.0}, **M6, **R)
    c["L_hybrid_cap320_d100_robust"] = dict(arch=ARCH_PBH, over={**HYBRID, **D100B}, **M6, **R)
    c["L_lean_cavern_d120_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "diesel_price_per_l": 1.20}, **R)
    c["W_split_cavern_d100_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **SPLIT, **D100}, **M6, **R)
    c["L_lean_cavern_e535_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "ely_kwh_per_kg": 53.5}, **R)
    c["L_diesel_h2asmade_e20_e535_robust"] = dict(arch=ARCH_PBH, over={**ASM, "ely_kwh_per_kg": 53.5},
                                                  fixed=dict(ely_mw=20.0), **R)
    c["L_diesel_turbine_pv95_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, "pv_yield_factor": 0.95}, **R)
    c["L_lean_cavern_pv95_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "pv_yield_factor": 0.95}, **R)
    XC = {"export_mw_max": 50.0, "export_start_h": 0, "export_end_h": 24, "export_price_per_mwh": 25.0}
    c["G_diesel_x25_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, **XC}, **R)
    c["G_cavern_x25_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **XC}, **R)
    # priority 3
    c["W_bb_diesel_w070_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, **BB, "wind_speed_scale": 0.70},
                                        **M6, **R)
    c["W_bb_cavern_w078_d100_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **BB78, **D100}, **M6, **R)
    c["L_lean_cavern_h400_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "diesel_price_per_l": 1.1965}, **R)  # 4.0 USD/kg
    c["L_lean_cavern_band5_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "h2_sale_daily": True, "h2_sale_band": 0.5},
                                           fixed=dict(h2_sale_tpd=5.0), **M6, **R)
    c["L_lean_cavern_s200_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "h2_store_per_kg": 200.0}, **R)
    # solar + Benban wind + hydrogen sold as made, on the diesel-backed plant (wind at the central 0.78)
    c["W_bb_h2asmade_w078_robust"] = dict(arch=ARCH_PBH, over={**ASM, **BB78}, **M6, **R)
    c["W_bb_h2asmade_e20_w078_robust"] = dict(arch=ARCH_PBH, over={**ASM, **BB78}, fixed=dict(ely_mw=20.0), hourly=True,
                                              **M6, **R)
    # co-located solar + wind (PV and wind farm on one site): the Benban and Ras Ghareb rows of the plant matrix,
    # matching the Benban PV-only plants (diesel-backed, + 20 MW as-made electrolyser, hybrid, all-hydrogen)
    RGSALT = {"h2_store_fom_pct": 0.02, "h2_cushion_kg_per_kg": 0.4}       # salt cavern O&M and cushion gas (SALT)
    c["W_rg_h2asmade_e20_robust"] = dict(arch=ARCH_PBH, over={**ASM, **RG}, fixed=dict(ely_mw=20.0), hourly=True, **M6, **R)
    c["W_rg_h2asmade_robust"] = dict(arch=ARCH_PBH, over={**ASM, **RG}, **M6, **R)
    c["W_bb_hybrid_cap320_w078_robust"] = dict(arch=ARCH_PBH, over={**HYBRID, **BB78}, hourly=True, **M6, **R)
    c["W_rg_hybrid_cap320_robust"] = dict(arch=ARCH_PBH, over={**HYBRID, **RG, **RGSALT}, hourly=True, **M6, **R)
    # ---- use every MWh: no PV or wind curtailed --------------------------------------------------------------
    # Each base plant keeps its PV and wind (the generation the study already sized); the optimiser may enlarge the
    # battery, electrolyser, hydrogen store and an export connection, and must put every MWh the PV and wind could
    # make to use: firm load, storage, hydrogen sold at diesel parity, or the grid at 80 USD/MWh in any hour (a
    # combined cycle's gas at the long-run LNG import price; the unsubsidised value of energy that is not firm).
    # "_h2": hydrogen is the only outlet; "_gx": grid and hydrogen, the optimiser takes the more profitable;
    # "_best": the same outlets with curtailment allowed, to show what forcing full use costs or gains.
    FU = {"no_curtail": True}
    GXA = {"export_mw_max": 400.0, "export_start_h": 0, "export_end_h": 24, "export_price_per_mwh": 80.0}

    def gen(name):                     # the base plant's PV and wind, read from its stored result
        p = os.path.join(OUT, name + ".json")
        if not os.path.exists(p):
            return None
        d = json.load(open(p))["design"]
        return dict(pv_mwac=float(d["pv_mwac"]), wind_mw=float(d.get("wind_mw", 0.0)))

    for tag, base, over, extra in (
            ("diesel", "L_diesel_turbine_robust", ASM, dict(hourly=True)),
            ("hybrid", "L_hybrid_cap320_robust", HYBRID, {}),
            ("bb_diesel", "W_bb_diesel_w078_robust", {**ASM, **BB78}, dict(hourly=True)),
            ("bb_cavern", "W_bb_cavern_w078_robust", {**CAV1, **BB78}, {}),
            ("rg_diesel", "W_rg_diesel_robust", {**ASM, **RG}, {})):
        g = gen(base)
        if g is None:
            continue
        if tag != "rg_diesel":
            c[f"U_{tag}_h2_robust"] = dict(arch=ARCH_PBH, over={**over, **FU}, fixed=dict(g), **M6, **R)
        c[f"U_{tag}_gx_robust"] = dict(arch=ARCH_PBH, over={**over, **FU, **GXA}, fixed=dict(g), **extra, **M6, **R)
    # the recommended phase-1 plants (20 MW electrolyser kept), solar alone and with Benban wind: grid or hydrogen
    for tag, base, over in (("ph1", "L_diesel_h2asmade_e20_robust", ASM),
                            ("bb_ph1", "W_bb_h2asmade_e20_w078_robust", {**ASM, **BB78})):
        g = gen(base)
        if g is not None:
            c[f"U_{tag}_gx_robust"] = dict(arch=ARCH_PBH, over={**over, **FU, **GXA}, fixed={**g, "ely_mw": 20.0},
                                           hourly=True, **M6, **R)
    if gen("L_diesel_turbine_robust"):
        c["U_diesel_best_robust"] = dict(arch=ARCH_PBH, over={**ASM, **GXA}, fixed=gen("L_diesel_turbine_robust"), **M6, **R)
    # wheeled alternative: the 20 MW as-made plant, to complete its row; Ras Ghareb salt plant with no sales (twin)
    c["W_split_h2asmade_e20_robust"] = dict(arch=ARCH_PBH, over={**ASM, **SPLIT}, fixed=dict(ely_mw=20.0), **M6, **R)
    c["W_rg_salt_100_no_sales_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, "h2_store_per_kg": 100.0,
                                                                   "h2_sale_cap_t": 0.0}, **M6, **R)
    # ---- a freight train fed with hydrogen every day, beside the plant's other sales ------------------------------
    # One daily freight round trip of about 400 km with some 1,500 t of freight burns roughly 2,900 L of diesel
    # (0.0049 L per net t-km, the US Class I average); a fuel-cell locomotive turns hydrogen into work about 1.3 times
    # as efficiently as a diesel-electric one, so it needs about 0.7 t of hydrogen a day; 1 t/day is the central case
    # (two trains, or a heavier service: 2 t/day). Delivered at the plant gate; a 350 bar refuelling station is the
    # railway's cost. The train pays diesel energy parity, like every other sale (re-priced at work parity later).
    TRAIN = lambda t: {"h2_train_tpd": t}
    c["T_bb_cavern_train1_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **BB78, **TRAIN(1.0)}, hourly=True, **M6, **R)
    c["T_bb_cavern_train2_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **BB78, **TRAIN(2.0)}, **M6, **R)
    c["T_cavern_train1_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **TRAIN(1.0)}, **M6, **R)
    c["T_bb_hybrid_train1_robust"] = dict(arch=ARCH_PBH, over={**HYBRID, **BB78, **TRAIN(1.0)}, **M6, **R)
    # ---- the all-hydrogen plant with no battery: every night hour from the turbines (three LM6000 carry 100 MW in
    # the hottest hour; one with the battery is the base) ---------------------------------------------------------
    NOB = dict(bess_mw=0.0, bess_mwh=0.0)
    c["N_bb_cavern_nobess_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **BB78, "gt_units": 3}, fixed=NOB, hourly=True,
                                          **M6, **R)
    c["N_cavern_nobess_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "gt_units": 3}, fixed=NOB, **M6, **R)
    # priority 4, if cores are free
    c["W_split_hybrid_cap320_robust"] = dict(arch=ARCH_PBH, over={**HYBRID, **SPLIT}, hourly=True, **M6, **R)
    c["W_bb_cavern_era5_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **BB, "wind_source": "era5"}, **M6, **R)
    c["P_split_cavern_p120_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **SPLIT, "export_mw_max": 50.0,
                                                                "export_price_per_mwh": 120.0}, **M6, **R)
    c["P_split_cavern_own_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **SPLIT, **XP}, export_guess=85.0, **R)
    # cheaper wind: USD 850 per kW, near the 802 of the 900 MW Shadwan farm (not yet approved)
    c["W_bb_cavern_wc850_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **BB, "wind_capex_per_kw": 850.0}, **R)
    c["W_rg_salt_wc850_robust"] = dict(arch=ARCH_PBH, over={**REC, **RG, **SALT, "wind_capex_per_kw": 850.0}, **R)
    c["W_split_cavern_wc850_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **SPLIT, "wind_capex_per_kw": 850.0}, **R)
    # ---- lives past 25 years: the main plants re-sized for a 35- and a 50-year life, with the refurbishments in
    # params.py costed in the optimiser's capacity prices (refurbishments 70% debt-financed; no re-levering)
    for life in (35, 50):
        c[f"L_diesel_turbine_life{life}_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, "fin_life": life}, **R)
        c[f"L_lean_cavern_life{life}_robust"] = dict(arch=ARCH_PBH, over={**CAV1, "fin_life": life}, **R)
    # ---- surplus sold to the grid in any hour at the import-parity value of the fuel it saves ------------------
    # 80 USD/MWh: a combined cycle's 6.4 MMBtu/MWh of gas at the long-run LNG import price of 12.5 USD/MMBtu. Energy
    # that is not firm saves fuel, not plant, so it earns the fuel cost alone; up to 50 MW above the firm 100 MW.
    XD = {"export_mw_max": 50.0, "export_start_h": 0, "export_end_h": 24, "export_price_per_mwh": 80.0}
    c["G_diesel_x80_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0), over={**DSL1, **XD}, **R)
    c["G_cavern_x80_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **XD}, **R)
    for p in (120, 200, 260):
        c[f"P_diesel_p{p}_robust"] = dict(arch=ARCH_PBH, fixed=dict(ely_mw=0.0),
                                          over={**DSL1, **XP, "export_price_per_mwh": float(p)}, **R)
        c[f"P_cavern_p{p}_robust"] = dict(arch=ARCH_PBH, over={**CAV1, **XP, "export_price_per_mwh": float(p)}, **R)
    return c


def robust_design(A, spec: dict, max_years: int = 4, tol_mwh: float = 1.0, start_years: list | None = None) -> dict:
    """Size on the design year, re-dispatch the result on every weather year with the hydrogen reserve held, add
    the year with the most unserved energy to the sizing set and repeat until no year is short. Returns the last
    successful optimise() result with the list of sizing years and the per-year re-dispatch of that design."""
    from optimize import Design
    max_years = spec.get("max_years", max_years)
    years, trail, best = list(start_years or [DESIGN_YEAR]), [], None
    while True:
        r = M.optimise(A, spec["arch"], years if len(years) > 1 else years[0], lower=spec.get("lower"), fixed=spec.get("fixed"))
        if "design" not in r:
            trail.append(dict(years=list(years), status=r.get("status"), failed=True))
            if best is None:
                r["robust_trail"] = trail
                return r
            best["robust_trail"], best["robust_ok"] = trail, False     # the last good design was short: say so
            return best
        d = Design(**r["design"].as_dict())
        val = [M.simulate(A, d, y, keep_reserve=True) for y in YEARS]
        # power short counts first; a missed day of a hydrogen sale contract counts at the turbine's fuel rate
        short = {v["year"]: v.get("unserved_mwh", float("inf")) + v.get("h2_short_t", 0.0) * 1000.0 / A.gt_kg_h2_per_mwh
                 for v in val}
        worst = max(short, key=short.get)
        trail.append(dict(years=list(years), objective=r["objective"], worst_year=worst, worst_unserved_mwh=short[worst]))
        r["robust_trail"], r["robust_years"], r["robust_validation"] = trail, list(years), val
        r["robust_ok"] = bool(short[worst] <= tol_mwh)        # False: the returned design is still short in some year
        best = r
        if short[worst] <= tol_mwh or len(years) >= max_years or worst in years:
            return r
        years = [worst] + years            # the design year stays last: it is the one reported as res["annual"]


CODE_REV = None


def stamps(A, spec: dict) -> dict:
    """Provenance of a run: the code it ran on, its full input book and the LP prices the optimiser saw, so that the
    report can tell results on the clean basis (CB1) from older ones."""
    import dataclasses
    import hashlib
    import subprocess
    global CODE_REV
    if CODE_REV is None:
        try:
            CODE_REV = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                      cwd=os.path.dirname(os.path.abspath(__file__))).stdout.strip() or "unknown"
        except OSError:
            CODE_REV = "unknown"
    md5 = lambda o: hashlib.md5(json.dumps(o, sort_keys=True, default=str).encode()).hexdigest()[:12]
    tech, costs = M.lp_inputs(A)
    lp = dict(cap={k: round(v, 3) for k, v in costs.cap.items()},
              var={k: (round(v, 4) if isinstance(v, float) else v) for k, v in dataclasses.asdict(costs).items() if k != "cap"},
              tech=dataclasses.asdict(tech))
    return dict(basis="CB1", code_rev=CODE_REV, assump_sig=md5(dataclasses.asdict(A)), lp_sig=md5(lp),
                max_years=spec.get("max_years", 4) if spec.get("robust") else None)


def run_case(name: str, spec: dict) -> dict:
    t0 = time.time()
    A = BASE.with_(**spec.get("over", {}))
    xit = None
    if spec.get("robust") and A.export_mw_max > 0.0 and A.export_price_per_mwh is None:
        # Exports paid the plant's own tariff: the LP credits them at a guessed tariff, the plant is priced, and the
        # guess is replaced by the result until the two agree (a Dinkelbach iteration on cost per MWh sold).
        lam, start, xit = float(spec.get("export_guess", 85.0)), None, []
        for _ in range(5):
            Ai = A.with_(export_lp_price=lam)
            r = robust_design(Ai, spec, start_years=start)
            if "design" not in r:
                break
            mo = {k: float(np.mean([v[k] for v in r["robust_validation"]])) for k in r["robust_validation"][0]
                  if isinstance(r["robust_validation"][0][k], (int, float)) and k != "year"}
            new = M.financials(Ai, r["design"], mo)["tariff_for_equity_hurdle"]
            xit.append(dict(lp_price=lam, tariff=new, export_mwh=mo.get("export_mwh", 0.0),
                            grid_x_mw=r["design"].grid_x_mw, years=r.get("robust_years")))
            A = Ai
            if abs(new - lam) < 0.5:
                break
            lam, start = new, r.get("robust_years")
    elif spec.get("robust"):
        r = robust_design(A, spec)
    else:
        r = M.optimise(A, spec["arch"], spec.get("year", DESIGN_YEAR), lower=spec.get("lower"), fixed=spec.get("fixed"))
    out = dict(name=name, arch=spec["arch"], over=spec.get("over", {}), status=r.get("status"),
               seconds=round(time.time() - t0, 1), stamps=stamps(A, spec))
    for k in ("robust_trail", "robust_years", "robust_validation", "robust_ok"):
        if k in r:
            out[k] = r[k]
    if xit is not None:
        out["export_iter"], out["export_lp_price"] = xit, A.export_lp_price
    if "design" in r:
        out.update(design=r["design"].as_dict(), ops=r["annual"], gt_units=r["gt_units"],
                   relaxed_gt_mw=r.get("relaxed_gt_mw"), lp_objective=r["objective"], polished=r.get("polished"),
                   polish_note=r.get("polish_note"))
        if spec.get("hourly"):
            np.savez_compressed(os.path.join(OUT, name + "_hourly.npz"),
                                **{k: v[-8760:].astype(np.float32) for k, v in r["hourly"].items()})   # design year
    json.dump(out, open(os.path.join(OUT, name + ".json"), "w"), indent=1)
    return out


def design_sig(name: str) -> str:
    """Short fingerprint of a case's stored design, so that a validation run can be matched to the design it tested."""
    import hashlib
    d = json.load(open(os.path.join(OUT, name + ".json"))).get("design", {})
    return hashlib.md5(json.dumps({k: round(float(v), 6) for k, v in sorted(d.items())}).encode()).hexdigest()[:12]


def case_assumptions(name: str):
    """The case's assumptions, with the export price its optimiser settled on when exports earn the plant's tariff."""
    A = BASE.with_(**cases()[name].get("over", {}))
    p = os.path.join(OUT, name + ".json")
    if os.path.exists(p):
        lp = json.load(open(p)).get("export_lp_price")
        if lp is not None:
            A = A.with_(export_lp_price=float(lp))
    return A


def run_validation(name: str, year: int, source: str) -> dict:
    A = case_assumptions(name)
    d = json.load(open(os.path.join(OUT, name + ".json")))["design"]
    from optimize import Design
    r = M.simulate(A, Design(**d), year, source, keep_reserve=(source == "pvgis"))
    r["case"], r["design_sig"] = name, design_sig(name)
    return r


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 3
    os.makedirs(OUT, exist_ok=True)
    allc = cases()
    core = [k for k in allc if k[0] in "ABCDEFX"]
    sens = [k for k in allc if k[0] in "SR"]
    lean = [k for k in allc if k[0] == "L"]
    wind = [k for k in allc if k[0] == "W"]
    todo = {"core": core, "sens": sens, "lean": lean, "wind": wind, "all": core + sens + lean + wind}.get(what, [])
    if what == "only":                       # python run_study.py only NAME1,NAME2 [--force]
        todo = [k for k in sys.argv[2].split(",") if k in allc]
    todo = [k for k in todo if not os.path.exists(os.path.join(OUT, k + ".json")) or "--force" in sys.argv]
    with ProcessPoolExecutor(workers) as ex:
        futs = {ex.submit(run_case, k, allc[k]): k for k in todo}
        for f in as_completed(futs):
            try:
                o = f.result()
                d = o.get("design", {})
                print(f"{o['name']:32s} {o['status']} {o['seconds']:6.0f}s  PV {d.get('pv_mwac', 0):6.0f}  "
                      f"BESS {d.get('bess_mwh', 0):6.0f} MWh  ELY {d.get('ely_mw', 0):5.0f}  GT {d.get('gt_mw_iso', 0):4.0f}  "
                      f"obj/MWh {o.get('lp_objective', float('nan')) / 876000.0:6.1f}", flush=True)
            except Exception as e:  # keep the batch going
                print("FAILED", futs[f], repr(e), flush=True)
        if what in ("validate", "all"):
            jobs = [(n, y, "pvgis") for n in VALIDATE for y in YEARS]
            jobs += [(n, y, "nasa") for n in VALIDATE_NASA for y in YEARS]
            path = os.path.join(HERE, "results", "validation.json")
            done = json.load(open(path)) if os.path.exists(path) else []
            done = [r for r in done if "served_frac" in r]          # failed solves are retried
            sig = {n: design_sig(n) for n in set(VALIDATE) | set(VALIDATE_NASA) if os.path.exists(os.path.join(OUT, n + ".json"))}
            done = [r for r in done if r.get("design_sig") == sig.get(r["case"])]     # a re-sized plant is validated again
            seen = {(r["case"], r["year"], r["source"]) for r in done}
            futs = {ex.submit(run_validation, *j): j for j in jobs if j not in seen}
            for f in as_completed(futs):
                try:
                    r = f.result()
                    done.append(r)
                    json.dump(done, open(path, "w"), indent=0)
                    print(f"validate {r['case']:24s} {r['source']} {r['year']}  served {r.get('served_frac', float('nan')):.5f}  "
                          f"short h {r.get('hours_short', float('nan')):.0f}  H2 sold {r.get('h2_sold_t', float('nan')):7.0f} t  "
                          f"GT {r.get('gt_mwh', float('nan')):7.0f} MWh", flush=True)
                except Exception as e:
                    print("FAILED", futs[f], repr(e), flush=True)


if __name__ == "__main__":
    main()
