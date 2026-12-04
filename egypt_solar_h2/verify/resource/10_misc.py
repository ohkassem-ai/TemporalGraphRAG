import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd
import solar_resource as R
w = R.load_weather(); wn = R.load_weather("nasa")
print("NASA gap hours flagged/repaired by load_weather:", int(wn.gap.sum()), "by year:", wn.gap.groupby(wn.index.year).sum().astype(int).to_dict())
loc_day = (w.index + pd.Timedelta(hours=2)).floor("D")
g = w.gap.groupby(loc_day).sum()
print("2009 gap hours by local day (non-zero):", {d.strftime("%m-%d"): int(v) for d, v in g[(g > 0) & (g.index.year == 2009)].items()})
print("2019-10-14..18 gap hours:", {d.strftime("%m-%d"): int(v) for d, v in g.loc["2019-10-14":"2019-10-18"].items()}, " 2005-01-19..23:", {d.strftime("%m-%d"): int(v) for d, v in g.loc["2005-01-19":"2005-01-23"].items()})
cs = R.csp_profile(w)
day = w.zenith < 85
print("csp_q per MWt design (calibrated weather): max %.3f, P99 daylight %.3f, P90 %.3f, hours/yr > 0.9: %.0f, hours/yr at the 1.0 flux cap (x0.94): %.0f, operating hours/yr %.0f" % (
    cs.max(), cs[day].quantile(.99), cs[day].quantile(.9), (cs > 0.9).sum() / 19, (cs >= 0.9399).sum() / 19, (cs > 0).sum() / 19))
print("calibrated DNI daylight (z<85) P95 %.0f, P99 %.0f ; share of hours with DNI > 900: %.2f %% ; with DNI*rel_opt >= 900: %.2f %%" % (
    w.dni[day].quantile(.95), w.dni[day].quantile(.99), 100 * (w.dni[day] > 900).mean(), 100 * ((w.dni * np.interp((90 - w.zenith).clip(lower=0), R._ELEV, R._REL))[day] >= 900).mean()))
# daily DNI spells (calibrated) for the tower
dd = (w.dni.groupby(loc_day).sum() / 1000).iloc[1:-1]
print("calibrated daily DNI: mean %.2f ; days/yr < 3 kWh/m2: %.1f ; < 2: %.1f ; worst 3-day mean %.2f (%s), 5-day %.2f (%s), 7-day %.2f (%s)" % (
    dd.mean(), (dd < 3).sum() / 19, (dd < 2).sum() / 19, dd.rolling(3).mean().min(), dd.rolling(3).mean().idxmin().strftime("%Y-%m-%d"), dd.rolling(5).mean().min(), dd.rolling(5).mean().idxmin().strftime("%Y-%m-%d"),
    dd.rolling(7).mean().min(), dd.rolling(7).mean().idxmin().strftime("%Y-%m-%d")))
ndd = (wn.dni.groupby((wn.index + pd.Timedelta(hours=2)).floor("D")).sum() / 1000).iloc[1:-1]
print("NASA daily DNI: mean %.2f ; days/yr < 3: %.1f ; < 2: %.1f ; worst 3-day %.2f (%s), 5-day %.2f (%s), 7-day %.2f (%s)" % (
    ndd.mean(), (ndd < 3).sum() / 19, (ndd < 2).sum() / 19, ndd.rolling(3).mean().min(), ndd.rolling(3).mean().idxmin().strftime("%Y-%m-%d"), ndd.rolling(5).mean().min(), ndd.rolling(5).mean().idxmin().strftime("%Y-%m-%d"),
    ndd.rolling(7).mean().min(), ndd.rolling(7).mean().idxmin().strftime("%Y-%m-%d")))
# May 2009 event day by day, both sources (GHI and DNI, kWh/m2/day)
wg = (w.ghi.groupby(loc_day).sum() / 1000); ng = (wn.ghi.groupby((wn.index + pd.Timedelta(hours=2)).floor("D")).sum() / 1000)
for lab, a, b in (("GHI", wg, ng), ("DNI", dd, ndd)):
    print("May 4-11 2009", lab, "PVGIS-cal:", [round(float(x), 2) for x in a.loc["2009-05-04":"2009-05-11"].values], "NASA:", [round(float(x), 2) for x in b.loc["2009-05-04":"2009-05-11"].values])
    print("Oct 14-18 2019", lab, "PVGIS-cal:", [round(float(x), 2) for x in a.loc["2019-10-14":"2019-10-18"].values], "NASA:", [round(float(x), 2) for x in b.loc["2019-10-14":"2019-10-18"].values])
    print("Jan 19-23 2005", lab, "PVGIS-cal:", [round(float(x), 2) for x in a.loc["2005-01-19":"2005-01-23"].values], "NASA:", [round(float(x), 2) for x in b.loc["2005-01-19":"2005-01-23"].values])
