"""Hourly solar resource and production profiles for the Benban (Aswan) site, 2005-2023.

Turns the PVGIS-SARAH3 weather table into
  * pv_cf      : AC output of single-axis-tracked bifacial PV per MWac of inverter rating (0..1)
  * csp_q      : heat delivered by a molten-salt tower receiver per MWt of receiver design rating (0..~1.05)
  * t_amb, ws  : ambient temperature and wind for turbine / power-cycle corrections

The PV chain uses pvlib (solar position, backtracking tracker, Perez transposition, Faiman cell temperature).
The tower uses a compact physical model: field optical efficiency versus solar elevation, a receiver with
absorption + constant thermal loss, minimum turndown, flux limit and a daily start-up energy charge.
"""
from __future__ import annotations

import functools
import os

import numpy as np
import pandas as pd
import pvlib

HERE = os.path.dirname(os.path.abspath(__file__))
LAT, LON, ALT = 24.45, 32.72, 141.0
UTC_OFFSET_H = 2  # Egypt standard time; daylight-saving shifts are ignored
# Sites. Benban is the base case. Ras Ghareb (west coast of the Gulf of Suez) is the wind and salt-cavern site: its
# PVGIS series is calibrated with Benban's correction factors (no ground data there), and its reanalysis temperature
# is used as it is.
SITES = {
    "benban": dict(lat=LAT, lon=LON, alt=ALT, temp_bias=1.0,
                   files={"pvgis": "benban_hourly_2005_2023.csv.gz", "nasa": "benban_nasa_hourly_2005_2023.csv.gz"}),
    "ras_ghareb": dict(lat=28.30, lon=32.90, alt=258.0, temp_bias=0.0,
                       files={"pvgis": "rasghareb_hourly_2005_2023.csv.gz", "nasa": "rasghareb_nasa_hourly_2005_2023.csv.gz"}),
}


# ----------------------------------------------------------------------------------------------------------
# Weather
# ----------------------------------------------------------------------------------------------------------
# Long-term resource the model is calibrated to (bankable-style values for Benban / Kom Ombo):
#   GHI 2,370 kWh/m2/yr  (Global Solar Atlas 2,366; NASA POWER 2,381; Benban ESIA 2,300-2,400)
#   DNI 2,500 kWh/m2/yr  (ground data 2,480-2,570; NASA POWER 2,320; raw PVGIS-SARAH3 2,744)
# Raw SARAH-3 is 4.6 % (GHI) and 9.8 % (DNI) above these, mainly because its aerosol climatology under-
# represents desert dust, so the hourly series is scaled: DNI by a constant, diffuse by a constant, and GHI is
# re-closed. Hour-to-hour and day-to-day variability of the satellite record is preserved.
GHI_TARGET = 2370.0
DNI_TARGET = 2500.0
TEMP_BIAS_C = 1.0      # reanalysis is about 1 degC cooler than the Aswan airport normals


@functools.lru_cache(maxsize=8)
def load_weather(source: str = "pvgis", calibrate: bool = True, site: str = "benban") -> pd.DataFrame:
    """Hourly weather 2005-2023 with satellite data gaps repaired and (optionally) calibrated.

    source = "pvgis": PVGIS-SARAH3 (5 km satellite retrieval, instantaneous values at hh:08 UTC).
    source = "nasa":  NASA POWER (CERES, ~1 degree) hourly means; used raw as a pessimistic stress test.

    SARAH-3 has missing satellite slots (whole days of zeros, or every other hour zero in Jan 2009). Any hour
    with the sun more than 5 degrees above the horizon and GHI == 0 is physically impossible and is treated as
    missing. Missing hours are rebuilt from the clear-sky index of the nearest valid daylight hours (same day
    when possible, otherwise the same clock hour of the neighbouring day), so that they neither create fake
    blackouts nor fake perfect days.
    """
    S = SITES[site]
    fname = S["files"][source]
    df = pd.read_csv(os.path.join(HERE, "data", fname), parse_dates=["time_utc"])
    df = df.set_index("time_utc")
    loc = pvlib.location.Location(S["lat"], S["lon"], tz="UTC", altitude=S["alt"])
    sp = loc.get_solarposition(df.index)
    df["zenith"] = sp["apparent_zenith"].values
    df["azimuth"] = sp["azimuth"].values
    cs = loc.get_clearsky(df.index, model="ineichen", solar_position=sp)
    day = df["zenith"] < 85.0
    missing = day & (df["ghi"] <= 0.0)
    df["gap"] = missing
    cz = np.cos(np.radians(df["zenith"])).clip(lower=0.0)

    if missing.any():
        k = pd.DataFrame(index=df.index)
        for col in ("ghi", "dni", "dhi"):
            k[col] = (df[col] / cs[col].clip(lower=20.0)).where(day & ~missing)
        # 1) interpolate across short gaps inside a day (<= 3 h), 2) otherwise take the same clock hour from
        #    the previous / next valid day.
        k_fill = k.interpolate(limit=3, limit_area="inside").where(day)
        hod = df.index.hour
        for col in k.columns:
            s = k_fill[col].copy()
            need = day & s.isna()
            if need.any():
                by_hour = s.groupby(hod).transform(lambda x: x.ffill().bfill())
                s[need] = by_hour[need]
            k_fill[col] = s
        for col in ("dni", "dhi"):
            rebuilt = (k_fill[col] * cs[col].clip(lower=20.0)).clip(lower=0.0)
            df.loc[missing, col] = rebuilt[missing]
        df.loc[missing, "ghi"] = df.loc[missing, "dhi"] + df.loc[missing, "dni"] * cz[missing]

    if calibrate and source == "pvgis":
        years = df.index.year.nunique()
        if site == "benban":
            k_dni = DNI_TARGET / (df["dni"].sum() / 1000.0 / years)
            bhi = (df["dni"] * cz).sum() / 1000.0 / years * k_dni
            k_dhi = (GHI_TARGET - bhi) / (df["dhi"].sum() / 1000.0 / years)
        else:                     # no ground data: the satellite's dust bias is taken to be the same as at Benban
            ref = load_weather("pvgis", True, "benban").attrs
            k_dni, k_dhi = ref["k_dni"], ref["k_dhi"]
        df["dni"] *= k_dni
        df["dhi"] *= k_dhi
        df["ghi"] = df["dhi"] + df["dni"] * cz
        df.attrs["k_dni"], df.attrs["k_dhi"] = float(k_dni), float(k_dhi)
    df["t2m"] = df["t2m"] + (TEMP_BIAS_C if site == "benban" else S["temp_bias"])
    df["cs_dni"] = cs["dni"].values
    df["local_hour"] = (df.index + pd.Timedelta(hours=UTC_OFFSET_H)).hour
    df["year"] = df.index.year
    return df


# ----------------------------------------------------------------------------------------------------------
# PV
# ----------------------------------------------------------------------------------------------------------
PV_DEFAULTS = dict(
    dc_ac_ratio=1.25,        # MWdc per MWac of inverter
    gcr=0.35,                # ground coverage ratio of tracker rows
    max_angle=60.0,
    albedo=0.30,             # light desert sand
    bifacial_gain=0.06,      # net energy gain of bifacial modules on trackers over desert sand
    gamma_pdc=-0.0029,       # /degC, n-type TOPCon
    soiling=0.03,            # Benban practice: dry cleaning a few times a month (daily robots ~1 %)
    dc_losses=0.055,         # mismatch, DC wiring, first-year LID (1 %), module quality, tracker availability
    inverter_eff=0.985,
    ac_losses=0.015,         # MV/HV transformers and line to the delivery point
    availability=0.99,
)


def pv_profile(weather: pd.DataFrame | None = None, **overrides) -> pd.Series:
    """AC energy at the delivery point per MWac of inverter rating, each hour (fraction 0..~0.97)."""
    p = {**PV_DEFAULTS, **overrides}
    w = load_weather() if weather is None else weather
    tr = pvlib.tracking.singleaxis(w["zenith"], w["azimuth"], axis_tilt=0.0, axis_azimuth=180.0,
                                   max_angle=p["max_angle"], backtrack=True, gcr=p["gcr"])
    surf_tilt = tr["surface_tilt"].fillna(0.0)
    surf_az = tr["surface_azimuth"].fillna(180.0)
    dni_extra = pvlib.irradiance.get_extra_radiation(w.index)
    am = pvlib.atmosphere.get_relative_airmass(w["zenith"])
    poa = pvlib.irradiance.get_total_irradiance(surf_tilt, surf_az, w["zenith"], w["azimuth"],
                                                w["dni"], w["ghi"], w["dhi"], dni_extra=dni_extra,
                                                airmass=am, albedo=p["albedo"], model="perez")
    aoi = pvlib.irradiance.aoi(surf_tilt, surf_az, w["zenith"], w["azimuth"])
    iam = pvlib.iam.physical(aoi)
    poa_eff = (poa["poa_direct"].fillna(0.0) * iam.fillna(0.0)
               + poa["poa_diffuse"].fillna(0.0) * 0.96).clip(lower=0.0)
    poa_eff = poa_eff * (1.0 + p["bifacial_gain"])
    t_cell = pvlib.temperature.faiman(poa["poa_global"].fillna(0.0), w["t2m"], w["ws10m"].clip(lower=0.5))
    p_dc = (poa_eff / 1000.0) * (1.0 + p["gamma_pdc"] * (t_cell - 25.0))        # per unit of DC nameplate
    p_dc = p_dc * (1.0 - p["soiling"]) * (1.0 - p["dc_losses"])
    p_ac = np.minimum(p_dc * p["dc_ac_ratio"] * p["inverter_eff"], 1.0)             # per MWac, clipped
    p_ac = p_ac * (1.0 - p["ac_losses"]) * p["availability"]
    return p_ac.clip(lower=0.0).rename("pv_cf")


# ----------------------------------------------------------------------------------------------------------
# CSP tower (heliostat field + receiver)
# ----------------------------------------------------------------------------------------------------------
# Field optical efficiency (cosine, shading/blocking, atmospheric attenuation, spillage, reflectance x
# cleanliness) of a surround field versus solar elevation. Shape follows SolarPILOT/SAM efficiency maps for
# ~100 MWe surround fields at 25-35 deg latitude; level is set by `eta_opt_design`.
_ELEV = np.array([0.0, 5.0, 10.0, 15.0, 20.0, 30.0, 45.0, 60.0, 75.0, 90.0])
_REL = np.array([0.00, 0.36, 0.58, 0.72, 0.81, 0.90, 0.965, 0.99, 1.00, 1.00])

CSP_DEFAULTS = dict(
    dni_design=900.0,          # W/m2 (P95 of calibrated daylight DNI)
    eta_opt_design=0.628,      # gives 2.0 m2 of heliostat per kWt of receiver design power (SAM/SolarPILOT layouts)
    absorptance=0.94,
    rec_loss_frac=0.055,       # receiver thermal loss as a fraction of design incident power (constant in W)
    min_turndown=0.25,         # receiver minimum thermal output / design
    max_overdesign=1.0,        # heliostats defocus above this multiple of design incident power
    startup_hours=0.5,         # receiver start-up energy each operating day, in hours of min-turndown output
    availability=0.94,         # calibrated so annual heat to salt = 0.44 x DNI on aperture (SAM run at Benban)
    stow_wind=13.0,            # m/s at 10 m (hourly mean) above which heliostats stow
)


def csp_design_factors(**overrides) -> dict:
    p = {**CSP_DEFAULTS, **overrides}
    eta_rec_des = p["absorptance"] - p["rec_loss_frac"]
    w_per_m2 = p["dni_design"] * p["eta_opt_design"] * eta_rec_des        # receiver output per m2 of mirror
    return dict(eta_rec_design=eta_rec_des, mirror_m2_per_mwt=1e6 / w_per_m2)


def csp_profile(weather: pd.DataFrame | None = None, **overrides) -> pd.Series:
    """Receiver thermal output per MWt of receiver design rating, each hour."""
    p = {**CSP_DEFAULTS, **overrides}
    w = load_weather() if weather is None else weather
    elev = (90.0 - w["zenith"]).clip(lower=0.0)
    rel_opt = np.interp(elev, _ELEV, _REL)
    # incident power on the receiver relative to design incident power
    inc = (w["dni"] / p["dni_design"]) * rel_opt
    inc = np.minimum(inc, p["max_overdesign"])
    eta_rec_des = p["absorptance"] - p["rec_loss_frac"]
    q = (p["absorptance"] * inc - p["rec_loss_frac"]) / eta_rec_des         # per unit of design output
    q = np.where(q >= p["min_turndown"], q, 0.0)
    q = np.where(w["ws10m"].values > p["stow_wind"], 0.0, q)
    q = pd.Series(q, index=w.index)
    # daily start-up energy: remove `startup_hours` x min_turndown from the first operating hours of each day
    su = p["startup_hours"] * p["min_turndown"]
    day_id = (w.index + pd.Timedelta(hours=UTC_OFFSET_H)).floor("D")
    cum = q.groupby(day_id).cumsum()
    q = (cum - su).clip(lower=0.0).groupby(day_id).diff().fillna((cum - su).clip(lower=0.0)).clip(lower=0.0)
    return (q * p["availability"]).rename("csp_q")


def gt_derate(t_amb: np.ndarray, t_iso: float = 15.0, slope_per_c: float = 0.009,
              inlet_cooling_to: float | None = None, floor: float = 0.6) -> np.ndarray:
    """Aeroderivative output relative to ISO rating versus compressor-inlet temperature.

    LM6000-class machines lose roughly 0.8-1.0 % of output per degC above ~10-15 degC. `inlet_cooling_to`
    caps the inlet temperature (chiller) when given.
    """
    t = np.asarray(t_amb, dtype=float)
    if inlet_cooling_to is not None:
        t = np.minimum(t, inlet_cooling_to)
    return np.clip(1.0 - slope_per_c * np.maximum(t - t_iso, 0.0), floor, 1.0)


def year_slice(series: pd.Series, year: int) -> np.ndarray:
    """Values for one calendar year in local-time order, exactly 8,760 h.

    Leap years lose their last day; the first year of the record lacks its first two local (night) hours,
    which are padded with the first available value.
    """
    local = series.copy()
    local.index = series.index + pd.Timedelta(hours=UTC_OFFSET_H)
    v = local[local.index.year == year].values
    if len(v) < 8760:
        v = np.concatenate([np.repeat(v[:1], 8760 - len(v)), v])
    return v[:8760]


if __name__ == "__main__":
    w = load_weather()
    print("gap hours repaired:", int(w["gap"].sum()))
    ann = w.groupby("year")[["ghi", "dni"]].sum() / 1000.0
    print("annual GHI mean %.0f  DNI mean %.0f kWh/m2" % (ann.ghi.mean(), ann.dni.mean()))
    pv = pv_profile(w)
    cs = csp_profile(w)
    yr = pd.DataFrame({"pv_cf": pv.groupby(w["year"]).mean(), "csp_q": cs.groupby(w["year"]).mean()})
    yr["pv_kwh_per_kwp"] = pv.groupby(w["year"]).sum() / PV_DEFAULTS["dc_ac_ratio"]
    print("calibration factors:", w.attrs)
    print(yr.round(4).to_string())
    f = csp_design_factors()
    print("mirror m2 per MWt:", round(f["mirror_m2_per_mwt"]), " annual receiver heat per m2: %.0f kWh" %
          (cs.groupby(w["year"]).sum().mean() * 1000.0 / f["mirror_m2_per_mwt"]))
    print("annual field->receiver efficiency vs DNI: %.3f" %
          (cs.groupby(w["year"]).sum().mean() * 1000.0 / f["mirror_m2_per_mwt"] / ann.dni.mean()))
    m = pd.DataFrame({"pv": pv, "csp": cs, "m": (w.index + pd.Timedelta(hours=2)).month}).groupby("m").mean()
    print(m.round(3).T.to_string())
