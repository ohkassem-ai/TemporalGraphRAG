"""Lens 'resource' check 2: gap repair and calibration."""
import sys, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd, pvlib
import solar_resource as R
pd.set_option("display.width", 250)
HERE = '/home/user/TemporalGraphRAG/egypt_solar_h2'
raw = pd.read_csv(os.path.join(HERE, "data", "benban_hourly_2005_2023.csv.gz"), parse_dates=["time_utc"]).set_index("time_utc")
wr = R.load_weather("pvgis", calibrate=False)     # repaired, not calibrated
wc = R.load_weather("pvgis", calibrate=True)
wn = R.load_weather("nasa")
gap = wr["gap"]
print("gap hours:", int(gap.sum()), " share of daylight(z<85) hours: %.3f %%" % (100 * gap.sum() / (wr.zenith < 85).sum()))
loc_day = (wr.index + pd.Timedelta(hours=2)).floor("D")
gd = gap.groupby(loc_day).sum(); dl = (wr.zenith < 85).groupby(loc_day).sum()
full = gd[(gd >= dl - 1) & (gd > 0)]
print("days with any gap:", int((gd > 0).sum()), " days fully (>= all-1 daylight hours) missing:", len(full))
print("gap hours by year:"); print(gap.groupby(wr.index.year).sum().astype(int).to_string())
print("gap hours by (year, month) where > 20:")
gm = gap.groupby([wr.index.year, wr.index.month]).sum(); print(gm[gm > 20].astype(int).to_string())
print("full-gap days list:", [d.strftime("%Y-%m-%d") for d in full.index])
# consecutive full-gap days
runs = []; prev = None; n = 0
for d in full.index:
    if prev is not None and (d - prev).days == 1: n += 1
    else:
        if n: runs.append(n)
        n = 1
    prev = d
runs.append(n); print("runs of consecutive fully-missing days:", sorted(runs, reverse=True)[:10])

yrs = 19
for c in ("ghi", "dni", "dhi"):
    print(f"{c}: raw {raw[c].sum()/1000/yrs:8.1f}  repaired {wr[c].sum()/1000/yrs:8.1f}  (+{100*(wr[c].sum()/raw[c].sum()-1):.2f} %)  calibrated {wc[c].sum()/1000/yrs:8.1f}")
print("calibration factors", wc.attrs, " diffuse fraction calibrated %.3f raw %.3f" % (wc.dhi.sum()/wc.ghi.sum(), wr.dhi.sum()/wr.ghi.sum()))
cz = np.cos(np.radians(wc.zenith)).clip(lower=0)
print("closure after calibration max |ghi - dhi - dni cz|:", float((wc.ghi - wc.dhi - wc.dni * cz).abs().max()))
print("closure of repaired-uncalibrated: mean (ghi-dhi-dni cz) on daylight hours %.2f W/m2" % float((wr.ghi - wr.dhi - wr.dni * cz)[wr.zenith < 85].mean()))

# plausibility of the filled hours: clear-sky index of filled hours vs non-filled, and against NASA on the same days
loc = pvlib.location.Location(R.LAT, R.LON, tz="UTC", altitude=R.ALT)
cs = loc.get_clearsky(wr.index, model="ineichen")
day = wr.zenith < 80
kt = (wr.ghi / cs.ghi)[day]
kb = (wr.dni / cs.dni.clip(lower=20))[day]
print("\nclear-sky index GHI: filled hours mean %.3f median %.3f | valid hours mean %.3f median %.3f" % (kt[gap[day]].mean(), kt[gap[day]].median(), kt[~gap[day]].mean(), kt[~gap[day]].median()))
print("clear-sky index DNI: filled hours mean %.3f median %.3f | valid hours mean %.3f median %.3f" % (kb[gap[day]].mean(), kb[gap[day]].median(), kb[~gap[day]].mean(), kb[~gap[day]].median()))
# same months only (gaps are concentrated in some months -> compare within month)
mon = wr.index.month
res = []
for m in range(1, 13):
    a = kt[(gap & (mon == m))[day]]; b = kt[(~gap & (mon == m))[day]]
    a2 = kb[(gap & (mon == m))[day]]; b2 = kb[(~gap & (mon == m))[day]]
    res.append((m, len(a), a.mean(), b.mean(), a2.mean(), b2.mean()))
print(pd.DataFrame(res, columns=["month", "n_filled", "kt_filled", "kt_valid", "kb_filled", "kb_valid"]).round(3).to_string(index=False))

# daily GHI: repaired PVGIS vs NASA on gap days and on non-gap days
dg_p = wr.ghi.groupby(loc_day).sum() / 1000
dn_p = wr.dni.groupby(loc_day).sum() / 1000
nd = (wn.index + pd.Timedelta(hours=2)).floor("D")
# align to tz-naive dates
dg_p.index = dg_p.index.tz_localize(None); dn_p.index = dn_p.index.tz_localize(None)
dg_n = wn.ghi.groupby(nd).sum() / 1000; dg_n.index = dg_n.index.tz_localize(None)
dn_n = wn.dni.groupby(nd).sum() / 1000; dn_n.index = dn_n.index.tz_localize(None)
gd.index = gd.index.tz_localize(None); dl.index = dl.index.tz_localize(None)
j = pd.DataFrame({"p": dg_p, "n": dg_n, "pd": dn_p, "nd": dn_n, "g": gd, "dl": dl}).dropna()
j = j.iloc[1:-1]
big = j[j.g >= 4]; none = j[j.g == 0]
print("\ndaily GHI ratio PVGIS(repaired, uncalibrated)/NASA: days with >=4 filled hours (n=%d): mean %.3f median %.3f p10 %.3f p90 %.3f" % (len(big), (big.p / big.n).mean(), (big.p / big.n).median(), (big.p / big.n).quantile(.1), (big.p / big.n).quantile(.9)))
print("                                                    days with no fill (n=%d):        mean %.3f median %.3f p10 %.3f p90 %.3f" % (len(none), (none.p / none.n).mean(), (none.p / none.n).median(), (none.p / none.n).quantile(.1), (none.p / none.n).quantile(.9)))
print("sum GHI over >=4h-gap days: PVGIS repaired %.1f  NASA %.1f  ratio %.3f ; over no-gap days ratio %.3f" % (big.p.sum(), big.n.sum(), big.p.sum() / big.n.sum(), none.p.sum() / none.n.sum()))
print("sum DNI over >=4h-gap days: PVGIS repaired %.1f  NASA %.1f  ratio %.3f ; over no-gap days ratio %.3f" % (big.pd.sum(), big.nd.sum(), big.pd.sum() / big.nd.sum(), none.pd.sum() / none.nd.sum()))
# were the gap days cloudy according to NASA? (a fill from neighbours would then be optimistic)
csd = cs.ghi.groupby(loc_day).sum() / 1000; csd.index = csd.index.tz_localize(None)
j["kn"] = j.n / csd.reindex(j.index); j["kp"] = j.p / csd.reindex(j.index)
big = j[j.g >= 4]; none = j[j.g == 0]
print("NASA daily clear-sky index: gap days mean %.3f, non-gap days mean %.3f ; PVGIS-repaired daily index on gap days %.3f, non-gap %.3f" % (big.kn.mean(), none.kn.mean(), big.kp.mean(), none.kp.mean()))
worst = big.assign(r=big.p / big.n).sort_values("r")
print("gap days where repaired PVGIS is furthest above NASA:"); print(worst.tail(8).round(2).to_string())
print("gap days where repaired PVGIS is furthest below NASA:"); print(worst.head(5).round(2).to_string())
# Jan 2009 (alternate-hour outage)
jan = j.loc["2009-01-01":"2009-01-31"]
print("\nJan 2009: days with fill %d, hours filled %d; GHI repaired %.1f vs NASA %.1f kWh/m2 (ratio %.3f; all-record no-gap ratio %.3f)" % ((jan.g > 0).sum(), jan.g.sum(), jan.p.sum(), jan.n.sum(), jan.p.sum() / jan.n.sum(), none.p.sum() / none.n.sum()))
rawd = raw.ghi.groupby((raw.index + pd.Timedelta(hours=2)).floor("D")).sum() / 1000; rawd.index = rawd.index.tz_localize(None)
print("Jan 2009 raw (unrepaired) GHI %.1f" % rawd.loc["2009-01-01":"2009-01-31"].sum())
# remaining suspicious hours not caught by the gap rule
sus = (wr.zenith < 80) & ~gap & (raw.ghi < 0.15 * cs.ghi)
print("\nvalid daylight hours (z<80) with GHI < 15 %% of clear sky (dark overcast / dust or uncaught partial outage): %d (%.1f per yr)" % (sus.sum(), sus.sum() / 19))
tw = (wr.zenith >= 85) & (wr.zenith < 90)
print("twilight band 85<=z<90: share of annual GHI %.3f %%" % (100 * wr.ghi[tw].sum() / wr.ghi.sum()))
# annual calibrated totals
ann = wc.groupby(wc.index.year)[["ghi", "dni", "dhi"]].sum() / 1000
print("\ncalibrated annual totals (UTC years):"); print(ann.round(0).T.to_string())
print("CV GHI %.2f %%  CV DNI %.2f %%; min DNI year %d (%.0f) ; min GHI year %d (%.0f)" % (100 * ann.ghi.std() / ann.ghi.mean(), 100 * ann.dni.std() / ann.dni.mean(), ann.dni.idxmin(), ann.dni.min(), ann.ghi.idxmin(), ann.ghi.min()))
annn = wn.groupby(wn.index.year)[["ghi", "dni", "dhi"]].sum() / 1000
print("corr of annual DNI PVGIS vs NASA: %.2f ; GHI %.2f" % (np.corrcoef(ann.dni, annn.dni)[0, 1], np.corrcoef(ann.ghi, annn.ghi)[0, 1]))
# monthly climatology
lm = (wc.index + pd.Timedelta(hours=2)).month
mc = pd.DataFrame({"ghi_cal": wc.ghi.groupby(lm).sum() / 19 / 1000, "dni_cal": wc.dni.groupby(lm).sum() / 19 / 1000, "dhi_cal": wc.dhi.groupby(lm).sum() / 19 / 1000,
                   "t2m_model": wc.t2m.groupby(lm).mean()})
lmn = (wn.index + pd.Timedelta(hours=2)).month
mc["ghi_nasa"] = wn.ghi.groupby(lmn).sum() / 19 / 1000; mc["dni_nasa"] = wn.dni.groupby(lmn).sum() / 19 / 1000; mc["t2m_nasa(+1)"] = wn.t2m.groupby(lmn).mean()
days = np.array([31, 28.26, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
for c in ("ghi_cal", "dni_cal", "dhi_cal", "ghi_nasa", "dni_nasa"):
    mc[c + "_d"] = mc[c] / days
mc["ghi_ratio"] = mc.ghi_cal / mc.ghi_nasa; mc["dni_ratio"] = mc.dni_cal / mc.dni_nasa
print("\nmonthly climatology (kWh/m2/day) calibrated PVGIS vs NASA:")
print(mc[["ghi_cal_d", "ghi_nasa_d", "ghi_ratio", "dni_cal_d", "dni_nasa_d", "dni_ratio", "dhi_cal_d", "t2m_model", "t2m_nasa(+1)"]].round(3).to_string())
print("Dec/Jun GHI: cal %.3f nasa %.3f ; Dec/Jun DNI: cal %.3f nasa %.3f" % (mc.ghi_cal_d[12] / mc.ghi_cal_d[6], mc.ghi_nasa_d[12] / mc.ghi_nasa_d[6], mc.dni_cal_d[12] / mc.dni_cal_d[6], mc.dni_nasa_d[12] / mc.dni_nasa_d[6]))
print("max calibrated DNI %.0f, P99 daylight %.0f, P95 %.0f ; max GHI %.0f" % (wc.dni.max(), wc.dni[wc.zenith < 85].quantile(.99), wc.dni[wc.zenith < 85].quantile(.95), wc.ghi.max()))
print("T2m model: mean %.2f, summer(JJA) mean daily max %.1f, hours/yr > 40C %.0f, > 45C %.0f, max %.1f" % (wc.t2m.mean(), wc.t2m[np.isin(lm, [6, 7, 8])].groupby(loc_day[np.isin(lm, [6, 7, 8])]).max().mean(), (wc.t2m > 40).sum() / 19, (wc.t2m > 45).sum() / 19, wc.t2m.max()))
print("wind 10 m: mean %.2f, P99 %.1f, max %.1f; hours/yr above 13 m/s stow: %.2f" % (wc.ws10m.mean(), wc.ws10m.quantile(.99), wc.ws10m.max(), (wc.ws10m > 13).sum() / 19))
