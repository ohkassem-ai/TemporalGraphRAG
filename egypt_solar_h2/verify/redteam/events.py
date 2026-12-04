"""Are the design-driving low-sun events present in both weather sources? Daily GHI/DNI PVGIS(calibrated) vs NASA POWER."""
import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd
import solar_resource as R
wp = R.load_weather('pvgis'); wn = R.load_weather('nasa')
pvp = R.pv_profile(wp, dc_ac_ratio=1.25); pvn = R.pv_profile(wn, dc_ac_ratio=1.25)
def daily(w, pv):
    loc = w.index + pd.Timedelta(hours=2)
    d = pd.DataFrame({'ghi': w['ghi'].values, 'dni': w['dni'].values, 'pv': pv.values, 'gap': w['gap'].values}, index=loc)
    return d.resample('D').sum()
dp, dn = daily(wp, pvp), daily(wn, pvn)
print('annual means: PVGIS GHI %.0f DNI %.0f PV %.0f | NASA GHI %.0f DNI %.0f PV %.0f' % (
    dp.ghi.sum()/19e3, dp.dni.sum()/19e3, dp.pv.sum()/19, dn.ghi.sum()/19e3, dn.dni.sum()/19e3, dn.pv.sum()/19))
def show(start, n=9):
    idx = pd.date_range(start, periods=n, freq='D')
    print(pd.DataFrame({'pv_pvgis': dp.pv.reindex(idx).round(2), 'pv_nasa': dn.pv.reindex(idx).round(2),
                        'ghi_pvgis': (dp.ghi.reindex(idx)/1000).round(2), 'ghi_nasa': (dn.ghi.reindex(idx)/1000).round(2),
                        'dni_pvgis': (dp.dni.reindex(idx)/1000).round(2), 'dni_nasa': (dn.dni.reindex(idx)/1000).round(2),
                        'gap_h': dp.gap.reindex(idx)}).to_string())
for s in ['2009-05-02', '2019-10-13', '2005-01-18', '2013-01-24', '2008-01-17', '2022-01-05', '2016-03-11', '2005-12-20']:
    print('\n== window from', s); show(s)
# rank correlation of daily PV between the sources, and the worst 3-day windows in each
c = pd.concat([dp.pv.rename('p'), dn.pv.rename('n')], axis=1).dropna()
print('\ndaily PV yield correlation PVGIS vs NASA: %.3f ; on the 200 lowest PVGIS days: mean PVGIS %.2f, NASA %.2f' % (
    c.corr().iloc[0, 1], c.nsmallest(200, 'p').p.mean(), c.nsmallest(200, 'p').n.mean()))
for name, d in (('PVGIS', dp), ('NASA', dn)):
    r3 = d.pv.rolling(3).mean(); r7 = d.pv.rolling(7).mean(); r30 = d.pv.rolling(30).mean(); r60 = d.pv.rolling(60).mean()
    print(name, 'worst 3-day mean by year:', {y: round(float(r3[r3.index.year == y].min()), 2) for y in range(2005, 2024)})
    print(name, 'worst 7-day mean by year:', {y: round(float(r7[r7.index.year == y].min()), 2) for y in range(2005, 2024)})
    print(name, 'worst 30-day mean by year:', {y: round(float(r30[r30.index.year == y].min()), 2) for y in range(2005, 2024)})
    print(name, 'worst 60-day mean (ending in year):', {y: round(float(r60[r60.index.year == y].min()), 2) for y in range(2005, 2024)})
    print(name, 'worst 3-day windows overall:', [(str(i.date()), round(v, 2)) for i, v in r3.nsmallest(12).items()])
