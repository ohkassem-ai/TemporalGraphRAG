"""Convert raw PVGIS-SARAH3 hourly downloads (2005-2023, Benban, Aswan) into a compact hourly weather table.

Raw inputs (not committed, ~37 MB): two PVGIS v5.3 `seriescalc` JSON files for lat 24.45 N, lon 32.72 E
  * horizontal plane with components  -> beam-horizontal (BHI) and diffuse-horizontal (DHI)
  * two-axis tracking plane with components -> beam on a sun-normal plane = DNI
Output: data/benban_hourly_2005_2023.csv.gz with columns time_utc, ghi, dni, dhi, t2m, ws10m (W/m2, degC, m/s).
"""
import json, sys, gzip
import numpy as np
import pandas as pd

raw = sys.argv[1] if len(sys.argv) > 1 else "."
hor = json.load(open(f"{raw}/pvgis_hor.json"))["outputs"]["hourly"]
tax = json.load(open(f"{raw}/pvgis_2ax.json"))["outputs"]["hourly"]
assert len(hor) == len(tax)
t = pd.to_datetime([r["time"] for r in hor], format="%Y%m%d:%H%M", utc=True)
assert all(a["time"] == b["time"] for a, b in zip(hor[:5000], tax[:5000]))
df = pd.DataFrame({
    "time_utc": t,
    "ghi": np.round([r["Gb(i)"] + r["Gd(i)"] for r in hor], 1),
    "dni": np.round([r["Gb(i)"] for r in tax], 1),
    "dhi": np.round([r["Gd(i)"] for r in hor], 1),
    "t2m": np.round([r["T2m"] for r in hor], 1),
    "ws10m": np.round([r["WS10m"] for r in hor], 1),
})
df.to_csv("data/benban_hourly_2005_2023.csv.gz", index=False, compression={"method": "gzip", "compresslevel": 9})
print(len(df), "rows written")
