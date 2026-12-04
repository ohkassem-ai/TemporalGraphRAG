"""Input-fidelity lens, part 3: what the weather/profile chain actually delivers versus the researched ranges."""
import json
import os
import sys

sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import pandas as pd
import solar_resource as R
from params import BASE

HERE = os.path.dirname(os.path.abspath(__file__))
out = {}
for src in ('pvgis', 'nasa'):
    w = R.load_weather(src)
    yrs = w['year']
    ann = w.groupby('year')[['ghi', 'dni', 'dhi']].sum() / 1000.0
    pv = R.pv_profile(w, dc_ac_ratio=BASE.pv_dc_ac)
    cs = R.csp_profile(w)
    full = ann.index[(w.groupby('year').size() >= 8760).values]
    cf = pv.groupby(yrs).mean().loc[full]
    kwhkwp = pv.groupby(yrs).sum().loc[full] / BASE.pv_dc_ac
    f = R.csp_design_factors()
    q_m2 = cs.groupby(yrs).sum().loc[full] * 1000.0 / f['mirror_m2_per_mwt']        # kWh_t per m2
    eff = q_m2 / ann.dni.loc[full]
    t = w['t2m']
    loc_month = (w.index + pd.Timedelta(hours=2)).month
    dec = loc_month == 12
    jun = loc_month == 6
    d = dict(
        ghi_mean=float(ann.ghi.loc[full].mean()), dni_mean=float(ann.dni.loc[full].mean()),
        dni_2009=float(ann.dni.get(2009, np.nan)), ghi_2009=float(ann.ghi.get(2009, np.nan)),
        attrs={k: float(v) for k, v in w.attrs.items()},
        pv_cf_mean=float(cf.mean()), pv_cf_min=float(cf.min()), pv_cf_max=float(cf.max()), pv_cf_2009=float(cf.get(2009, np.nan)),
        pv_kwh_per_kwp_mean=float(kwhkwp.mean()), pv_kwh_per_kwp_2009=float(kwhkwp.get(2009, np.nan)),
        pv_dec_kwh_kwp_day=float(pv[dec].mean() * 24 / BASE.pv_dc_ac), pv_jun_kwh_kwp_day=float(pv[jun].mean() * 24 / BASE.pv_dc_ac),
        csp_heat_kwht_per_m2=float(q_m2.mean()), csp_heat_over_dni=float(eff.mean()), csp_heat_over_dni_2009=float(eff.get(2009, np.nan)),
        t_mean=float(t.mean()), t_jja_night=float(t[(np.isin(loc_month, [6, 7, 8])) & ((w['local_hour'] >= 20) | (w['local_hour'] < 6))].mean()),
        hours_above_40=float((t > 40).sum() / len(full)),
    )
    out[src] = d
    print(src, json.dumps(d, indent=1))
    # performance ratio (monofacial-equivalent is not separable here; report AC energy / (GHI x DC))
    print(src, 'PV yield / GHI = %.3f kWh/kWp per kWh/m2' % (d['pv_kwh_per_kwp_mean'] / d['ghi_mean']))

# GT availability factor at the evap-cooled inlet
w = R.load_weather('pvgis')
ta = w['t2m'].values
av = R.gt_derate(np.minimum(ta, 0.45 * ta + 3.3), slope_per_c=BASE.gt_derate_per_c)
print('GT available output / ISO: mean %.3f min %.3f; at 45 C ambient %.3f' % (av.mean(), av.min(), float(R.gt_derate(np.array([0.45 * 45 + 3.3]), slope_per_c=0.007)[0])))
out['gt_avail_mean'] = float(av.mean()); out['gt_avail_min'] = float(av.min())
json.dump(out, open(os.path.join(HERE, 'resource_check.json'), 'w'), indent=1)
