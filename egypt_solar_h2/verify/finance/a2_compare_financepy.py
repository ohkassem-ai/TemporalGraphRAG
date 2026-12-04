"""Compare the independent rebuild (pfmodel.py) with finance.py as called by model.financials.
Reports every metric and the relative difference; flags anything above 0.5 %."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M
import finance as F
from dataclasses import replace
from optimize import Design
from params import BASE
import pfmodel as P

rows = []
def cmp(label, mine, theirs):
    rel = (mine - theirs) / theirs if theirs else float('nan')
    rows.append((label, mine, theirs, rel))

for case, over in [('F_recommended', dict(gt_units=1, h2_reserve_hours=8.0)),
                   ('C_pv_battery_h2_free', {}), ('B_pv_battery', {}), ('A_pv_h2_no_battery', {}), ('D_csp_h2', {})]:
    j = json.load(open(f'/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/{case}.json'))
    A = BASE.with_(**over)
    tariffs = {'93': 93.0, '120': 120.0, '138': 138.0, '50': 50.0, '240': 240.0}
    f = M.financials(A, Design(**j['design']), j['ops'], tariffs=tariffs)
    inp = P.load(case)
    o = P.opts_from(inp)
    cmp(f'{case} WACC', P.wacc(o), f['wacc'])
    cmp(f'{case} LCOE (H2 credited)', P.lcoe(inp, o), f['lcoe'])
    cmp(f'{case} LCOE no H2', P.lcoe(dict(inp, h2_t=0.0), o), f['lcoe_no_h2_credit'])
    p14 = P.tariff_equity(inp, o)
    cmp(f'{case} tariff for 14% equity IRR', p14, f['tariff_for_equity_hurdle'])
    cmp(f'{case} tariff 14% no H2', P.tariff_equity(dict(inp, h2_t=0.0), o), f['tariff_for_equity_hurdle_no_h2'])
    m = P.metrics(inp, o, p14); ah = f['at_hurdle']
    cmp(f'{case} project IRR at hurdle', m['project_irr'], ah['project_irr'])
    cmp(f'{case} min DSCR at hurdle', m['min_dscr'], ah['min_dscr'])
    cmp(f'{case} avg DSCR at hurdle', m['avg_dscr'], ah['avg_dscr'])
    cmp(f'{case} debt', m['debt'], ah['debt'])
    cmp(f'{case} IDC (finance.py "idc" = interest + fees)', m['idc_incl_fees'], ah['idc'])
    cmp(f'{case} equity', m['equity'], ah['equity'])
    for k, p in tariffs.items():
        mm = P.metrics(inp, o, p); ff = f['at_tariff'][k]
        cmp(f'{case} equity IRR @ {k}', mm['equity_irr'], ff['equity_irr'])
        cmp(f'{case} project IRR @ {k}', mm['project_irr'], ff['project_irr'])
        cmp(f'{case} min DSCR @ {k}', mm['min_dscr'], ff['min_dscr'])
        cmp(f'{case} avg DSCR @ {k}', mm['avg_dscr'], ff['avg_dscr'])
    if case == 'F_recommended':
        # year-by-year arrays
        fin = replace(A.fin, elec_revenue_levy=A.land_levy)
        s = M.streams(A, Design(**j['design']), j['ops'])
        cf = F.cashflows(s, fin, f['tariff_for_equity_hurdle'])
        t = P.build(inp, o, f['tariff_for_equity_hurdle'])
        for key_m, key_f in [('eq_cf', 'equity_cf'), ('pr_cf', 'project_cf'), ('tax_lev', 'tax'), ('ds', 'debt_service'), ('ebitda', 'ebitda')]:
            d = np.max(np.abs(np.asarray(t[key_m]) - np.asarray(cf[key_f])))
            print('max abs diff, %-12s: %.6f USD (max |value| %.1f M)' % (key_f, d, np.max(np.abs(cf[key_f])) / 1e6))

bad = 0
print('%-58s %16s %16s %10s' % ('metric', 'independent', 'finance.py', 'rel diff'))
for label, a, b, r in rows:
    flag = '  <-- >0.5%' if abs(r) > 0.005 else ''
    bad += abs(r) > 0.005
    print('%-58s %16.6f %16.6f %9.5f%%%s' % (label, a, b, 100 * r, flag))
print('metrics compared: %d, above 0.5 %%: %d, max |rel diff| %.2e' % (len(rows), bad, max(abs(r[3]) for r in rows if r[3] == r[3])))
json.dump([dict(metric=l, independent=a, finance_py=b, rel=r) for l, a, b, r in rows], open(P.HERE + '/a2_compare.json', 'w'), indent=1)
