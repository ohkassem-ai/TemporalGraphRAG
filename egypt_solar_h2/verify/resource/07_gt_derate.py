"""Lens 'resource' check 5: gt_derate and the evaporative-cooler inlet-temperature shortcut T_in = min(T, 0.45 T + 3.3)."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd
import solar_resource as R, model as M
from params import BASE as A
SP = '/tmp/claude-0/s/557082088907/scratchpad'
d = pd.read_csv(f"{SP}/wx/benban_sam.csv", skiprows=2)          # PVGIS TMY, local standard time, has RH
T = d.Tdry.values + R.TEMP_BIAS_C; RH = d.RH.values
# keep absolute humidity when applying the +1 C bias: recompute RH at the warmer temperature
es = lambda t: 6.112 * np.exp(17.62 * t / (243.12 + t))
e = RH / 100 * es(d.Tdry.values); RH1 = np.clip(100 * e / es(T), 1, 100)
def stull(t, rh):
    return (t * np.arctan(0.151977 * np.sqrt(rh + 8.313659)) + np.arctan(t + rh) - np.arctan(rh - 1.676331)
            + 0.00391838 * rh ** 1.5 * np.arctan(0.023101 * rh) - 4.686035)
def wetbulb_iter(t, rh, p=995.0):
    """psychrometric wet bulb by bisection (Stull's fit is poor below ~5 % RH)."""
    ee = rh / 100 * es(t); lo = t - 40.0; hi = t.copy()
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        f = es(mid) - 6.62e-4 * p * (t - mid) - ee
        hi = np.where(f > 0, mid, hi); lo = np.where(f > 0, lo, mid)
    return 0.5 * (lo + hi)
tw = wetbulb_iter(T, RH1)
print("TMY: T mean %.1f, RH mean %.1f %% ; summer (JJA) 13-16 h: T %.1f RH %.1f %% Twb %.1f | summer 20-05 h: T %.1f RH %.1f %% Twb %.1f" % (
    T.mean(), RH1.mean(), *[x[(np.isin(d.Month, [6, 7, 8])) & (d.Hour.between(13, 16))].mean() for x in (T, RH1, tw)],
    *[x[(np.isin(d.Month, [6, 7, 8])) & ((d.Hour >= 20) | (d.Hour <= 5))].mean() for x in (T, RH1, tw)]))
short = np.minimum(T, 0.45 * T + 3.3)
rows = []
for eff in (0.85, 0.90):
    tin = T - eff * (T - tw)
    for lab, mask in (("all hours", np.ones(len(T), bool)), ("night 18-06", (d.Hour >= 18) | (d.Hour < 6)), ("JJA night 18-06", np.isin(d.Month, [6, 7, 8]) & ((d.Hour >= 18) | (d.Hour < 6))),
                      ("JJA 12-17", np.isin(d.Month, [6, 7, 8]) & d.Hour.between(12, 17)), ("T>40", T > 40)):
        dm = R.gt_derate(short[mask], slope_per_c=A.gt_derate_per_c); dp = R.gt_derate(tin[mask], slope_per_c=A.gt_derate_per_c); dn = R.gt_derate(T[mask], slope_per_c=A.gt_derate_per_c)
        rows.append((eff, lab, int(mask.sum()), T[mask].mean(), short[mask].mean(), tin[mask].mean(), dm.mean(), dp.mean(), dn.mean(), dm.min(), dp.min(), dn.min()))
print(pd.DataFrame(rows, columns=["cooler_eff", "hours", "n", "T_amb", "T_in_shortcut", "T_in_psychro", "derate_shortcut", "derate_psychro", "derate_no_cooling", "min_shortcut", "min_psychro", "min_nocool"]).round(3).to_string(index=False))
# implied cooler effectiveness of the shortcut
ok = (T - tw) > 5
print("implied effectiveness of the shortcut (T - T_in)/(T - Twb): mean %.2f, P5 %.2f, P95 %.2f, share of hours > 1.0 (physically impossible): %.1f %%" % (
    ((T - short) / (T - tw))[ok].mean(), np.quantile(((T - short) / (T - tw))[ok], .05), np.quantile(((T - short) / (T - tw))[ok], .95), 100 * (((T - short) / (T - tw))[ok] > 1.0).mean()))
# model profile for 2009
p = M.profiles(A, 2009)
print("model 2009 gt_avail: mean %.4f min %.4f ; hours below 0.95: %d ; with no cooling mean %.4f min %.4f" % (p.gt_avail.mean(), p.gt_avail.min(), (p.gt_avail < 0.95).sum(), R.gt_derate(p.t_amb, slope_per_c=A.gt_derate_per_c).mean(), R.gt_derate(p.t_amb, slope_per_c=A.gt_derate_per_c).min()))
# when does the turbine actually run in the reference cases?
for name in ("F_recommended", "F_no_h2_sales"):
    h = np.load(f"/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/{name}_hourly.npz")
    gt = h["gt"]; on = gt > 1e-3
    if on.sum():
        hod = (np.arange(8760) % 24)[on]; mon = np.searchsorted(np.cumsum([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]), (np.arange(8760) // 24)[on], side="right") + 1
        print(f"{name}: GT hours {on.sum()}, MWh {gt.sum():.0f}, max MW {gt.max():.1f}, hours at the ambient limit (gt >= 0.995 x 50 x avail) {(gt[on] >= 0.995 * 50 * p.gt_avail[on]).sum()}, mean T_amb when running {p.t_amb[on].mean():.1f} C, mean avail {p.gt_avail[on].mean():.3f}, months {sorted(set(mon.tolist()))}, share at night (18-06) {((hod >= 18) | (hod < 6)).mean():.2f}")
