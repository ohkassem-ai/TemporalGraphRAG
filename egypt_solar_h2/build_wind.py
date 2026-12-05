"""Convert raw downloads for the wind cases into compact hourly tables in data/.

    python build_wind.py RAW_DIR

RAW_DIR holds (not committed, about 60 MB):
  nasa_benban/power_YYYY.json   NASA POWER hourly point, 24.45 N 32.72 E: WS10M, WS50M, WD50M, T2M, PS
  nasa_suez/power_YYYY.json     NASA POWER hourly point, 28.35 N 33.00 E (Ras Ghareb, Gulf of Suez coast): the same plus
                                ALLSKY_SFC_SW_DWN, ALLSKY_SFC_SW_DNI, ALLSKY_SFC_SW_DIFF
  pvgis_suez/pvgis_hor.json, pvgis_2ax.json
                                PVGIS v5.3 seriescalc, PVGIS-SARAH3, 28.30 N 32.90 E, 2005-2023, horizontal plane and
                                two-axis tracking plane with components (as build_resource.py for Benban)
Writes:
  data/benban_wind_nasa_2005_2023.csv.gz, data/rasghareb_wind_nasa_2005_2023.csv.gz   (time_utc, ws10m, ws50m, wd50m, t2m, ps_kpa)
  data/rasghareb_hourly_2005_2023.csv.gz        (PVGIS-SARAH3 solar, as data/benban_hourly_2005_2023.csv.gz)
  data/rasghareb_nasa_hourly_2005_2023.csv.gz   (NASA POWER solar, as data/benban_nasa_hourly_2005_2023.csv.gz)
"""
import glob
import json
import sys

import numpy as np
import pandas as pd

raw = sys.argv[1]
GZ = {"method": "gzip", "compresslevel": 9}


def nasa(folder: str, params: dict) -> pd.DataFrame:
    frames = []
    for f in sorted(glob.glob(f"{raw}/{folder}/power_*.json")):
        p = json.load(open(f))["properties"]["parameter"]
        first = next(iter(params))
        idx = pd.to_datetime(list(p[first].keys()), format="%Y%m%d%H", utc=True)
        frames.append(pd.DataFrame({out: list(p[src].values()) for src, out in params.items()}, index=idx))
    df = pd.concat(frames).sort_index()
    df = df.where(df > -900.0)
    print(folder, "missing values:", df.isna().sum().to_dict())
    return df


WIND = {"WS10M": "ws10m", "WS50M": "ws50m", "WD50M": "wd50m", "T2M": "t2m", "PS": "ps_kpa"}
for folder, out in (("nasa_benban", "benban"), ("nasa_suez", "rasghareb")):
    w = nasa(folder, WIND).interpolate().bfill().ffill()
    w.index.name = "time_utc"
    w.round(2).to_csv(f"data/{out}_wind_nasa_2005_2023.csv.gz", compression=GZ)
    print(out, "wind rows", len(w), "mean ws50m %.2f" % w["ws50m"].mean())

# NASA POWER solar at Ras Ghareb (stress test), same treatment as build_nasa.py
s = nasa("nasa_suez", {"ALLSKY_SFC_SW_DWN": "ghi", "ALLSKY_SFC_SW_DNI": "dni", "ALLSKY_SFC_SW_DIFF": "dhi",
                       "T2M": "t2m", "WS10M": "ws10m"})
s[["ghi", "dni", "dhi"]] = s[["ghi", "dni", "dhi"]].interpolate(limit=3).fillna(0.0).clip(lower=0.0)
s[["t2m", "ws10m"]] = s[["t2m", "ws10m"]].interpolate().bfill().ffill()
s.index = s.index + pd.Timedelta(minutes=30)
s.index.name = "time_utc"
s.round(1).to_csv("data/rasghareb_nasa_hourly_2005_2023.csv.gz", compression=GZ)

# PVGIS-SARAH3 solar at Ras Ghareb, same treatment as build_resource.py
hor = json.load(open(f"{raw}/pvgis_suez/pvgis_hor.json"))["outputs"]["hourly"]
tax = json.load(open(f"{raw}/pvgis_suez/pvgis_2ax.json"))["outputs"]["hourly"]
assert len(hor) == len(tax) and all(a["time"] == b["time"] for a, b in zip(hor[::97], tax[::97]))
t = pd.to_datetime([r["time"] for r in hor], format="%Y%m%d:%H%M", utc=True)
df = pd.DataFrame({
    "time_utc": t,
    "ghi": np.round([r["Gb(i)"] + r["Gd(i)"] for r in hor], 1),
    "dni": np.round([r["Gb(i)"] for r in tax], 1),
    "dhi": np.round([r["Gd(i)"] for r in hor], 1),
    "t2m": np.round([r["T2m"] for r in hor], 1),
    "ws10m": np.round([r["WS10m"] for r in hor], 1),
})
df.to_csv("data/rasghareb_hourly_2005_2023.csv.gz", index=False, compression=GZ)
print("PVGIS rows", len(df))
