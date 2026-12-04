"""Does the finding survive less punitive lender mechanics (maintenance reserve, sculpted repayment, avoided electrolyser cost)?"""
import sys, json, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_redteam_1')
from dataclasses import replace
import numpy as np
import model as M, finance as F
from optimize import Design
from params import BASE
import pf

ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
def load(name):
    j = json.load(open(ROOT + name + '.json'))
    A = BASE.with_(**j.get('over', {}))
    s = M.streams(A, Design(**j['design']), j['ops'])
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    vc = M.variable_costs(A)
    sold_share = j['ops']['h2_sold_t'] / max(j['ops']['h2_prod_t'], 1e-9)
    avoid = vc['ely'] * j['ops']['ely_mwh'] * sold_share
    return A, s, fin, j, avoid

names = ['F_recommended', 'C_pv_battery_h2_free', 'S_h2cap_10000', 'S_h2cap_5000', 'S_h2cap_2500', 'F_no_h2_sales', 'B_pv_battery', 'S_store_500']
variants = [('A level annuity, lump in DSCR (reviewer)', dict(mode='annuity', mra=False), False),
            ('B level annuity, maintenance reserve', dict(mode='annuity', mra=True), False),
            ('C sculpted, maintenance reserve', dict(mode='sculpt', mra=True), False),
            ('D sculpted, reserve, avoided ely var cost', dict(mode='sculpt', mra=True), True)]
res = {}
for name in names:
    A, s, fin, j, avoid = load(name)
    # cross-check of own engine against finance.py
    t_ref = F.tariff_for_equity_irr(s, fin)
    t_own = pf.tariff_for(s, fin, fin.gearing)
    print(f"\n{name}: finance.py tariff {t_ref:.2f}, own engine {t_own:.2f}; avoided ely var cost if H2 unsold {avoid/1e6:.2f} M/yr")
    res[name] = dict(tariff_financepy=t_ref)
    for label, kw, use_avoid in variants:
        row = {}
        base = None
        txt = []
        for hc in (1.0, 0.5, 0.0):
            g, p, r = pf.size(s, fin, hc, avoid_var=avoid if use_avoid else 0.0, **kw)
            if base is None: base = p
            row[str(hc)] = dict(gearing=g, tariff=p, min_dscr_L=float(np.min(r['dscr_L'])), min_dscr_S=float(np.min(r['dscr_S'])))
            txt.append(f"{int(hc*100):3d}%: g {100*g:4.1f} % -> {p:6.1f} ({p-base:+5.1f})")
        res[name][label] = row
        print(f"   {label:44s} " + " | ".join(txt))
json.dump(res, open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_redteam_1/02_robust.json', 'w'), indent=1)
