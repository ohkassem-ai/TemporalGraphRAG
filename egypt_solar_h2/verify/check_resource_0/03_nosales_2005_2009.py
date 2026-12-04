"""Verifier check 3 (the one sizing LP used): 'no hydrogen buyer' plant sized on 2005 and 2009 together through
the model's own multi-year path, M.optimise(year=[2005, 2009]). Any plant that is firm in all 19 years must be
firm in these two, so its cost is a LOWER bound on the cost of a 19-year-firm F_no_h2_sales / S_diesel_0.37."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M
from params import BASE
from optimize import Design
HERE = '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_resource_0/'
A = BASE.with_(gt_units=1, h2_reserve_hours=8.0, h2_sale_cap_t=0.0)
old = json.load(open(HERE + 'snapshot/F_no_h2_sales.json'))
f0 = M.financials(A, Design(**old['design']), old['ops'])
print('stored 2009 design: tariff %.2f  lcoe %.2f  capex %.1f M  obj/MWh %.2f' % (
    f0['tariff_for_equity_hurdle'], f0['lcoe'], f0['capex_total'] / 1e6, old['lp_objective'] / 876000.0), flush=True)
t0 = time.time()
r = M.optimise(A, 'PV + battery + H2 turbine', [2005, 2009])
out = dict(status=r.get('status'), seconds=round(time.time() - t0, 1), years=[2005, 2009])
print('status', out['status'], 'seconds', out['seconds'], flush=True)
if 'design' in r:
    d = r['design']
    out['design'] = d.as_dict(); out['lp_objective'] = r['objective']; out['per_year'] = r['per_year']
    for lab, ops in (('2005 ops', r['per_year'][0]), ('2009 ops', r['per_year'][1])):
        f = M.financials(A, d, ops)
        out['tariff_' + lab[:4]] = f['tariff_for_equity_hurdle']; out['lcoe_' + lab[:4]] = f['lcoe']; out['capex'] = f['capex_total']
        print('%s: tariff %.2f (%+.2f %% vs stored)  lcoe %.2f  capex %.1f M (%+.1f %%)  GT %.0f MWh  unserved %.1f MWh' % (
            lab, f['tariff_for_equity_hurdle'], 100 * (f['tariff_for_equity_hurdle'] / f0['tariff_for_equity_hurdle'] - 1), f['lcoe'],
            f['capex_total'] / 1e6, 100 * (f['capex_total'] / f0['capex_total'] - 1), ops['gt_mwh'], ops['unserved_mwh']))
    print('design', {k: round(v, 1) for k, v in d.as_dict().items() if v}, ' obj/MWh %.2f' % (r['objective'] / 876000.0))
    print('stored', {k: round(v, 1) for k, v in old['design'].items() if v})
    hs = r['hourly']['hs']
    print('H2 store min/max t: 2005 %.1f / %.1f ; 2009 %.1f / %.1f' % (hs[:8760].min(), hs[:8760].max(), hs[8760:].min(), hs[8760:].max()))
json.dump(out, open(HERE + '03_nosales_2005_2009.json', 'w'), indent=1, default=float)
