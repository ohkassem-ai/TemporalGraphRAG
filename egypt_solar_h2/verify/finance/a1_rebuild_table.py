"""Independent rebuild of the F_recommended cash flows: explicit year-by-year table + headline metrics.
finance.py is NOT imported here. Outputs: a1_table_F_recommended.csv, a1_headline.json."""
import json
import numpy as np
import pfmodel as P

inp = P.load('F_recommended')
o = P.opts_from(inp)
res = {}
res['wacc'] = P.wacc(o)
res['lcoe'] = P.lcoe(inp, o)
inp0 = dict(inp, h2_t=0.0)
res['lcoe_no_h2'] = P.lcoe(inp0, o)
res['tariff_14'] = P.tariff_equity(inp, o)
res['tariff_14_no_h2'] = P.tariff_equity(inp0, o)
res['at_hurdle'] = P.metrics(inp, o, res['tariff_14'])
res['at_tariff'] = {str(p): P.metrics(inp, o, p) for p in (50.0, 93.0, 120.0, 138.0, 240.0)}
json.dump(res, open(P.HERE + '/a1_headline.json', 'w'), indent=1)

t = P.build(inp, o, res['tariff_14'])
con = t['con']
C, N = len(o['constr_split']), o['life']
cols = ['period', 'tau_end', 'capex_spend', 'fees', 'idc', 'debt_draw', 'equity_draw', 'rev_elec_gross', 'land_levy',
        'rev_h2', 'opex', 'sustaining', 'ebitda', 'tax_dep', 'interest', 'taxable', 'tax', 'cfads', 'principal',
        'debt_service', 'debt_close', 'dscr', 'equity_cf', 'unlev_tax', 'project_cf']
rows = []
bal = 0.0
for j in range(C):
    bal += con['debt_draw'][j]
    rows.append([f'C{j + 1}', j + 1, con['spend'][j], con['fees'][j], con['idc'][j], con['debt_draw'][j],
                 con['eq_draw'][j]] + [0.0] * 13 + [bal, float('nan'), -con['eq_draw'][j], 0.0, -con['spend'][j]])
for i in range(N):
    rows.append([f'Y{i + 1}', C + i + 1, 0, 0, 0, 0, 0, t['rev_e'][i], t['levy'][i], t['rev_h'][i], t['opex'][i],
                 t['sust'][i], t['ebitda'][i], t['dep_lev'][i], t['interest'][i], t['taxable_lev'][i], t['tax_lev'][i],
                 t['cfads'][i], t['principal'][i], t['ds'][i], t['bal_close'][i], t['dscr'][i], t['eq_op'][i],
                 t['tax_unl'][i], t['pr_op'][i]])
with open(P.HERE + '/a1_table_F_recommended.csv', 'w') as f:
    f.write(','.join(cols) + '\n')
    for r in rows:
        f.write(','.join([str(r[0])] + ['%.4f' % (float(x) / (1e6 if k not in (0, 20) else 1.0)) if k != 0 else str(x)
                                         for k, x in enumerate(r[1:])][0:]) + '\n')

print('WACC %.5f' % res['wacc'])
print('LCOE (H2 credited) %.3f   LCOE no H2 %.3f' % (res['lcoe'], res['lcoe_no_h2']))
print('Tariff for 14%% equity IRR %.3f   without H2 %.3f' % (res['tariff_14'], res['tariff_14_no_h2']))
m = res['at_hurdle']
print('at hurdle: eqIRR %.4f  projIRR %.4f  minDSCR %.4f  avgDSCR %.4f  debt %.2f M  IDC+fees %.2f M (interest %.2f, fees %.2f)  equity %.2f M  funded %.2f M' % (
    m['equity_irr'], m['project_irr'], m['min_dscr'], m['avg_dscr'], m['debt'] / 1e6, m['idc_incl_fees'] / 1e6,
    m['idc_interest_only'] / 1e6, m['fees'] / 1e6, m['equity'] / 1e6, m['funded'] / 1e6))
for p, m in res['at_tariff'].items():
    print('tariff %6s: eqIRR %.4f  projIRR %.4f  minDSCR %.4f avgDSCR %.4f' % (p, m['equity_irr'], m['project_irr'], m['min_dscr'], m['avg_dscr']))
print()
print('USD million, tariff = %.2f USD/MWh' % res['tariff_14'])
hdr = ['per', 'spend', 'fee', 'idc', 'debt+', 'eq+', 'revE', 'levy', 'revH2', 'opex', 'sust', 'EBITDA', 'dep', 'int', 'taxbl', 'tax', 'CFADS', 'princ', 'DS', 'debt', 'DSCR', 'eqCF', 'uTax', 'projCF']
print(' '.join('%7s' % h for h in hdr))
for r in rows:
    vals = [r[0]] + [r[k] for k in range(2, len(r))]
    out = ['%7s' % vals[0]]
    for k, v in enumerate(vals[1:], start=2):
        out.append('%7.3f' % v if cols[k] == 'dscr' else '%7.1f' % (v / 1e6))
    print(' '.join(out))
