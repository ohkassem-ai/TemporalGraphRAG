"""Exposure of the other headline cases to the same two input changes (stored designs + stored ops, no LP)."""
import json, os, sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE
from optimize import Design
ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
scen = [('own', {}), ('ely1500', dict(ely_capex_per_kw=1500.0)), ('ely1500 abs O&M', dict(ely_capex_per_kw=1500.0, ely_fom_pct=0.02, ely_stack_repl_frac=0.16)),
        ('diesel0.65', dict(diesel_price_per_l=0.65)), ('both', dict(ely_capex_per_kw=1500.0, diesel_price_per_l=0.65)),
        ('both abs O&M', dict(ely_capex_per_kw=1500.0, diesel_price_per_l=0.65, ely_fom_pct=0.02, ely_stack_repl_frac=0.16)),
        ('H2 flat', dict(fin_h2_escalation=0.0))]
print('%-24s' % 'case' + ''.join('%17s' % s[0] for s in scen) + '   ely MW  H2 sold t  H2 share y1 rev')
res = {}
for n in ['A_pv_h2_no_battery', 'B_pv_battery', 'C_pv_battery_h2_free', 'D_csp_h2', 'F_recommended', 'F_no_h2_sales', 'F_peak_block', 'F_two_turbines',
          'S_store_500', 'S_store_300', 'S_store_cavern', 'L_lean_cavern_robust']:
    p = os.path.join(ROOT, n + '.json')
    if not os.path.exists(p):
        continue
    d = json.load(open(p))
    if 'design' not in d:
        continue
    row = []
    for lab, kw in scen:
        A = BASE.with_(**{**d['over'], **kw})
        f = M.financials(A, Design(**d['design']), d['ops'])
        row.append(f['tariff_for_equity_hurdle'])
        if lab == 'own':
            share = f['at_hurdle']['rev_h2_y1'] / f['at_hurdle']['revenue_y1']
    res[n] = dict(zip([s[0] for s in scen], row))
    print('%-24s' % n + ''.join('%17.2f' % v for v in row) + '  %7.1f  %9.0f  %6.1f %%' % (d['design']['ely_mw'], d['ops']['h2_sold_t'], 100 * share))
json.dump(res, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'other_headlines.json'), 'w'), indent=1)
# break-even gate price of the export design against the no-sales design when the electrolyser costs 1,500 USD/kW
REC = dict(gt_units=1, h2_reserve_hours=8.0)
d = json.load(open(os.path.join(ROOT, 'F_recommended.json'))); des, ops = Design(**d['design']), d['ops']
dn = json.load(open(os.path.join(ROOT, 'F_no_h2_sales.json'))); desn, opsn = Design(**dn['design']), dn['ops']
for lab, extra in (('FOM 2.5 %, stack 20 %', {}), ('FOM 2.0 %, stack 16 %', dict(ely_fom_pct=0.02, ely_stack_repl_frac=0.16))):
    tn = M.financials(BASE.with_(**REC, h2_sale_cap_t=0.0, ely_capex_per_kw=1500.0, **extra), desn, opsn)['tariff_for_equity_hurdle']
    lo, hi = 0.3, 1.2
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        t = M.financials(BASE.with_(**REC, ely_capex_per_kw=1500.0, diesel_price_per_l=mid, **extra), des, ops)['tariff_for_equity_hurdle']
        if t > tn: lo = mid
        else: hi = mid
    print('ely 1500 (%s): F_recommended design breaks even with no-sales design (%.2f) at diesel %.3f USD/L = H2 %.2f USD/kg at the gate' % (
        lab, tn, mid, mid * 33.33 / 9.97))
