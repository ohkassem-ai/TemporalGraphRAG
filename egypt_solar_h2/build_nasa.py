"""Convert NASA POWER hourly point downloads (one JSON per year, UTC) into data/benban_nasa_hourly_2005_2023.csv.gz.

NASA POWER (CERES/MERRA-2, ~1 degree solar grid) is used only as an independent, more pessimistic weather
dataset for stress-testing designs that were optimised on PVGIS-SARAH3.
"""
import json, sys, glob
import numpy as np
import pandas as pd

raw = sys.argv[1]
frames = []
for f in sorted(glob.glob(f"{raw}/power_*.json")):
    p = json.load(open(f))["properties"]["parameter"]
    idx = pd.to_datetime(list(p["ALLSKY_SFC_SW_DWN"].keys()), format="%Y%m%d%H", utc=True)
    frames.append(pd.DataFrame({
        "ghi": list(p["ALLSKY_SFC_SW_DWN"].values()), "dni": list(p["ALLSKY_SFC_SW_DNI"].values()),
        "dhi": list(p["ALLSKY_SFC_SW_DIFF"].values()), "t2m": list(p["T2M"].values()),
        "ws10m": list(p["WS10M"].values())}, index=idx))
df = pd.concat(frames).sort_index()
df = df.where(df > -900.0)
print("missing values per column:\n", df.isna().sum().to_string())
df[["ghi", "dni", "dhi"]] = df[["ghi", "dni", "dhi"]].interpolate(limit=3).fillna(0.0).clip(lower=0.0)
df[["t2m", "ws10m"]] = df[["t2m", "ws10m"]].interpolate().bfill().ffill()
df.index = df.index + pd.Timedelta(minutes=30)      # hourly means -> label at mid-hour for sun position
df.index.name = "time_utc"
df.round(1).to_csv("data/benban_nasa_hourly_2005_2023.csv.gz", compression={"method": "gzip", "compresslevel": 9})
ann = df.groupby(df.index.year)[["ghi", "dni", "dhi"]].sum() / 1000.0
print(ann.round(0).T.to_string())
