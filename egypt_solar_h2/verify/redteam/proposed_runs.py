"""Red-team: proposed additional cases, in the syntax of run_study.cases(). Running this file only checks that the
overrides are valid Assumptions keys and that the LP inputs build; it solves nothing."""
import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE
ARCH_FULL = "CSP tower + PV + battery + H2 turbine"; ARCH_PBH = "PV + battery + H2 turbine"; ARCH_PB = "PV + battery (no H2)"
REC = dict(gt_units=1, h2_reserve_hours=8.0)
HARD3 = [2005, 2019, 2009]
c = {}
# 1 surplus exported to the grid at 20 USD/MWh flat instead of electrolysed (the "electrolyser" is a 60 USD/kW grid connection;
#   1 MWh -> 1/49 t "hydrogen" at 0.98 USD/kg = 20 USD/MWh; no escalation, no losses, no turbine)
c["X1_surplus_export_20"] = dict(arch=ARCH_PBH, over=dict(gt_units=0, ely_capex_per_kw=60.0, h2_comp_capex_per_kw_ely=0.0, ely_fom_pct=0.01,
                                 ely_stack_repl_frac=0.0, water_cost_per_kg_h2=0.0, h2_comp_kwh_per_kg=0.0, h2_loss_frac=0.0,
                                 diesel_price_per_l=0.2931, fin_h2_escalation=0.0))
# 2 bankable-hydrogen case: hydrogen price flat like the tariff, debt sized as if hydrogen revenue earned no credit (50 % gearing)
c["X2_h2_flat_gearing50"] = dict(arch=ARCH_PBH, over={**REC, "fin_h2_escalation": 0.0, "fin_gearing": 0.50})
# 3 hydrogen at the top of the Egyptian pump-price range, optimiser free
c["X3_diesel_0.45_free"] = dict(arch=ARCH_PBH, over=dict(diesel_price_per_l=0.45))
# 4 cheapest 19-year-firm plant with hydrogen sales and NO turbine (what the turbine really costs)
c["X4_no_turbine_robust"] = dict(arch=ARCH_PBH, over=dict(gt_units=0), year=HARD3)
# 5 no hydrogen buyer, firm in the hard years, steel-tube storage
c["X5_no_h2_sales_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_sale_cap_t": 0.0}, year=[2005, 2013, 2016, 2019, 2009])
# 6 tower hardware at Chinese cost when there is no hydrogen buyer and no hydrogen turbine is forced in (needs crossover on:
#   IPM without crossover returned status Unknown twice on this family)
c["X6_csp_china_no_h2_no_gt"] = dict(arch=ARCH_FULL, over=dict(csp_cost_mult=0.58, h2_sale_cap_t=0.0, gt_units=0, allow_heater=True))
# 7 "about 100 MW": 99.5 % of energy served in every one of the hard years, no turbine
c["X7_995_robust"] = dict(arch=ARCH_PBH, over=dict(gt_units=0, max_unserved_frac=0.005), year=HARD3)
# 8 liquid-fuel fallback proxy on the hard years (fuel storage ~free; turbine fuel still costed at diesel parity)
c["X8_liquid_fuel_proxy_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 5.0}, year=[2005, 2008, 2013, 2022, 2009])
if __name__ == "__main__":
    for k, v in c.items():
        A = BASE.with_(**v.get("over", {})); tech, costs = M.lp_inputs(A)
        print(f"{k:28s} ok | arch {v['arch']} | year {v.get('year', 2009)} | H2 value of 1 MWh into the electrolyser {costs.h2_price_per_t/1000*1000/(tech.ely_kwh_per_kg+tech.h2_comp_kwh_per_kg):6.1f} USD/MWh (flat-equivalent) | ely annual cost {costs.cap['ely_mw']:9.0f} USD/MW-yr")
