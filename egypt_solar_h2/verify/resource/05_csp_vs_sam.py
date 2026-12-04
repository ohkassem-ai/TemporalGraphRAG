"""Lens 'resource' check 4: the compact tower model against the PySAM runs made at the site.

Feeds the model's csp_profile() with exactly the weather files SAM was run on (same DNI, same sun-position
instants) and dispatches a SAM-like reference plant chronologically.
"""
import sys, os, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd, pvlib
import solar_resource as R
from params import BASE as A
pd.set_option("display.width", 250)
SP = '/tmp/claude-0/s/557082088907/scratchpad'
MD = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
MIDX = np.repeat(np.arange(12), MD * 24)
loc = pvlib.location.Location(R.LAT, R.LON, tz="UTC", altitude=R.ALT)

def sam_weather(path):
    d = pd.read_csv(path, skiprows=2)
    local = pd.to_datetime(dict(year=d.Year, month=d.Month, day=d.Day, hour=d.Hour, minute=d.Minute))
    idx = pd.DatetimeIndex(local - pd.Timedelta(hours=2), tz="UTC")
    sp = loc.get_solarposition(idx)
    return pd.DataFrame({"dni": d.DNI.values, "ghi": d.GHI.values, "dhi": d.DHI.values, "t2m": d.Tdry.values, "ws10m": d.Wspd.values,
                         "zenith": sp["apparent_zenith"].values}, index=idx)

TT, EE = zip(*A.csp_pb_eff_curve)
def dispatch(q_per_mwt, t_amb, sm, tsh, p_gross=115.0, mode="lp"):
    """Chronological dispatch: run the cycle at full thermal load whenever heat is available.
    mode 'lp'  : what the LP is allowed to do (no minimum load, no start-up energy, no part-load penalty)
    mode 'sam' : + 20 % minimum cycle load, 0.5 h x design start-up heat per cycle start"""
    pb = p_gross / A.csp_pb_gross_eff
    qdes = sm * pb
    cap = tsh * pb
    loss = A.tes_loss_per_day / 24.0
    eff = np.interp(t_amb, TT, EE) * A.csp_net_to_gross
    qf = q_per_mwt * qdes
    n = len(qf); tes = 0.0; on = False
    qpb = np.zeros(n); dump = np.zeros(n); su_tot = 0.0; starts = 0
    for rep in range(2):                      # second pass starts from the end-of-year inventory
        for h in range(n):
            avail = tes * (1 - loss) + qf[h]
            x = min(pb, avail)
            if mode == "sam":
                need = 0.0 if on else 0.5 * pb
                if avail - need < 0.2 * pb:
                    x = 0.0; on = False
                else:
                    if not on:
                        avail -= need; su_tot += need * (rep == 1); starts += (rep == 1); on = True
                    x = min(pb, avail)
            tes = avail - x
            dump[h] = max(0.0, tes - cap); tes = min(tes, cap)
            qpb[h] = x
    return dict(qdes=qdes, q_avail=qf.sum(), q_used=qf.sum() - dump.sum(), q_pb=qpb.sum(), net=(qpb * eff).sum(), net_h=qpb * eff, dump=dump.sum(), su=su_tot, starts=starts,
                gross=(qpb * np.interp(t_amb, TT, EE)).sum())

def monthly(x):
    return np.array([x[MIDX == m].sum() for m in range(12)])

# --------------------------------------------------------------------------------------------------------------
print("design factors:", R.csp_design_factors(), "\n")
print("=== A. TMY weather used for the research-log SAM runs (DNI 2,728)")
w = sam_weather(f"{SP}/wx/benban_sam.csv")
print("file DNI %.1f GHI %.1f kWh/m2 ; P95 daylight DNI %.0f P99 %.0f max %.0f" % (w.dni.sum() / 1000, w.ghi.sum() / 1000, w.dni[w.zenith < 85].quantile(.95), w.dni[w.zenith < 85].quantile(.99), w.dni.max()))
q = R.csp_profile(w).values
m2 = R.csp_design_factors()["mirror_m2_per_mwt"]
print("model receiver heat before defocus: %.1f MWht per MWt-design = %.1f kWht/m2 (at %.0f m2/MWt) = %.4f of DNI on aperture" % (q.sum(), q.sum() * 1000 / m2, m2, q.sum() * 1000 / m2 / (w.dni.sum() / 1000)))
sam_opt = {(r["solarm"], r["tshours"]): r for r in json.load(open(f"{SP}/out_opt.json"))}
sam_def = json.load(open(f"{SP}/out_default.json"))[0]
mon3 = json.load(open(f"{SP}/monthly_3.0_15.0.json"))
rows = []
for (sm, ts), r in sorted(sam_opt.items()):
    for mode in ("lp", "sam"):
        d = dispatch(q, w.t2m.values, sm, ts, mode=mode)
        sam_q = r["annual_Q_thermal_MWh"]; sam_net = r["annual_energy"] / 1e6 / 0.96
        rows.append(dict(SM=sm, TES_h=ts, mode=mode, sam_Qth_GWht=sam_q / 1e3, mdl_Q_used_GWht=d["q_used"] / 1e3, dQ_pct=100 * (d["q_used"] / sam_q - 1),
                         mdl_defocus_pct=100 * d["dump"] / d["q_avail"], sam_Pnet_GWh=sam_net, mdl_net_GWh=d["net"] / 1e3, dNet_pct=100 * (d["net"] / 1e3 / sam_net - 1),
                         sam_annual_GWh=r["annual_energy"] / 1e6, dNet_vs_annual_pct=100 * (d["net"] / 1e3 / (r["annual_energy"] / 1e6) - 1),
                         mdl_net_per_heat=d["net"] / d["q_pb"], sam_net_per_heat=sam_net * 1e3 / sam_q))
print(pd.DataFrame(rows).round(2).to_string(index=False))
print("SAM receiver heat per MWt design: " + ", ".join(f"SM{sm}/{ts}h {r['annual_Q_thermal_MWh'] / r['q_dot_rec_des']:.0f}" for (sm, ts), r in sorted(sam_opt.items())))
print("SAM heliostat m2 per MWt: " + ", ".join(f"SM{sm} {r['A_sf'] / r['q_dot_rec_des']:.0f}" for (sm, ts), r in sorted(sam_opt.items())))

print("\nmonthly, SM 3.0 / 15 h on the TMY (SAM values before the 4 % availability loss):")
d = dispatch(q, w.t2m.values, 3.0, 15.0, mode="lp")
mq = monthly(q) ; mdni = monthly(w.dni.values) / 1000
tab = pd.DataFrame({"month": range(1, 13), "dni": mdni, "sam_heat_kwh_m2": [r["rec_th_kwh_per_m2"] for r in mon3["rows"]], "mdl_heat_kwh_m2_predefocus": mq * 1000 / m2,
                    "sam_net_GWh_d": [r["net_gwh"] for r in mon3["rows"]] / MD, "mdl_net_GWh_d": monthly(d["net_h"]) / 1e3 / MD})
tab["sam_heat/dni"] = tab.sam_heat_kwh_m2 / tab.dni; tab["mdl_heat/dni"] = tab.mdl_heat_kwh_m2_predefocus / tab.dni
tab["net_ratio"] = tab.mdl_net_GWh_d / tab.sam_net_GWh_d
print(tab.round(3).to_string(index=False))
win = [10, 11, 0, 1]; summ = [4, 5, 6, 7]
print("Nov-Feb net: model/SAM %.3f ; May-Aug %.3f ; year %.3f" % (tab.mdl_net_GWh_d.values[win].dot(MD[win]) / tab.sam_net_GWh_d.values[win].dot(MD[win]), tab.mdl_net_GWh_d.values[summ].dot(MD[summ]) / tab.sam_net_GWh_d.values[summ].dot(MD[summ]), tab.mdl_net_GWh_d.values.dot(MD) / tab.sam_net_GWh_d.values.dot(MD)))

# --------------------------------------------------------------------------------------------------------------
print("\n=== B. TMY x 0.85 (DNI 2,319), SM 3.0 / 15 h")
r = json.load(open(f"{SP}/review_csp/out_wx_tmy_x085.json"))
w85 = sam_weather(f"{SP}/review_csp/wx_tmy_x085.csv")
q85 = R.csp_profile(w85).values
d = dispatch(q85, w85.t2m.values, 3.0, 15.0, mode="lp"); d2 = dispatch(q85, w85.t2m.values, 3.0, 15.0, mode="sam")
print("file DNI %.0f ; SAM Qth %.0f GWht, Pnet %.1f, annual %.1f | model Q used %.0f (%.1f %%), net lp %.1f (%.1f %% vs Pnet, %.1f %% vs annual), net sam-like %.1f (%.1f %% vs Pnet)" % (
    w85.dni.sum() / 1000, r["Q_thermal_GWht"], r["P_net_GWh"], r["annual_energy_GWh"], d["q_used"] / 1e3, 100 * (d["q_used"] / 1e3 / r["Q_thermal_GWht"] - 1),
    d["net"] / 1e3, 100 * (d["net"] / 1e3 / r["P_net_GWh"] - 1), 100 * (d["net"] / 1e3 / r["annual_energy_GWh"] - 1), d2["net"] / 1e3, 100 * (d2["net"] / 1e3 / r["P_net_GWh"] - 1)))
print("monthly net GWh/d  SAM:", r["monthly_net_GWh_per_day"]); print("                 model:", list((monthly(d["net_h"]) / 1e3 / MD).round(2)))

# --------------------------------------------------------------------------------------------------------------
print("\n=== C. every raw SARAH-3 year 2005-2023 (SAM fixed tower geometry), SM 2.4/10 h and 3.0/15 h")
ya = json.load(open(f"{SP}/review_csp/years_all.json"))
out = []; monrat = {(2.4, 10.0): [], (3.0, 15.0): []}; mon_abs = {}
for y in range(2005, 2024):
    wy = sam_weather(f"{SP}/review_csp/wx_{y}.csv")
    qy = R.csp_profile(wy).values
    for cfg in ((2.4, 10.0), (3.0, 15.0)):
        r = [x for x in ya if x["year"] == y and (x["solarm"], x["tshours"]) == cfg][0]
        d = dispatch(qy, wy.t2m.values, *cfg, mode="lp")
        mm = monthly(d["net_h"]) / 1e3 / MD
        monrat[cfg].append(mm / np.array(r["monthly_net_GWh_per_day"]))
        mon_abs[(y, cfg)] = (mm, np.array(r["monthly_net_GWh_per_day"]))
        out.append(dict(year=y, SM=cfg[0], dni=r["dni_kWh_m2"], sam_Q=r["Q_thermal_GWht"], mdl_Q=d["q_used"] / 1e3, dQ_pct=100 * (d["q_used"] / 1e3 / r["Q_thermal_GWht"] - 1),
                        sam_Pnet=r["P_net_GWh"], mdl_net=d["net"] / 1e3, dNet_pct=100 * (d["net"] / 1e3 / r["P_net_GWh"] - 1), sam_annual=r["annual_energy_GWh"],
                        dNet_vs_annual_pct=100 * (d["net"] / 1e3 / r["annual_energy_GWh"] - 1), mdl_defocus_pct=100 * d["dump"] / d["q_avail"],
                        sam_minmonth=min(r["monthly_net_GWh_per_day"]), mdl_minmonth=mm.min(), sam_jan=r["monthly_net_GWh_per_day"][0], mdl_jan=mm[0], sam_dec=r["monthly_net_GWh_per_day"][11], mdl_dec=mm[11]))
o = pd.DataFrame(out)
for sm in (2.4, 3.0):
    s = o[o.SM == sm]
    print(f"\nSM {sm}:"); print(s.drop(columns="SM").round(2).to_string(index=False))
    print("  mean dQ %.2f %% (range %.2f..%.2f) ; mean dNet vs SAM Pnet %.2f %% (range %.2f..%.2f) ; vs SAM annual_energy (after SAM's 4 %% availability) %.2f %%" % (
        s.dQ_pct.mean(), s.dQ_pct.min(), s.dQ_pct.max(), s.dNet_pct.mean(), s.dNet_pct.min(), s.dNet_pct.max(), s.dNet_vs_annual_pct.mean()))
    mr = np.array(monrat[(sm, 10.0 if sm == 2.4 else 15.0)])
    print("  monthly net ratio model/SAM, mean over 19 years: " + " ".join(f"{x:.3f}" for x in mr.mean(0)))
    print("  Dec-Jan mean ratio %.3f ; Jun-Jul %.3f ; ratio of worst-month output (model/SAM) mean %.3f" % (mr[:, [11, 0]].mean(), mr[:, [5, 6]].mean(), (s.mdl_minmonth / s.sam_minmonth).mean()))
o.to_csv("/home/user/TemporalGraphRAG/egypt_solar_h2/verify/resource/05_csp_vs_sam_years.csv", index=False)

# --------------------------------------------------------------------------------------------------------------
print("\n=== D. the model's own calibrated weather (DNI 2,500): reference plants per year")
wc = R.load_weather(); cs = R.csp_profile(wc)
rows = []
for y in range(2005, 2024):
    qy = R.year_slice(cs, y); ty = R.year_slice(wc["t2m"], y); dy = R.year_slice(wc["dni"], y).sum() / 1000
    r = dict(year=y, dni=dy, q_per_mwt=qy.sum(), ratio_dni=qy.sum() * 1000 / m2 / dy)
    for cfg in ((2.4, 10.0), (3.0, 15.0)):
        d = dispatch(qy, ty, *cfg, mode="lp")
        mm = monthly(d["net_h"]) / 1e3 / MD
        r[f"net_{cfg[0]}"] = d["net"] / 1e3; r[f"cf102_{cfg[0]}"] = d["net"] / 1e3 / (0.91 * 115 * 8.76); r[f"jan_{cfg[0]}"] = mm[0]; r[f"dec_{cfg[0]}"] = mm[11]; r[f"jun_{cfg[0]}"] = mm[5]
    rows.append(r)
t = pd.DataFrame(rows).set_index("year"); print(t.round(3).to_string()); print("mean:"); print(t.mean().round(3).to_string())
# SAM expectation at DNI 2,500 by interpolation between the TMY (2,728) and TMY x 0.85 (2,319) runs, SM 3.0/15 h
s_hi = sam_opt[(3.0, 15.0)]["annual_energy"] / 1e6 if (3.0, 15.0) in sam_opt else mon3["annual_energy"] / 1e6
s_lo = r_lo = json.load(open(f"{SP}/review_csp/out_wx_tmy_x085.json"))["annual_energy_GWh"]
est = s_lo + (s_hi - s_lo) * (2500 - 2318.76) / (2727.95 - 2318.76)
print("SAM SM 3.0/15 h annual energy incl. 4 %% availability: %.1f at DNI 2,728, %.1f at 2,319 -> about %.1f at 2,500 (pre-availability %.1f); model mean %.1f GWh" % (s_hi, s_lo, est, est / 0.96, t["net_3.0"].mean()))
