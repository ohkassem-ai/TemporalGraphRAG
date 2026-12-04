"""What is the curtailed PV worth if it could simply be exported at the going Egyptian PV tariff instead of electrolysed?
Fixed designs (not re-optimised). other_revenue in finance.Streams is flat nominal, like a PPA."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, finance as F, run_study as RS
from optimize import Design
from params import BASE
allc = RS.cases()
tech, costs = M.lp_inputs(BASE)
print('netback of 1 MWh of surplus through the electrolyser (flat nominal USD/MWh, 7,446 h/yr): revenue %.1f - VOM %.1f - electrolyser capex+O&M %.1f = %.1f ; with a flat hydrogen price: %.1f' % (
    costs.h2_price_per_t / 1000 * 1000 / (tech.ely_kwh_per_kg + tech.h2_comp_kwh_per_kg), costs.ely_vom / 1.0286, costs.cap['ely_mw'] / 7446 / 1.0286,
    costs.h2_price_per_t / (tech.ely_kwh_per_kg + tech.h2_comp_kwh_per_kg) - costs.ely_vom / 1.0286 - costs.cap['ely_mw'] / 7446 / 1.0286,
    BASE.h2_price_per_kg * 1000 / (tech.ely_kwh_per_kg + tech.h2_comp_kwh_per_kg) - costs.ely_vom / 1.0286 - costs.cap['ely_mw'] / 7446 / 1.0286))
def t_with_export(design, ops, curtailed, price, conn_usd_per_kw=0.0, conn_mw=0.0):
    A = BASE; fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, design, ops)
    s = replace(s, other_revenue=curtailed * price, capex=s.capex + conn_usd_per_kw * 1e3 * conn_mw)
    return F.tariff_for_equity_irr(s, fin)
j = json.load(open('snapshot_cases/B_pv_battery.json')); d = Design(**j['design']); cur = j['ops']['pv_curtailed_mwh']
print('B (2009 design): PV %.0f MWac, curtailed %.0f GWh/yr (%.0f %%)' % (d.pv_mwac, cur / 1e3, 100 * cur / j['ops']['pv_avail_mwh']))
for p in (0.0, 15.0, 20.0, 25.0):
    print('   surplus exported at %2.0f USD/MWh flat: tariff %.1f ; with a 60 USD/kW grid connection for the surplus (PV - 100 MW): %.1f' % (
        p, t_with_export(d, j['ops'], cur, p), t_with_export(d, j['ops'], cur, p, 60.0, d.pv_mwac - 100.0)))
# 19-year-firm PV+battery from greedy_pvb: average curtailment
g = json.load(open('greedy_pvb_pvgis.json'))
A = BASE; eta = tech.bess_eta_c
tot_av = tot_cur = 0.0
for y in range(2005, 2024):
    cf = M.profiles(A, y).pv_cf; soc = 0.5 * g['bess_mwh']
    for t in range(8760):
        net = g['pv_mwac'] * cf[t] - 100.0
        if net >= 0:
            c = min(net, g['bess_mw'], (g['bess_mwh'] - soc) / eta); soc += c * eta; tot_cur += net - c
        else:
            dch = min(-net, g['bess_mw'], soc * eta); soc -= dch / eta
    tot_av += g['pv_mwac'] * cf.sum()
cur = tot_cur / 19
d = Design(pv_mwac=g['pv_mwac'], bess_mw=g['bess_mw'], bess_mwh=g['bess_mwh'])
ops = dict(load_mwh=876000.0, unserved_mwh=0.0, gt_mwh=0.0, csp_e_mwh=0.0, ely_mwh=0.0, h2_sold_t=0.0)
print('19-year-firm PV+battery (PV %.0f, %.0f MWh): curtailed %.0f GWh/yr (%.0f %%)' % (g['pv_mwac'], g['bess_mwh'], cur / 1e3, 100 * cur / (tot_av / 19)))
for p in (0.0, 15.0, 20.0, 25.0):
    print('   surplus exported at %2.0f USD/MWh flat: tariff %.1f ; with 60 USD/kW connection: %.1f' % (p, t_with_export(d, ops, cur, p), t_with_export(d, ops, cur, p, 60.0, d.pv_mwac - 100.0)))
