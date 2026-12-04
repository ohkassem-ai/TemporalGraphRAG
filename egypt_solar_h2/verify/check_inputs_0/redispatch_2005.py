"""One re-dispatch LP: is the lean plant that the centred-input optimisation picks (sized on 2009) firm in 2005,
the weather year in which the stored lean designs (F_no_h2_sales, S_store_cavern) fall short the most?"""
import json, os, sys, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE
from optimize import Design
HERE = os.path.dirname(os.path.abspath(__file__))
s = json.load(open(os.path.join(HERE, 'solve_centred.json')))
A = BASE.with_(**s['over'])
t0 = time.time()
r = M.simulate(A, Design(**s['design']), 2005)
r['seconds'] = round(time.time() - t0, 1)
json.dump(r, open(os.path.join(HERE, 'redispatch_2005.json'), 'w'), indent=1, default=float)
print({k: (round(v, 5) if isinstance(v, float) else v) for k, v in r.items() if k in (
    'status', 'year', 'served_frac', 'hours_short', 'unserved_mwh', 'gt_mwh', 'gt_hours', 'h2_sold_t', 'ely_mwh', 'seconds')})
if 'served_frac' in r:
    f = M.financials(A, Design(**s['design']), r)
    print('tariff with 2005 operations (lower H2 sales): %.2f' % f['tariff_for_equity_hurdle'])
