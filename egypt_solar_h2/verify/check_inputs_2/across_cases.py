"""Same rebuild across the headline cases and the reviewer's two re-optimised designs; compact table."""
import json, os, sys
from dataclasses import replace
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import finance as F
import model as M
from optimize import Design
from params import BASE
from rebuild import cf_ext, tariff_ext, CASES

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = {
    'LOW  (DSRA LC, WC revolver, decom, health)': dict(dsra_months=6, dsra_mode='lc', rec_days=45, rec_mode='revolver', decom_frac=0.02, health=0.0025),
    'CENT (DSRA pro-rata, WC revolver, decom, health)': dict(dsra_months=6, rec_days=45, rec_mode='revolver', decom_frac=0.02, health=0.0025),
    'UPPER(DSRA pro-rata, WC equity, decom, health)': dict(dsra_months=6, rec_days=45, decom_frac=0.02, health=0.0025),
    'HIGH (DSRA sponsor cash, WC equity, decom, health)': dict(dsra_months=6, dsra_mode='equity', rec_days=45, decom_frac=0.02, health=0.0025),
}
items = [('stored', n, os.path.join(CASES, n + '.json')) for n in
         ('A_pv_h2_no_battery', 'B_pv_battery', 'C_pv_battery_h2_free', 'D_csp_h2', 'F_recommended', 'F_no_h2_sales',
          'S_diesel_0.37', 'S_store_500', 'S_store_cavern', 'L_lean_cavern_robust', 'R_pv_battery_unserved_0.001',
          'R_pv_battery_unserved_0.005', 'R_pv_battery_unserved_0.030')]
items += [('reviewer', 'centred_h2', '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/inputs/solve_centred_h2.json'),
          ('reviewer', 'recommended_set', '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/inputs/solve_recommended_set.json')]
res = {}
print('%-30s %8s | %s' % ('case', 'model', ' | '.join(k[:5] for k in SETS)))
for kind, name, p in items:
    if not os.path.exists(p):
        print(name, 'missing'); continue
    j = json.load(open(p))
    if 'design' not in j:
        print(name, 'no design'); continue
    A = BASE.with_(**j.get('over', {}))
    d, ops = Design(**j['design']), j['ops']
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, d, ops)
    t0 = F.tariff_for_equity_irr(s, fin)
    assert abs(tariff_ext(s, fin) - t0) < 1e-4
    row = dict(model=t0, capex=s.capex, h2_sold_t=s.h2_t)
    for k, kw in SETS.items():
        row[k] = tariff_ext(s, fin, **kw)
    row['irr_at_model_tariff_CENT'] = F.irr(cf_ext(s, fin, t0, **SETS['CENT (DSRA pro-rata, WC revolver, decom, health)'])['equity_cf'])
    res[name] = row
    print('%-30s %8.2f | %s | IRR@model tariff, CENT %.2f %%' % (name, t0, ' | '.join(
        '%7.2f (%+5.2f, %+4.1f%%)' % (row[k], row[k] - t0, 100 * (row[k] / t0 - 1)) for k in SETS), 100 * row['irr_at_model_tariff_CENT']))
json.dump(res, open(os.path.join(HERE, 'across_cases.json'), 'w'), indent=1, default=float)
