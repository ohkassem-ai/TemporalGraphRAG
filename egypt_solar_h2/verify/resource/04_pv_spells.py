"""Lens 'resource' check 3b: year-to-year variability and worst multi-day PV spells, PVGIS-calibrated vs NASA."""
import sys, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd, pvlib
import solar_resource as R
pd.set_option("display.width", 250)

def daily(source):
    w = R.load_weather(source)
    pv = R.pv_profile(w)
    out = {}
    for y in range(2005, 2024):
        out[y] = R.year_slice(pv, y).reshape(365, 24).sum(1)        # kWh per kWac per local day
    return w, pv, pd.DataFrame(out)

def nasa_reclosed():
    w = R.load_weather("nasa").copy()
    cz = np.cos(np.radians(w.zenith)).clip(lower=0)
    w["dhi"] = (w.ghi - w.dni * cz).clip(lower=0)
    return R.pv_profile(w)

res = {}
for src in ("pvgis", "nasa"):
    w, pv, d = daily(src)
    res[src] = d
    print(f"\n===== {src}: daily PV energy, kWh per kWac per day (mean {d.values.mean():.2f}; load needs 24 h x 100 MW)")
    rows = []
    for y in d.columns:
        s = d[y]
        r = dict(year=y, annual=s.sum(), dec_jan=np.r_[s[:31], s[334:]].mean(), min1=s.min(), day1=int(s.idxmin()) + 1)
        for n in (2, 3, 5, 7, 14, 30):
            roll = s.rolling(n).mean()
            r[f"min{n}"] = roll.min(); 
            if n in (3, 7): r[f"end{n}"] = int(roll.idxmin()) + 1
        r["days<50%mean"] = int((s < 0.5 * d.values.mean()).sum())
        r["days<70%mean"] = int((s < 0.7 * d.values.mean()).sum())
        rows.append(r)
    t = pd.DataFrame(rows).set_index("year")
    print(t.round(2).to_string())
    for c in ("min1", "min2", "min3", "min5", "min7", "min14", "min30", "dec_jan", "annual"):
        print(f"  lowest {c:8s}: {t[c].min():7.2f} in {t[c].idxmin()}   (2nd lowest {t[c].nsmallest(2).iloc[1]:7.2f} in {t[c].nsmallest(2).index[1]}; 2009 rank {int(t[c].rank()[2009])}/19)")
    # 20 worst single days of the record
    flat = d.stack().sort_values().head(15)
    print("  15 worst days (doy0, year): " + ", ".join(f"{y}-d{doy+1}:{v:.2f}" for (doy, y), v in flat.items()))
    res[src + "_t"] = t

# 2009 worst events in detail (design year): dates and consecutive low days
d = res["pvgis"]
s = d[2009]
dates = pd.date_range("2009-01-01", periods=365)
low = s[s < 0.75 * d.values.mean()]
print("\n2009 (calibrated PVGIS) days below 75 %% of mean (%.2f):" % (0.75 * d.values.mean()))
print(", ".join(f"{dates[i].strftime('%m-%d')}:{v:.2f}" for i, v in low.items()))
dn = res["nasa"][2009]
print("same days in NASA 2009: " + ", ".join(f"{dates[i].strftime('%m-%d')}:{dn[i]:.2f}" for i in low.index))
# correlation of daily series between the two sources, and of low days
a = res["pvgis"].values.T.ravel(); b = res["nasa"].values.T.ravel()
print("\ndaily correlation PVGIS vs NASA: %.3f ; mean ratio NASA/PVGIS %.3f ; ratio on the 1 %% worst PVGIS days %.3f ; on the 1 %% worst NASA days (PVGIS/NASA) %.3f" % (
    np.corrcoef(a, b)[0, 1], b.mean() / a.mean(), b[a <= np.quantile(a, .01)].mean() / a[a <= np.quantile(a, .01)].mean(), a[b <= np.quantile(b, .01)].mean() / b[b <= np.quantile(b, .01)].mean()))
print("percentiles of daily energy  PVGIS: P1 %.2f P5 %.2f P50 %.2f | NASA: P1 %.2f P5 %.2f P50 %.2f" % (*np.quantile(a, [.01, .05, .5]), *np.quantile(b, [.01, .05, .5])))
# winter night-coverage proxy: for PV+battery the binding quantity is the worst day (battery ~ 1 day) ; for H2 designs the worst 7-30 d
# storage-need proxy: per-year max cumulative deficit for a PV fleet sized at X MWac versus a 100 MW load ignoring power limits and losses
print("\nmax cumulative energy deficit (MWh) against 100 MW flat load for a given PV size, lossless infinite-power store, per weather year:")
for src in ("pvgis", "nasa"):
    for mw in (654.0, 830.0, 425.0):
        out = []
        w, pv = R.load_weather(src), None
    
    pvp = R.pv_profile(R.load_weather(src))
    for mw in (425.0, 654.0, 830.0):
        vals = {}
        for y in range(2005, 2024):
            x = R.year_slice(pvp, y) * mw - 100.0
            x = np.r_[x, x]                        # wrap
            c = 0.0; worst = 0.0
            for v in x:
                c = min(0.0, c + v); worst = min(worst, c)
            vals[y] = -worst
        v = pd.Series(vals)
        print(f"  {src:5s} PV {mw:5.0f} MWac: max {v.max():8.0f} MWh in {v.idxmax()} ; 2009 = {v[2009]:8.0f} (rank {int(v.rank(ascending=False)[2009])}/19) ; median {v.median():8.0f}; top3 " + ", ".join(f"{y}:{x:.0f}" for y, x in v.nlargest(3).items()))
a = nasa_reclosed()
print("\nNASA with DHI re-closed to GHI (dhi = ghi - dni cos z): kWh/kWp %.0f, AC CF %.3f" % (a.sum() / 19 / 1.25, a.mean()))
