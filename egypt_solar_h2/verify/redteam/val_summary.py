import json, collections
import numpy as np
v = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/validation.json'))
g = collections.defaultdict(list)
for r in v:
    if 'served_frac' in r: g[(r['case'], r['source'])].append(r)
for k, rows in sorted(g.items()):
    rows.sort(key=lambda r: r['year'])
    sf = np.array([r['served_frac'] for r in rows]); hs = np.array([r['hours_short'] for r in rows])
    ue = np.array([r['unserved_mwh'] for r in rows]); gt = np.array([r['gt_mwh'] for r in rows]); h2 = np.array([r['h2_sold_t'] for r in rows])
    gth = np.array([r['gt_hours'] for r in rows]); cyc = np.array([r['bess_cycles'] for r in rows]); elh = np.array([r['ely_hours_fl'] for r in rows])
    print(f"{k[0]:26s} {k[1]:5s} n={len(rows):2d} minserved {sf.min():.5f} yrs_short {int((hs>0).sum()):2d} maxUE {ue.max():7.0f} MWh sumUE {ue.sum():8.0f} | GT MWh mean {gt.mean():7.0f} max {gt.max():7.0f} (yr {rows[int(gt.argmax())]['year']}) gt_h mean {gth.mean():5.0f} | H2 sold mean {h2.mean():7.0f} min {h2.min():7.0f} max {h2.max():7.0f} | elyh {elh.mean():5.0f} cyc {cyc.mean():4.0f}")
    if k[0] in ('F_recommended','S_store_500','B_pv_battery','C_pv_battery_h2_free','F_no_h2_sales'):
        print('    per-year: ' + ' '.join(f"{r['year']}:{r['unserved_mwh']:.0f}/{r['gt_mwh']:.0f}/{r['h2_sold_t']:.0f}" for r in rows))
