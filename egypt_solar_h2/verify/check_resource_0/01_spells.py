"""Verifier check 1: is 2009 the worst year at every time scale? Independent rebuild of the daily PV series
and the worst n-day windows, plus a look at whether the darkest days are data-gap artefacts."""
import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd
import solar_resource as R

YEARS = list(range(2005, 2024))
out = {}
for src in ("pvgis", "nasa"):
    w = R.load_weather(src)
    pv = R.pv_profile(w)
    # local-day sums built directly from the timestamp index (not through year_slice) as an independent path
    loc = pv.copy(); loc.index = pv.index + pd.Timedelta(hours=2)
    daily = loc.groupby(loc.index.floor("D")).sum()
    daily = daily[(daily.index.year >= 2005) & (daily.index.year <= 2023)]
    gaps = w["gap"].copy(); gaps.index = w.index + pd.Timedelta(hours=2)
    gap_d = gaps.groupby(gaps.index.floor("D")).sum()
    out[src] = (daily, gap_d)
    print(f"\n=== {src}: mean daily PV {daily.mean():.2f} kWh/kWac/day; record days {len(daily)}")
    print("10 darkest days:")
    for d, v in daily.nsmallest(10).items():
        print(f"   {d.date()}  {v:5.2f}   gap-repaired hours that day: {int(gap_d.get(d, 0))}")
    for n in (1, 2, 3, 5, 7, 14, 30):
        roll = daily.rolling(n).mean()
        # windows must lie inside one calendar year to match the single-year LP
        ok = roll.index.year == (roll.index - pd.Timedelta(days=n - 1)).year
        roll = roll[ok]
        per_year = roll.groupby(roll.index.year).min()
        when = roll.groupby(roll.index.year).idxmin()
        rank = per_year.rank()[2009]
        o = per_year.sort_values()
        print(f"  {n:2d}-day min: " + "; ".join(f"{y} {o[y]:.2f} (ends {when[y].date()})" for y in o.index[:3]) +
              f" | 2009 = {per_year[2009]:.2f}, rank {int(rank)}/19")

# are the same dark days in both sources?
dp, _ = out["pvgis"]; dn, _ = out["nasa"]
print("\nDark PVGIS days and the NASA value for the same local day:")
for d in dp.nsmallest(8).index:
    print(f"   {d.date()}  pvgis {dp[d]:.2f}  nasa {dn.get(d, float('nan')):.2f}")
# raw (uncalibrated, un-repaired) irradiance on the two key days
raw = pd.read_csv('/home/user/TemporalGraphRAG/egypt_solar_h2/data/benban_hourly_2005_2023.csv.gz', parse_dates=["time_utc"]).set_index("time_utc")
for day in ("2019-10-16", "2005-01-21", "2009-05-06"):
    x = raw.loc[day]
    print(f"raw PVGIS {day}: GHI sum {x['ghi'].sum()/1000:.2f} kWh/m2, DNI sum {x['dni'].sum()/1000:.2f}, zero-GHI daylight hours "
          f"{int(((x['ghi'] <= 0) & (x.index.hour >= 5) & (x.index.hour <= 14)).sum())}; hourly GHI: " + " ".join(f"{v:.0f}" for v in x['ghi'].values[4:16]))
