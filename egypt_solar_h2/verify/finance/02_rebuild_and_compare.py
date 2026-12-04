"""Rebuild F_recommended year by year with cf.py (no finance.py), then compare with model.financials / finance.py."""
import sys, json
import numpy as np, pandas as pd
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance')
import cf as X
I = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/inputs.json'))
name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
S, F, levy = I[name]['streams'], I[name]['fin'], I[name]['land_levy']
kw = dict(levy=levy)
mine = {}
mine['tariff_14'] = X.tariff_for_equity(S, F, **kw)
wacc = F['gearing'] * F['debt_rate'] * (1 - F['tax']) + (1 - F['gearing']) * F['target_equity_irr']
mine['wacc'] = wacc
mine['lcoe'] = X.tariff_for_project(S, F, wacc, **kw)
S0 = dict(S, h2_t=0.0)
mine['lcoe_no_h2'] = X.tariff_for_project(S0, F, wacc, **kw)
mine['tariff_14_no_h2'] = X.tariff_for_equity(S0, F, **kw)
mine['at_hurdle'] = X.summary(S, F, mine['tariff_14'], **kw)
mine['at'] = {str(p): X.summary(S, F, p, **kw) for p in (50.0, 93.0, 120.0, 138.0, 240.0)}

# explicit table at the hurdle tariff
r = X.build(S, F, mine['tariff_14'], **kw)
C, N = r['C'], r['N']
tab = pd.DataFrame(dict(op_year=r['y'], rev_elec_gross=r['rev_e_gross'], land_levy=-r['levy'], rev_h2=r['rev_h'], opex=-r['opex'],
                        sustaining=-r['sust'], ebitda=r['ebitda'], depreciation=-r['dep_l'], interest=-r['interest'],
                        tax=-r['tax_l'], cfads=r['cfads'], principal=-r['principal'], debt_service=-r['ds'], dscr=r['dscr'],
                        equity_cf=r['eq_op'], project_cf=r['pr_cf'][C:]))
pd.set_option('display.width', 250); pd.set_option('display.float_format', lambda v: f'{v:,.2f}')
t2 = tab.copy(); t2[[c for c in t2.columns if c not in ('op_year', 'dscr')]] /= 1e6
print(f'=== {name}: independent cash-flow table at the 14 % tariff {mine["tariff_14"]:.3f} USD/MWh (USD million) ===')
print('construction: spend', np.round(r['spend'] / 1e6, 2), ' equity draws', np.round(r['eq_draw'] / 1e6, 2), ' debt at COD %.2f  IDC %.2f  fees %.2f  funded cost %.2f  debt/funded %.4f' % (
    r['debt0'] / 1e6, r['idc'] / 1e6, r['fees'] / 1e6, r['funded'] / 1e6, r['debt0'] / r['funded']))
print(t2.to_string(index=False))
tab.to_csv(f'/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/table_{name}.csv', index=False)

# ---- finance.py -------------------------------------------------------------------------------------------
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M, finance as FF, run_study as RS
from optimize import Design
from params import BASE
A = BASE.with_(**RS.cases()[name].get('over', {}))
fin = M.financials(A, Design(**I[name]['design']), I[name]['ops'])
rows = []
def cmp(label, a, b):
    rows.append((label, a, b, (a / b - 1) * 100 if b else float('nan')))
cmp('WACC', mine['wacc'], fin['wacc'])
cmp('LCOE net of H2 (USD/MWh)', mine['lcoe'], fin['lcoe'])
cmp('LCOE without H2 credit', mine['lcoe_no_h2'], fin['lcoe_no_h2_credit'])
cmp('Tariff for 14 % equity IRR', mine['tariff_14'], fin['tariff_for_equity_hurdle'])
cmp('Tariff for 14 %, no H2 revenue', mine['tariff_14_no_h2'], fin['tariff_for_equity_hurdle_no_h2'])
ah = fin['at_hurdle']
for k, lab in (('project_irr', 'Project IRR at hurdle tariff'), ('equity_irr', 'Equity IRR at hurdle tariff'), ('min_dscr', 'min DSCR at hurdle'),
               ('avg_dscr', 'avg DSCR at hurdle'), ('debt', 'Debt at COD'), ('equity', 'Equity invested')):
    cmp(lab, mine['at_hurdle'][k], ah[k])
cmp('IDC + capitalised fees (finance.py "idc")', mine['at_hurdle']['idc_plus_fees'], ah['idc'])
bm = {v: k for k, v in A.benchmark_tariffs.items()}
for p in (50.0, 93.0, 120.0, 138.0, 240.0):
    e = fin['at_tariff'][bm[p]]; m = mine['at'][str(p)]
    cmp(f'Equity IRR at {p:.0f}', m['equity_irr'], e['equity_irr'])
    cmp(f'Project IRR at {p:.0f}', m['project_irr'], e['project_irr'])
    cmp(f'min DSCR at {p:.0f}', m['min_dscr'], e['min_dscr'])
    cmp(f'avg DSCR at {p:.0f}', m['avg_dscr'], e['avg_dscr'])
print('\n=== comparison: independent rebuild vs finance.py ===')
print(f'{"item":45s} {"mine":>16s} {"finance.py":>16s} {"diff %":>9s}')
for lab, a, b, d in rows:
    print(f'{lab:45s} {a:16.6f} {b:16.6f} {d:9.4f}' if abs(b) < 1e4 else f'{lab:45s} {a:16.1f} {b:16.1f} {d:9.4f}')
json.dump(dict(mine=mine, finance_py={k: v for k, v in fin.items()}, rows=rows), open(f'/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/compare_{name}.json', 'w'), indent=1, default=float)
