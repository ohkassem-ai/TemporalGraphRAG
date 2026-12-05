"""Hourly wind-farm output per MW of installed capacity, 2005-2023, for the Benban and Ras Ghareb sites.

Wind data: NASA POWER hourly point data (MERRA-2 reanalysis, 0.5 x 0.625 degree grid): wind speed at 10 m and
50 m, air temperature at 2 m and surface pressure (data/<site>_wind_nasa_2005_2023.csv.gz, built by
build_wind.py). verify/wind/xcheck.py compares it with ERA5 at 100 m and the Global Wind Atlas v4 at both sites.

Chain, each hour:
  1. hub-height speed: the 50 m speed extrapolated with that hour's own shear exponent, alpha = ln(ws50/ws10)/ln 5,
     clipped to 0-0.30 (night-time stable layers give 0.3 and more; daytime mixing about 0.07),
  2. a site speed factor `speed_scale` (calibration, see SITE_WIND),
  3. air-density correction to an equivalent standard-density speed, v (rho / 1.225)^(1/3) (IEC 61400-12),
  4. a generic modern turbine power curve set by its specific power (W per m2 of rotor), electrical power
     coefficient 0.44 below rated, cut-in 3 m/s, cut-out 25 m/s, smoothed with a Gaussian spread of
     0.6 + 0.1 v m/s for turbulence and the spread of speeds across a wind farm,
  5. losses: wakes 8 %, electrical 2.5 %, availability 3 %, blade erosion, high-temperature derating and
     other performance losses 2 %: 14.7 % in all.
"""
from __future__ import annotations

import functools
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))

# Per site: data file, turbine class and calibration. speed_scale multiplies the reanalysis hub-height speed.
SITE_WIND = {
    # Upper Egypt: low specific power (class III / S, e.g. 6 MW with a 180 m rotor), 120 m hub. No wind farm or public
    # measurement exists near Benban. 0.89 of MERRA-2 gives 6.97 m/s at 100 m, the Global Wind Atlas v4 figure; ERA5 at
    # 100 m gives 0.76. The atlas puts Ras Ghareb 27 % above the level its farms deliver, and held to that level the
    # atlas and ERA5 put Benban at 0.70 and 0.82 (verify/wind/xcheck.py), so 0.89 is the top of the range; 0.70, 0.78
    # and 1.0 are tested. The night-time wind it relies on needs a measurement campaign.
    "benban": dict(file="benban_wind_nasa_2005_2023.csv.gz", hub_m=120.0, specific_power=230.0, speed_scale=0.89),
    # Gulf of Suez, west coast near Ras Ghareb: the turbines being built there are 7.2-7.8 MW with 182 m rotors on 110 m
    # hubs (277-300 W/m2). MERRA-2 as it is gives a 45.0 % net capacity factor, in line with the 1.1 GW Suez Wind farm's
    # expected "more than 4,300 GWh" a year (44.6 %), so speed_scale stays 1.0. One environmental summary for a farm
    # 28 km west of Ras Ghareb gives an average wind speed of 9.5 m/s (height not stated): speed_scale 1.15 is tested.
    "ras_ghareb": dict(file="rasghareb_wind_nasa_2005_2023.csv.gz", hub_m=110.0, specific_power=300.0, speed_scale=1.0),
}
LOSSES = dict(wake=0.08, electrical=0.025, availability=0.03, performance=0.02)
CP_ELEC = 0.44
CUT_IN, CUT_OUT = 3.0, 25.0
ALPHA_CLIP = (0.0, 0.30)
RHO0 = 1.225


# ERA5 alternative (wind_source = "era5"): ERA5's own hourly wind at 10 and 100 m (data/<site>_wind_era5_2005_2023.csv.gz,
# built by verify/wind/build_era5.py), carried to hub height with each hour's own 10-100 m shear and multiplied by
# ERA5_SCALE: the ratio of MERRA-2 to ERA5 mean 100 m speed at Ras Ghareb (8.115 / 7.522), which holds ERA5 to the
# Ras Ghareb level the Gulf of Suez farms are expected to deliver. At Benban this is the "ERA5, held to the Ras Ghareb
# level" estimate of verify/wind/xcheck.py, with ERA5's weaker night-time wind instead of MERRA-2's.
ERA5_FILE = {"benban": "benban_wind_era5_2005_2023.csv.gz", "ras_ghareb": "rasghareb_wind_era5_2005_2023.csv.gz"}
ERA5_SCALE = 8.1146 / 7.5220


@functools.lru_cache(maxsize=4)
def load_wind(site: str, source: str = "merra2") -> pd.DataFrame:
    f = SITE_WIND[site]["file"] if source == "merra2" else ERA5_FILE[site]
    df = pd.read_csv(os.path.join(HERE, "data", f), parse_dates=["time_utc"]).set_index("time_utc")
    return df


def power_curve(specific_power: float, v: np.ndarray) -> np.ndarray:
    """Single-turbine output per unit of rating at standard air density (no smoothing)."""
    p = 0.5 * RHO0 * CP_ELEC * v ** 3 / specific_power
    p = np.where((v >= CUT_IN) & (v < CUT_OUT), np.minimum(p, 1.0), 0.0)
    return p


@functools.lru_cache(maxsize=8)
def farm_curve(specific_power: float):
    """Smoothed wind-farm power curve on a 0.05 m/s grid (before losses)."""
    v = np.arange(0.0, 35.0, 0.05)
    base = power_curve(specific_power, v)
    out = np.empty_like(v)
    for i, vi in enumerate(v):
        s = 0.6 + 0.1 * vi
        w = np.exp(-0.5 * ((v - vi) / s) ** 2)
        out[i] = np.sum(w * base) / np.sum(w)
    return v, out


def hub_speed(site: str, speed_scale: float | None = None, source: str = "merra2") -> pd.Series:
    """Hub-height speed. speed_scale: the site factor for MERRA-2; for ERA5 a multiplier on ERA5_SCALE."""
    cfg = SITE_WIND[site]
    w = load_wind(site, source)
    ws10 = w["ws10m"].clip(lower=0.3)
    if source == "era5":
        ws100 = w["ws100m"].clip(lower=0.0)
        alpha = (np.log(ws100.clip(lower=0.3) / ws10) / np.log(10.0)).clip(*ALPHA_CLIP)
        k = ERA5_SCALE * (1.0 if speed_scale is None else speed_scale)
        return (ws100 * (cfg["hub_m"] / 100.0) ** alpha * k).rename("ws_hub")
    ws50 = w["ws50m"].clip(lower=0.0)
    alpha = (np.log(ws50.clip(lower=0.3) / ws10) / np.log(5.0)).clip(*ALPHA_CLIP)
    k = cfg["speed_scale"] if speed_scale is None else speed_scale
    return (ws50 * (cfg["hub_m"] / 50.0) ** alpha * k).rename("ws_hub")


def wind_profile(site: str, speed_scale: float | None = None, specific_power: float | None = None,
                 losses: dict | None = None, source: str = "merra2") -> pd.Series:
    """Net AC output at the delivery point per MW of installed wind capacity, each UTC hour (0..~0.85)."""
    cfg = SITE_WIND[site]
    w = load_wind(site, source)
    v = hub_speed(site, speed_scale, source)
    rho = w["ps_kpa"] * 1000.0 / (287.05 * (w["t2m"] + 273.15)) * np.exp(-cfg["hub_m"] / 8500.0)
    v_eq = v * (rho / RHO0) ** (1.0 / 3.0)
    grid, curve = farm_curve(specific_power or cfg["specific_power"])
    p = np.interp(v_eq.values, grid, curve)
    loss = 1.0
    for x in (losses or LOSSES).values():
        loss *= 1.0 - x
    return pd.Series(p * loss, index=w.index, name="wind_cf")


if __name__ == "__main__":
    for s in SITE_WIND:
        cf = wind_profile(s)
        loc = cf.index + pd.Timedelta(hours=2)
        print(f"{s}: hub speed {hub_speed(s).mean():.2f} m/s  net CF {cf.mean():.3f}")
        print("  by year:", cf.groupby(loc.year).mean().round(3).tolist())
        print("  by month:", cf.groupby(loc.month).mean().round(2).tolist())
        print("  by local hour:", cf.groupby(loc.hour).mean().round(2).tolist())
