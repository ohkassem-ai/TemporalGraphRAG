"""Cross-check the reanalysis wind behind the Benban and Ras Ghareb wind farms against two other sources.

    python verify/wind/xcheck.py ERA5_DIR GWA_DIR        (from the project directory)

ERA5_DIR: hourly ERA5 at the model's two NASA POWER points, 2005-2023, from the Open-Meteo archive API, one file per
          site and five-year block, <site>_<first year>.json with site benban (24.45 N 32.72 E) or rasghareb
          (28.35 N 33.00 E):
          https://archive-api.open-meteo.com/v1/archive?latitude=..&longitude=..&start_date=..&end_date=..
              &hourly=wind_speed_10m,wind_speed_100m,wind_direction_100m,temperature_2m,surface_pressure
              &wind_speed_unit=ms&models=era5&timezone=GMT
GWA_DIR:  Global Wind Atlas v4 country rasters for Egypt, mean wind speed at 10, 50 and 100 m and the IEC class 2
          capacity factor: https://globalwindatlas.info/api/gis/country/EGY/wind-speed/100 (and /50, /10,
          /capacity-factor_IEC2), saved as EGY_ws_100m.tif, EGY_ws_50m.tif, EGY_ws_10m.tif, EGY_capacity-factor_IEC2.tif.
Neither download is committed (about 15 MB and 250 MB). Writes verify/wind/xcheck.json.

Method. The model takes NASA POWER (MERRA-2) wind at 10 and 50 m, carries it to hub height with each hour's own
shear, and multiplies it by a site factor `speed_scale`. Ras Ghareb's factor, 1.0, is checked against what the
Gulf of Suez farms are expected to deliver (Suez Wind 1.1 GW, 44.6 %). Benban has no farm and no public
measurement, so its factor can only be set from other models:
  absolute   - the factor that gives each source's own 100 m mean speed at Benban;
  ratio      - each source's Benban/Ras Ghareb ratio of 100 m speeds, applied to the checked Ras Ghareb level, which
               takes out a bias the source has at both sites alike.
"""
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.getcwd())
import wind_resource as W          # noqa: E402

ERA_DIR, GWA_DIR = sys.argv[1], sys.argv[2]
POINTS = {"benban": (24.45, 32.72, "benban"), "ras_ghareb": (28.35, 33.00, "rasghareb")}


def era5(tag):
    fr = []
    for f in sorted(glob.glob(os.path.join(ERA_DIR, f"{tag}_*.json"))):
        h = json.load(open(f))["hourly"]
        fr.append(pd.DataFrame({k: h[k] for k in h if k != "time"}, index=pd.to_datetime(h["time"], utc=True)))
    return pd.concat(fr).sort_index()


def gwa(lat, lon):
    import rasterio
    from rasterio.windows import Window
    out = {}
    for key, f in (("ws10", "EGY_ws_10m.tif"), ("ws50", "EGY_ws_50m.tif"), ("ws100", "EGY_ws_100m.tif"),
                   ("cf_iec2", "EGY_capacity-factor_IEC2.tif")):
        with rasterio.open(os.path.join(GWA_DIR, f)) as r:
            row, col = r.index(lon, lat)
            win = r.read(1, window=Window(col - 20, row - 20, 41, 41))      # 250 m cells: about +-5 km
            v = win[np.isfinite(win)]
            out[key] = float(win[20, 20])
            out[key + "_box_p10_p90"] = [float(np.percentile(v, 10)), float(np.percentile(v, 90))]
    return out


res = {}
for site, (lat, lon, tag) in POINTS.items():
    w, e = W.load_wind(site), era5(tag)
    idx = w.index.intersection(e.index)
    w, e = w.loc[idx], e.loc[idx]
    ws10, ws50 = w["ws10m"].clip(lower=0.3), w["ws50m"].clip(lower=0.0)
    alpha = (np.log(ws50.clip(lower=0.3) / ws10) / np.log(5.0)).clip(*W.ALPHA_CLIP)
    m100 = ws50 * 2.0 ** alpha                     # MERRA-2 carried to 100 m the model's way, before the site factor
    loc = (idx + pd.Timedelta(hours=2)).hour
    g = gwa(lat, lon)
    r = dict(hours=int(len(idx)), first=str(idx[0]), last=str(idx[-1]),
             merra2=dict(ws10=float(ws10.mean()), ws50=float(ws50.mean()), ws100=float(m100.mean())),
             era5=dict(ws10=float(e["wind_speed_10m"].mean()), ws100=float(e["wind_speed_100m"].mean()),
                       hourly_corr_100m_with_merra2=float(np.corrcoef(m100, e["wind_speed_100m"])[0, 1])),
             gwa=g, model=dict(speed_scale=W.SITE_WIND[site]["speed_scale"], hub_m=W.SITE_WIND[site]["hub_m"],
                               specific_power=W.SITE_WIND[site]["specific_power"],
                               net_cf=float(W.wind_profile(site).loc[idx].mean())),
             by_local_hour_100m=dict(merra2=m100.groupby(loc).mean().round(2).tolist(),
                                     era5=e["wind_speed_100m"].groupby(loc).mean().round(2).tolist()))
    r["model"]["ws100"] = r["model"]["speed_scale"] * r["merra2"]["ws100"]
    res[site] = r

b, rg = res["benban"], res["ras_ghareb"]
k_rg = rg["model"]["speed_scale"]
scales = {
    "MERRA-2 as it is": 1.0,
    "Global Wind Atlas, absolute": b["gwa"]["ws100"] / b["merra2"]["ws100"],
    "ERA5, absolute": b["era5"]["ws100"] / b["merra2"]["ws100"],
    "ERA5, ratio to Ras Ghareb": (b["era5"]["ws100"] / rg["era5"]["ws100"]) * rg["merra2"]["ws100"] * k_rg / b["merra2"]["ws100"],
    "Global Wind Atlas, ratio to Ras Ghareb": (b["gwa"]["ws100"] / rg["gwa"]["ws100"]) * rg["merra2"]["ws100"] * k_rg / b["merra2"]["ws100"],
}
# what each source says about Ras Ghareb itself, against the level its farms are expected to deliver
rg_scales = {"Global Wind Atlas": rg["gwa"]["ws100"] / rg["merra2"]["ws100"], "ERA5": rg["era5"]["ws100"] / rg["merra2"]["ws100"]}
out = dict(sites=res,
           benban_scales={k: dict(speed_scale=v, ws100=v * b["merra2"]["ws100"], net_cf=float(W.wind_profile("benban", speed_scale=v).mean()))
                          for k, v in scales.items()},
           ras_ghareb_scales={k: dict(speed_scale=v, ws100=v * rg["merra2"]["ws100"], net_cf=float(W.wind_profile("ras_ghareb", speed_scale=v).mean()))
                              for k, v in rg_scales.items()},
           benban_cf_at={f"{k:.2f}": float(W.wind_profile("benban", speed_scale=k).mean()) for k in (0.70, 0.78, 0.82, 0.89, 1.0)},
           ratios_benban_to_ras_ghareb_100m=dict(merra2=b["merra2"]["ws100"] / rg["merra2"]["ws100"],
                                                 era5=b["era5"]["ws100"] / rg["era5"]["ws100"],
                                                 gwa=b["gwa"]["ws100"] / rg["gwa"]["ws100"]))
json.dump(out, open(os.path.join("verify", "wind", "xcheck.json"), "w"), indent=1)
for k, v in out["benban_scales"].items():
    print(f"{k:42s} scale {v['speed_scale']:.3f}  100 m {v['ws100']:.2f} m/s  net CF {v['net_cf']:.3f}")
for k, v in out["ras_ghareb_scales"].items():
    print(f"Ras Ghareb, {k:30s} scale {v['speed_scale']:.3f}  100 m {v['ws100']:.2f} m/s  net CF {v['net_cf']:.3f}")
print(out["benban_cf_at"], out["ratios_benban_to_ras_ghareb_100m"])
