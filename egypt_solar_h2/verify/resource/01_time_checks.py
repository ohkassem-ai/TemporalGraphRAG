"""Lens 'resource' check 1: timestamps, sun position instant, UTC->local, year_slice."""
import sys, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd, pvlib
import solar_resource as R

HERE = '/home/user/TemporalGraphRAG/egypt_solar_h2'
loc = pvlib.location.Location(R.LAT, R.LON, tz="UTC", altitude=R.ALT)

def closure(fname, label, offsets):
    df = pd.read_csv(os.path.join(HERE, "data", fname), parse_dates=["time_utc"]).set_index("time_utc")
    df = df[(df.index.year >= 2010) & (df.index.year <= 2012)]
    bhi = df.ghi - df.dhi
    print(f"\n== {label}: closure BHI=(GHI-DHI) vs DNI*cos(z) for different assumed sun-position instants (2010-2012)")
    for off in offsets:
        sp = loc.get_solarposition(df.index + pd.Timedelta(minutes=off))
        cz = np.cos(np.radians(sp["apparent_zenith"].values)).clip(0)
        ok = (df.dni.values > 50) & (cz > 0.05)
        pred = df.dni.values * cz
        err = (bhi.values - pred)[ok]
        hod = ((df.index.hour + 2) % 24)[ok]
        am = err[hod < 11].mean(); pm = err[hod >= 13].mean()
        print(f"  offset {off:+4d} min: bias {err.mean():7.2f} W/m2  rmse {np.sqrt((err**2).mean()):6.2f}  am-bias {am:7.2f}  pm-bias {pm:7.2f}  ratio sum {bhi.values[ok].sum()/pred[ok].sum():.4f}")

closure("benban_hourly_2005_2023.csv.gz", "PVGIS (stamp hh:08)", [-8, 0, 7, 22])
closure("benban_nasa_hourly_2005_2023.csv.gz", "NASA (stamp shifted to hh:30 by build_nasa)", [-30, -15, 0, 15, 30])

# clear-sky symmetry test: which time shift maximises agreement between GHI and Ineichen clear-sky on clear days
def cs_shift(fname, label, offsets):
    df = pd.read_csv(os.path.join(HERE, "data", fname), parse_dates=["time_utc"]).set_index("time_utc")
    df = df[(df.index.year == 2011)]
    print(f"\n== {label}: am/pm clear-sky-index asymmetry versus assumed instant (2011)")
    for off in offsets:
        idx = df.index + pd.Timedelta(minutes=off)
        sp = loc.get_solarposition(idx)
        cs = loc.get_clearsky(idx, model="ineichen", solar_position=sp)
        el = 90 - sp["apparent_zenith"].values
        ok = (el > 10) & (el < 40)
        k = df.ghi.values[ok] / cs.ghi.values[ok]
        lh = ((df.index.hour + 2) % 24)[ok]
        print(f"  offset {off:+4d} min: kc morning {np.median(k[lh < 12]):.4f}  afternoon {np.median(k[lh >= 12]):.4f}  diff {np.median(k[lh < 12])-np.median(k[lh >= 12]):+.4f}")
cs_shift("benban_hourly_2005_2023.csv.gz", "PVGIS", [-8, 0, 22])
cs_shift("benban_nasa_hourly_2005_2023.csv.gz", "NASA", [-30, 0, 30])

# model weather: local hour, solar noon, year_slice
w = R.load_weather()
print("\n== model weather table")
print("rows", len(w), "first", w.index[0], "last", w.index[-1])
lh = (w.index + pd.Timedelta(hours=2)).hour
# hour of max clear-sky DNI*cos z (solar noon) in local clock
cz = np.cos(np.radians(w["zenith"])).clip(lower=0)
noon = pd.Series(cz.values, index=w.index).groupby(lh).mean()
print("mean cos(z) by local clock hour (expect peak 11-12 for hh:08 stamps, solar noon ~11:50 UTC+2):")
print(noon.round(3).to_string())
for y in (2005, 2008, 2009, 2023):
    v = R.year_slice(w["ghi"], y); t = R.year_slice(w["t2m"], y)
    loc_idx = w.index + pd.Timedelta(hours=2)
    n_local = int((loc_idx.year == y).sum())
    d = v.reshape(365, 24)
    print(f"year {y}: local hours in record {n_local}, slice len {len(v)}, GHI {v.sum()/1000:.1f}, hour-of-day of mean daily max {d.mean(0).argmax()}, first 4 values {v[:4]}, t first {t[:3]}")
# leap year: which day is lost
loc_s = pd.Series(np.arange(len(w)), index=w.index + pd.Timedelta(hours=2))
s08 = loc_s[loc_s.index.year == 2008]
print("2008 local: first", s08.index[0], "8760th", s08.index[8759], "dropped tail hours", len(s08) - 8760)
