"""Hand economics: unit annual costs used by the LP, and marginal-cost arithmetic."""
import sys, json, math
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, finance as F
from params import BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L
A = BASE
tech, costs = M.lp_inputs(A)
cc = M.component_costs(A)
lev = F.levelisation_factor(A.fin); lev_h2 = lev
print('levelisation factor (2.3%% esc, 14%%): %.4f' % lev)
print('unit annual cost (USD/yr per unit) and ratio to capex:')
for k, v in costs.cap.items():
    print(f'  {k:14s} capex {cc[k]["capex"]:12.0f}  annual {v:12.0f}  ratio {v/cc[k]["capex"]:.4f}  fom {cc[k]["fom"]:9.0f}')
p = M.profiles(A, 2009)
cf = p.pv_cf.sum()
print('PV MWh per MWac 2009: %.0f ; PV LCOE-equivalent at hurdle (uncurtailed): %.1f USD/MWh' % (cf, costs.cap['pv_mwac'] / cf))
print('gt_avail: min %.3f mean %.3f p5 %.3f ; in 18-22h Jun-Aug mean %.3f' % (p.gt_avail.min(), p.gt_avail.mean(), np.percentile(p.gt_avail, 5),
      p.gt_avail.reshape(365, 24)[151:243, 18:22].mean()))
pv_lcoe = costs.cap['pv_mwac'] / cf
# hydrogen chain
kwh_kg_ac = tech.ely_kwh_per_kg + tech.h2_comp_kwh_per_kg       # AC kWh per kg delivered to store
print('AC kWh per kg H2 into store: %.2f ; H2 price y1 %.3f USD/kg, flat-equivalent %.3f' % (kwh_kg_ac, A.h2_price_per_kg, A.h2_price_per_kg * lev))
print('value of 1 MWh fed to electrolyser+compressor: %.1f USD/MWh (y1) / %.1f flat-equiv ; ely VOM %.2f per MWh stack input' % (
    1000 / kwh_kg_ac * A.h2_price_per_kg, 1000 / kwh_kg_ac * A.h2_price_per_kg * lev, costs.ely_vom / lev))
rte_h2 = (1000 / kwh_kg_ac) / tech.gt_kg_h2_per_mwh
print('power-to-H2-to-power round trip: %.3f ; battery %.2f' % (rte_h2, A.bess_rte))
print('GT kg/MWh %.1f -> fuel opportunity cost %.0f USD/MWh (y1) at sale price; + VOM %.0f' % (tech.gt_kg_h2_per_mwh, tech.gt_kg_h2_per_mwh * A.h2_price_per_kg, A.gt_vom_per_mwh))
# nightly hydrogen-turbine supply: per MWh delivered at night (13 h), electrolyser runs ~8 h on daytime surplus
for hours_ely in (8.0, 10.0):
    e_in = 1 / rte_h2                      # MWh AC per MWh GT out
    ely_mw = e_in / (1 + tech.h2_comp_kwh_per_kg / tech.ely_kwh_per_kg) / hours_ely     # MW stack per (MWh/night)
    c_ely = ely_mw * costs.cap['ely_mw'] / 365
    c_gt = costs.cap['gt_mw_iso'] / (13 * 365)       # 1 MW serving 13 h each night
    c_store = (tech.gt_kg_h2_per_mwh / 1000) * costs.cap['h2_store_t'] / 365    # daily cycled store
    c_pv = e_in * pv_lcoe
    print(f'nightly H2-turbine MWh (ely {hours_ely:.0f} h/day): PV energy {c_pv:.0f} + electrolyser {c_ely:.0f} + store {c_store:.0f} + turbine {c_gt:.0f} + VOM {A.gt_vom_per_mwh + costs.ely_vom/lev*e_in:.0f} = {c_pv + c_ely + c_store + c_gt + A.gt_vom_per_mwh + costs.ely_vom/lev*e_in:.0f} USD/MWh')
# battery-shifted MWh: 13-h night, one cycle per day
eta = math.sqrt(A.bess_rte)
c_b = (costs.cap['bess_mwh'] / eta + costs.cap['bess_mw'] / 13.0) / 365      # per MWh delivered each night: energy nameplate /eta_d, PCS for 13 h
print('battery-shifted night MWh: battery %.0f + PV energy %.0f = %.0f USD/MWh (daily cycle, 13 h)' % (c_b, pv_lcoe / A.bess_rte, c_b + pv_lcoe / A.bess_rte))
# seasonal H2 store cost per MWh of turbine output if cycled once a year
for sp in (750, 500, 300, 100):
    a = BASE.with_(h2_store_per_kg=float(sp)); _, c2 = M.lp_inputs(a)
    print(f'  store {sp} USD/kg: {c2.cap["h2_store_t"]/1000:.0f} USD/kg-yr -> {tech.gt_kg_h2_per_mwh * c2.cap["h2_store_t"]/1000:.0f} USD per MWh of turbine output if cycled once a year')
# diesel benchmark arithmetic
for d in (0.37, 0.80):
    print('diesel %.2f USD/L -> fuel-only genset cost at 38%%: %.0f ; LM6000 on diesel at 40%%: %.0f USD/MWh ; H2 parity %.2f USD/kg' % (
        d, d / DIESEL_LHV_KWH_PER_L / 0.38 * 1000, d / DIESEL_LHV_KWH_PER_L / 0.40 * 1000, d * H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L))
