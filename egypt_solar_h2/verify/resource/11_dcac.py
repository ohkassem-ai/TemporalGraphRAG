import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd
import solar_resource as R
w = R.load_weather()
for r in (1.0, 1.12, 1.20, 1.25):
    a = R.pv_profile(w, dc_ac_ratio=r)
    print("DC/AC %.2f: kWh/kWp %.0f  AC CF %.4f  kWh/kWac %.0f" % (r, a.sum() / 19 / r, a.mean(), a.sum() / 19))
# 2009 design-year numbers quoted in the case files
pv = R.pv_profile(w)
for y in (2009, 2019, 2005):
    v = R.year_slice(pv, y); d = v.reshape(365, 24).sum(1)
    print(y, "kWh/kWac %.0f  CF %.4f  kWh/kWp %.0f ; worst day %.2f kWh/kWac (doy %d) = %.0f %% of the 19-yr mean day" % (v.sum(), v.mean(), v.sum() / 1.25, d.min(), d.argmin() + 1, 100 * d.min() / (pv.sum() / 19 / 365)))
