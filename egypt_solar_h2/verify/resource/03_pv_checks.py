"""Lens 'resource' check 3: PV model -- yield, loss stack, temperature model, row shading, seasonal shape."""
import sys, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd, pvlib
import solar_resource as R
pd.set_option("display.width", 250)
w = R.load_weather()
p = dict(R.PV_DEFAULTS)
yrs = 19
lm = (w.index + pd.Timedelta(hours=2)).month
days = np.array([31, 28.26, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])

pv = R.pv_profile(w)
print("base: mean CF %.4f  kWh/kWac %.0f  kWh/kWp %.0f" % (pv.mean(), pv.sum() / yrs, pv.sum() / yrs / p["dc_ac_ratio"]))
by = pv.groupby(w.index.year).sum() / p["dc_ac_ratio"]
print("kWh/kWp by year: min %.0f (%d) max %.0f (%d) CV %.2f %%" % (by.min(), by.idxmin(), by.max(), by.idxmax(), 100 * by.std() / by.mean()))
print(by.round(0).to_string())

# ---- reproduce the chain step by step ------------------------------------------------------------------
tr = pvlib.tracking.singleaxis(w["zenith"], w["azimuth"], axis_tilt=0.0, axis_azimuth=180.0, max_angle=p["max_angle"], backtrack=True, gcr=p["gcr"])
tilt = tr["surface_tilt"].fillna(0.0); az = tr["surface_azimuth"].fillna(180.0)
dni_extra = pvlib.irradiance.get_extra_radiation(w.index)
am = pvlib.atmosphere.get_relative_airmass(w["zenith"])
poa = pvlib.irradiance.get_total_irradiance(tilt, az, w["zenith"], w["azimuth"], w["dni"], w["ghi"], w["dhi"], dni_extra=dni_extra, airmass=am, albedo=p["albedo"], model="perez").fillna(0.0)
aoi = pvlib.irradiance.aoi(tilt, az, w["zenith"], w["azimuth"])
iam = pvlib.iam.physical(aoi).fillna(0.0)
poa_eff0 = (poa["poa_direct"] * iam + poa["poa_diffuse"] * 0.96).clip(lower=0.0)
S = lambda x: float(np.sum(x)) / 1000.0 / yrs
print("\nGHI %.0f  POA front (Perez) %.0f  tracker gain %.3f" % (S(w.ghi), S(poa.poa_global), S(poa.poa_global) / S(w.ghi)))
print("  POA components: direct %.0f  sky diffuse %.0f  ground-reflected %.0f (%.2f %% of POA)" % (S(poa.poa_direct), S(poa.poa_sky_diffuse), S(poa.poa_ground_diffuse), 100 * S(poa.poa_ground_diffuse) / S(poa.poa_global)))
print("  IAM/diffuse factor: %.3f" % (S(poa_eff0) / S(poa.poa_global)))
tc = pvlib.temperature.faiman(poa["poa_global"], w["t2m"], w["ws10m"].clip(lower=0.5))
def chain(poa_eff, t_cell, bif=p["bifacial_gain"], dcac=p["dc_ac_ratio"]):
    pdc = (poa_eff * (1 + bif) / 1000.0) * (1.0 + p["gamma_pdc"] * (t_cell - 25.0)) * (1 - p["soiling"]) * (1 - p["dc_losses"])
    pac_unclipped = pdc * dcac * p["inverter_eff"]
    pac = np.minimum(pac_unclipped, 1.0) * (1 - p["ac_losses"]) * p["availability"]
    return pdc, pac_unclipped, pac
pdc, pacu, pac = chain(poa_eff0, tc)
print("  check vs module function: max abs diff %.2e" % float((pac - pv).abs().max()))
pdc_notemp = (poa_eff0 * (1 + p["bifacial_gain"]) / 1000.0) * (1 - p["soiling"]) * (1 - p["dc_losses"])
print("  temperature loss (energy-weighted) %.2f %% ; mean cell T weighted by POA %.1f C ; mean (Tcell - Tamb) weighted %.1f C ; at POA>900: Tcell-Tamb mean %.1f C" % (
    100 * (1 - pdc.sum() / pdc_notemp.sum()), float((tc * poa.poa_global).sum() / poa.poa_global.sum()), float(((tc - w.t2m) * poa.poa_global).sum() / poa.poa_global.sum()), float((tc - w.t2m)[poa.poa_global > 900].mean())))
print("  clipping loss %.2f %% of unclipped AC ; hours/yr at clip %.0f" % (100 * (1 - np.minimum(pacu, 1).sum() / pacu.sum()), float((pacu >= 1).sum()) / yrs))
print("  performance ratio vs front POA: %.3f ; vs front POA x(1+bif): %.3f" % (pac.sum() / p["dc_ac_ratio"] / poa.poa_global.sum() * 1000, pac.sum() / p["dc_ac_ratio"] / poa.poa_global.sum() * 1000 / 1.06))

# ---- monthly shape -------------------------------------------------------------------------------------
mon = pd.DataFrame({"kwh_kwp_day": pv.groupby(lm).sum() / yrs / p["dc_ac_ratio"] / days, "cf_ac": pv.groupby(lm).mean(),
                    "poa_day": poa.poa_global.groupby(lm).sum() / yrs / 1000 / days, "ghi_day": w.ghi.groupby(lm).sum() / yrs / 1000 / days,
                    "t_cell_w": (tc * poa.poa_global).groupby(lm).sum() / poa.poa_global.groupby(lm).sum(),
                    "temp_loss_%": 100 * (1 - pdc.groupby(lm).sum() / pdc_notemp.groupby(lm).sum()),
                    "clip_%": 100 * (1 - np.minimum(pacu, 1).groupby(lm).sum() / pacu.groupby(lm).sum()),
                    "ground_refl_%": 100 * poa.poa_ground_diffuse.groupby(lm).sum() / poa.poa_global.groupby(lm).sum()})
mon["pr_front"] = mon.kwh_kwp_day / mon.poa_day
print("\nmonthly:"); print(mon.round(3).to_string())
print("Dec/Jun daily yield ratio: %.3f  (research log: 0.66 [0.62-0.70]); Dec/Jun GHI %.3f ; Dec/Jun POA %.3f" % (mon.kwh_kwp_day[12] / mon.kwh_kwp_day[6], mon.ghi_day[12] / mon.ghi_day[6], mon.poa_day[12] / mon.poa_day[6]))

# ---- alternative cell-temperature models ---------------------------------------------------------------
alts = {}
alts["faiman, 10 m wind (model)"] = tc
alts["faiman, wind scaled to 2 m (x0.72)"] = pvlib.temperature.faiman(poa["poa_global"], w["t2m"], (w["ws10m"] * 0.72).clip(lower=0.5))
alts["pvsyst free-standing U=29, eta 0.215"] = pvlib.temperature.pvsyst_cell(poa["poa_global"], w["t2m"], wind_speed=1.0, u_c=29.0, u_v=0.0, module_efficiency=0.215, alpha_absorption=0.9)
sp = pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"]["open_rack_glass_glass"]
alts["sapm open-rack glass/glass, 10 m wind"] = pvlib.temperature.sapm_cell(poa["poa_global"], w["t2m"], w["ws10m"], **sp)
alts["noct 45 C (ross)"] = w["t2m"] + poa["poa_global"] * (45.0 - 20.0) / 800.0
print("\ncell-temperature model sensitivity (everything else as in the model):")
rows = []
for name, t in alts.items():
    _, _, a = chain(poa_eff0, t)
    dT = float((t - w.t2m)[poa.poa_global > 900].mean())
    dec = a[lm == 12].sum() / pv[lm == 12].sum() - 1; jun = a[lm == 6].sum() / pv[lm == 6].sum() - 1
    rows.append((name, dT, a.sum() / yrs / p["dc_ac_ratio"], 100 * (a.sum() / pv.sum() - 1), 100 * dec, 100 * jun))
print(pd.DataFrame(rows, columns=["model", "Tcell-Tamb at POA>900", "kWh/kWp", "annual %", "Dec %", "Jun %"]).round(2).to_string(index=False))

# ---- row-to-row shading of diffuse and ground-reflected light: infinite_sheds vs open-field transposition -----
from pvlib.bifacial import infinite_sheds
pitch = 2.4 / p["gcr"]
kw = dict(surface_tilt=tilt, surface_azimuth=az, solar_zenith=w["zenith"], solar_azimuth=w["azimuth"], gcr=p["gcr"], height=1.5, pitch=pitch,
          ghi=w["ghi"], dhi=w["dhi"], dni=w["dni"], albedo=p["albedo"], dni_extra=dni_extra)
try:
    isd = infinite_sheds.get_irradiance(model="haydavies", iam_front=1.0, iam_back=1.0, bifaciality=0.8, shade_factor=-0.02, transmission_factor=0.0, **kw)
    hd = pvlib.irradiance.get_total_irradiance(tilt, az, w["zenith"], w["azimuth"], w["dni"], w["ghi"], w["dhi"], dni_extra=dni_extra, airmass=am, albedo=p["albedo"], model="haydavies").fillna(0.0)
    f_front = isd["poa_front"].fillna(0.0); f_back = isd["poa_back"].fillna(0.0)
    print("\ninfinite-sheds (Hay-Davies) vs open-field Hay-Davies, front side: %.0f vs %.0f kWh/m2 -> row-shading/view-factor loss %.2f %%" % (S(f_front), S(hd.poa_global), 100 * (1 - S(f_front) / S(hd.poa_global))))
    print("   open-field Perez front POA %.0f (model) vs open-field Hay-Davies %.0f" % (S(poa.poa_global), S(hd.poa_global)))
    for m in (12, 6):
        print("   month %2d: front loss %.2f %%" % (m, 100 * (1 - f_front[lm == m].sum() / hd.poa_global[lm == m].sum())))
    print("   rear irradiance %.0f kWh/m2 = %.1f %% of front; x bifaciality 0.80 x (1 - 5-10 %% structure shading/mismatch) -> gain %.1f-%.1f %% (model assumes %.1f %% on open-field POA)" % (
        S(f_back), 100 * S(f_back) / S(f_front), 100 * 0.8 * 0.90 * S(f_back) / S(f_front), 100 * 0.8 * 0.95 * S(f_back) / S(f_front), 100 * p["bifacial_gain"]))
    for m in (12, 6):
        print("   month %2d: rear/front %.1f %%" % (m, 100 * f_back[lm == m].sum() / f_front[lm == m].sum()))
    # effective irradiance with in-array geometry: front (in-array) + rear*0.8*0.925, all else unchanged (apply the model IAM ratio)
    eff_ratio = (f_front + 0.8 * 0.925 * f_back) / hd.poa_global.replace(0, np.nan)
    poa_eff_alt = (poa_eff0 * eff_ratio.fillna(0.0))
    _, _, a = chain(poa_eff_alt, tc, bif=0.0)
    print("   in-array front + rear(0.8 bifaciality, 7.5 %% rear losses) instead of open-field x1.06: kWh/kWp %.0f (%.2f %% vs model); Dec %.2f %%, Jun %.2f %%" % (
        a.sum() / yrs / p["dc_ac_ratio"], 100 * (a.sum() / pv.sum() - 1), 100 * (a[lm == 12].sum() / pv[lm == 12].sum() - 1), 100 * (a[lm == 6].sum() / pv[lm == 6].sum() - 1)))
    # combined with pvsyst temperature
    _, _, a2 = chain(poa_eff_alt, alts["pvsyst free-standing U=29, eta 0.215"], bif=0.0)
    print("   ... and PVsyst U=29 cell temperature: kWh/kWp %.0f (%.2f %% vs model); Dec %.2f %%, Jun %.2f %%; AC CF %.3f" % (
        a2.sum() / yrs / p["dc_ac_ratio"], 100 * (a2.sum() / pv.sum() - 1), 100 * (a2[lm == 12].sum() / pv[lm == 12].sum() - 1), 100 * (a2[lm == 6].sum() / pv[lm == 6].sum() - 1), a2.mean()))
    np.save("/home/user/TemporalGraphRAG/egypt_solar_h2/verify/resource/pv_alt_inarray_pvsyst.npy", a2.values)
except Exception as e:
    import traceback; traceback.print_exc()

# ---- sensitivity of PV yield to the DNI target (GHI fixed) --------------------------------------------
wr = R.load_weather("pvgis", calibrate=False).copy()
cz = np.cos(np.radians(wr.zenith)).clip(lower=0)
for tgt in (2320.0, 2500.0, 2744.0):
    x = wr.copy()
    kd = tgt / (x.dni.sum() / 1000 / yrs); bhi = (x.dni * cz).sum() / 1000 / yrs * kd; kh = (R.GHI_TARGET - bhi) / (x.dhi.sum() / 1000 / yrs)
    x["dni"] *= kd; x["dhi"] *= kh; x["ghi"] = x.dhi + x.dni * cz; x["t2m"] = x["t2m"]  # t2m already has +1 in load_weather
    a = R.pv_profile(x)
    print("DNI target %.0f (GHI 2370, k_dhi %.3f): kWh/kWp %.0f (%.2f %% vs base)  Dec kWh/kWp/d %.2f" % (tgt, kh, a.sum() / yrs / 1.25, 100 * (a.sum() / pv.sum() - 1), a[lm == 12].sum() / yrs / 1.25 / 31))
# raw SARAH-3 (repaired, uncalibrated) and NASA
a = R.pv_profile(wr); print("uncalibrated SARAH-3 (GHI %.0f, DNI %.0f): kWh/kWp %.0f (%.2f %%)" % (wr.ghi.sum() / 1000 / yrs, wr.dni.sum() / 1000 / yrs, a.sum() / yrs / 1.25, 100 * (a.sum() / pv.sum() - 1)))
wn = R.load_weather("nasa"); a = R.pv_profile(wn); lmn = (wn.index + pd.Timedelta(hours=2)).month
print("NASA raw (GHI %.0f, DNI %.0f, T mean %.1f): kWh/kWp %.0f (%.2f %%), AC CF %.3f, Dec %.2f Jun %.2f kWh/kWp/d" % (wn.ghi.sum() / 1000 / yrs, wn.dni.sum() / 1000 / yrs, wn.t2m.mean(), a.sum() / yrs / 1.25, 100 * (a.sum() / pv.sum() - 1), a.mean(), a[lmn == 12].sum() / yrs / 1.25 / 31, a[lmn == 6].sum() / yrs / 1.25 / 30))
# research-log style settings on the model weather: 5 % bifacial, 6.5 % DC loss
a = R.pv_profile(w, bifacial_gain=0.05, dc_losses=0.065); print("model weather with research-log loss stack (bif 5 %%, DC loss 6.5 %%): kWh/kWp %.0f, AC CF %.3f" % (a.sum() / yrs / 1.25, a.mean()))
# DC/AC variants for clipping
for r in (1.2, 1.25, 1.3):
    a = R.pv_profile(w, dc_ac_ratio=r); print("DC/AC %.2f: AC CF %.4f kWh/kWp %.0f" % (r, a.mean(), a.sum() / yrs / r))
