"""Compare the study's perfect-foresight multi-year re-dispatch (results/validation.json) with my simulations."""
import json
import numpy as np
from common import *
val = json.load(open(ROOT + '/results/validation.json'))
mine = json.load(open(HERE + '/results.json'))
out = {}
for name in ('F_recommended', 'C_pv_battery_h2_free'):
    rows = {r['year']: r for r in val if r.get('case') == name and r.get('source') == 'pvgis' and 'served_frac' in r}
    print(name, 'validation years present:', len(rows))
    pol = mine[name]['policies']
    keys = [k for k in ('pf_7day', 'b3_36h_m1000_usable', 'b1_36h_m0', 'a2_clock_m0_k05', 'a4_clock_m1000') if k in pol]
    print('year | study LP: ue MWh, hours, H2 t, GT MWh |', ' | '.join('%s: ue, H2, GT' % k for k in keys))
    tab = {}
    for y in YEARS:
        r = rows.get(y)
        s = '%d | ' % y + ('%6.0f %3.0f %6.0f %5.0f' % (r['unserved_mwh'], r['hours_short'], r['h2_sold_t'], r['gt_mwh']) if r else '   (missing)        ')
        tab[y] = dict(study_lp=dict(unserved_mwh=r['unserved_mwh'], hours_short=r['hours_short'], h2_sold_t=r['h2_sold_t'], gt_mwh=r['gt_mwh']) if r else None)
        for k in keys:
            p = pol[k]['per_year'][str(y)]
            s += ' | %6.0f %6.0f %5.0f' % (p['unserved_mwh'], p['h2_sold_t'], p['gt_mwh'])
            tab[y][k] = dict(unserved_mwh=p['unserved_mwh'], h2_sold_t=p['h2_sold_t'], gt_mwh=p['gt_mwh'])
        print(s)
    if rows:
        ys = sorted(rows)
        lp_h2 = np.mean([rows[y]['h2_sold_t'] for y in ys]); lp_ue = np.mean([rows[y]['unserved_mwh'] for y in ys])
        print('  study LP mean over %d yrs: H2 %.0f t, unserved %.1f MWh/yr, years short: %s' % (len(ys), lp_h2, lp_ue, [y for y in ys if rows[y]['unserved_mwh'] > 1]))
        for k in keys:
            m_h2 = np.mean([pol[k]['per_year'][str(y)]['h2_sold_t'] for y in ys]); m_ue = np.mean([pol[k]['per_year'][str(y)]['unserved_mwh'] for y in ys])
            print('  %-22s mean: H2 %.0f t (%.2f%% of study LP), unserved %.1f MWh/yr' % (k, m_h2, 100 * m_h2 / lp_h2, m_ue))
        out[name] = dict(study_lp_mean_h2_t=lp_h2, study_lp_mean_unserved_mwh=lp_ue, study_lp_years_short=[y for y in ys if rows[y]['unserved_mwh'] > 1], table=tab)
    # NASA stress
    rn = {r['year']: r for r in val if r.get('case') == name and r.get('source') == 'nasa' and 'served_frac' in r}
    if rn:
        print('  NASA (study LP): mean served %.5f, mean ue %.0f MWh/yr, mean H2 %.0f, mean GT %.0f MWh; worst served %.5f' % (
            np.mean([r['served_frac'] for r in rn.values()]), np.mean([r['unserved_mwh'] for r in rn.values()]), np.mean([r['h2_sold_t'] for r in rn.values()]),
            np.mean([r['gt_mwh'] for r in rn.values()]), min(r['served_frac'] for r in rn.values())))
json.dump(out, open(HERE + '/compare_validation.json', 'w'), indent=1)
