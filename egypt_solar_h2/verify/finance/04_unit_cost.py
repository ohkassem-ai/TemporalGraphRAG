"""Does the LP's per-component annuity (finance.unit_annual_cost, linear tax) add up to the plant-level required revenue?
My own linear-tax component annuities (cf.py) vs finance.unit_annual_cost vs the stored LP objective vs the full model."""
import sys, json, glob, os, dataclasses
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance')
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import cf as X
import model as M, run_study as RS, finance as FF
from optimize import Design
from params import BASE
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
allc = RS.cases()
rows = []
print(f'{"case":30s} {"full":>8s} {"linear":>8s} {"sum-of-parts":>12s} {"LPobj":>8s} | {"full-lin":>8s} {"%":>6s} | {"parts-lin":>9s} {"LP-parts":>9s} | first-tax-yr, loss yrs (full model)')
for f in sorted(glob.glob(os.path.join(CASES, '*.json'))):
    j = json.load(open(f))
    if 'design' not in j: continue
    name = j['name']; spec = allc.get(name)
    if spec is None or isinstance(spec.get('year'), list): continue
    A = BASE.with_(**spec.get('over', {}))
    d = Design(**j['design']); dd = d.as_dict(); ops = j['ops']
    s = M.streams(A, d, ops)
    S = dict(capex=s.capex, fixed_opex=s.fixed_opex, var_opex=s.var_opex, sustaining=s.sustaining, energy_mwh=s.energy_mwh, h2_t=s.h2_t, h2_price=s.h2_price)
    Fd = dataclasses.asdict(A.fin); levy = A.land_levy
    full = X.tariff_for_equity(S, Fd, levy=levy)
    lin = X.tariff_for_equity(S, Fd, levy=levy, linear_tax=True)
    # sum of parts with MY linear-tax annuity per component
    cc = M.component_costs(A)
    parts = 0.0; parts_fpy = 0.0
    tech, costs = M.lp_inputs(A)
    for k, v in cc.items():
        if dd[k] <= 0: continue
        Sk = dict(capex=v['capex'], fixed_opex=v['fom'], var_opex=0.0, sustaining=v['sustaining'], energy_mwh=1.0, h2_t=0.0, h2_price=0.0)
        uk = X.tariff_for_equity(Sk, Fd, levy=0.0, linear_tax=True)
        assert abs(uk / costs.cap[k] - 1) < 1e-6, (k, uk, costs.cap[k])
        parts += uk * dd[k]
    y = np.arange(1, Fd['life'] + 1); dsc = (1 + Fd['target_equity_irr']) ** (-y)
    lev = float(np.sum((1 + Fd['inflation']) ** (y - 1) * dsc) / np.sum(dsc))
    net = parts + lev * s.var_opex - lev * s.h2_t * s.h2_price
    parts_tariff = net / ((1 - levy) * s.energy_mwh)
    lp_tariff = j['lp_objective'] / ((1 - levy) * s.energy_mwh)
    r = X.build(S, Fd, full, levy=levy)
    taxable = r['ebitda'] - r['dep_l'] - r['interest']
    first_tax = int(np.argmax(r['tax_l'] > 0) + 1) if (r['tax_l'] > 0).any() else 0
    nloss = int((taxable < 0).sum())
    rows.append(dict(case=name, full=full, linear=lin, parts=parts_tariff, lp=lp_tariff, first_tax_year=first_tax, loss_years=nloss))
    print(f'{name:30s} {full:8.2f} {lin:8.2f} {parts_tariff:12.2f} {lp_tariff:8.2f} | {full - lin:+8.3f} {100 * (full / lin - 1):+6.2f} | {parts_tariff - lin:+9.4f} {lp_tariff - parts_tariff:+9.3f} | {first_tax}, {nloss}')
json.dump(rows, open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/unit_cost_check.json', 'w'), indent=1)
e = np.array([r['full'] / r['linear'] - 1 for r in rows]) * 100
print('linear-tax error (full/linear - 1), %%: min %.3f max %.3f mean %.3f' % (e.min(), e.max(), e.mean()))
g = np.array([r['lp'] - r['parts'] for r in rows])
print('LP objective vs sum of parts (USD/MWh): min %.3f max %.3f' % (g.min(), g.max()))
