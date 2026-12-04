"""Verifier step 2: tariff for a 14 % equity IRR when senior debt is sized at DSCR 1.30x on the lender case
(hydrogen revenue x credit), under several debt-sizing conventions, like for like across designs.
Equity always keeps the full hydrogen revenue."""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import engine as E
from importlib import import_module
R = import_module('01_reproduce')

names = ['F_recommended', 'C_pv_battery_h2_free', 'F_no_h2_sales', 'B_pv_battery', 'S_store_500',
         'S_h2cap_2500', 'S_h2cap_5000', 'S_h2cap_10000', 'S_diesel_0.37']
if len(sys.argv) > 1:
    names = sys.argv[1].split(',')
out = {}
t0 = time.time()
for name in names:
    if not os.path.exists(os.path.join(R.CASES, name + '.json')):
        print('missing', name); continue
    A, s, S, fin = R.load(name)
    base = E.tariff_annuity(S, fin, 0.70)
    print('\n=== %s: reported tariff %.2f (70 %% annuity debt, all revenue), capex %.0f M, H2 sold %.0f t/yr' % (name, base, S['capex'] / 1e6, S['h2_t']), flush=True)
    res = dict(base=base)
    credits = (0.0, 0.5) if S['h2_t'] > 0 else (0.0,)
    for credit in credits:
        rows = []
        g, p = E.size_annuity(S, fin, 1.30, credit, mra=False, stat='min', g_cap=0.70)
        rows.append(('annuity, min DSCR incl. yr-14 lump, cap 70 % (reviewer)', g, p))
        for cap in (0.70, 0.80):
            g, p = E.size_annuity(S, fin, 1.30, credit, mra=True, stat='min', g_cap=cap)
            rows.append(('annuity, min DSCR, maintenance reserve, cap %.0f %%' % (100 * cap), g, p))
        g, p = E.size_annuity(S, fin, 1.30, credit, mra=False, stat='mean', g_cap=0.70)
        rows.append(('annuity, AVERAGE DSCR 1.30x, cap 70 %', g, p))
        for cap in (0.70, 0.80):
            g, p = E.size_sculpt(S, fin, 1.30, credit, g_cap=cap, mra=True)
            rows.append(('sculpted 1.30x, maintenance reserve, cap %.0f %%' % (100 * cap), g, p))
        if name == 'F_recommended':
            for tg in (1.20, 1.45):
                g, p = E.size_sculpt(S, fin, tg, credit, g_cap=0.70, mra=True)
                rows.append(('sculpted %.2fx, maintenance reserve, cap 70 %%' % tg, g, p))
            if credit == 0.0:
                g, p = E.size_annuity(S, fin, 1.30, 0.0, mra=True, stat='min', g_cap=0.70, drop_ely_var=S['ely_var_sold'])
                rows.append(('annuity, min, MRA, cap 70 %, electrolyser var. cost of sold H2 removed', g, p))
        for lab, g, p in rows:
            print('  H2 credit %3.0f %% | %-72s gearing %5.1f %%  tariff %7.2f  (%+6.2f, %+5.1f %%)' % (100 * credit, lab, 100 * g, p, p - base, 100 * (p / base - 1)), flush=True)
            res['c%d | %s' % (int(100 * credit), lab)] = dict(gearing=g, tariff=p, pct=100 * (p / base - 1))
    out[name] = res
    json.dump(out, open(os.path.join(HERE, '02_impact.json'), 'w'), indent=1)
print('\nseconds', round(time.time() - t0, 1))
