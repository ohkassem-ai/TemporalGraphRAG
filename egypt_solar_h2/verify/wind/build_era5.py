"""Build data/<site>_wind_era5_2005_2023.csv.gz from the ERA5 files that verify/wind/xcheck.py reads.

    python -I verify/wind/build_era5.py ERA5_DIR OUT_DIR      (OUT_DIR: the project's data directory)

ERA5 hourly reanalysis (Copernicus Climate Change Service), served by the Open-Meteo archive API under CC BY 4.0, at
the model's two NASA POWER points: wind speed at 10 and 100 m, air temperature at 2 m, surface pressure. Used by
wind_resource.py when wind_source = "era5": ERA5's own hourly and seasonal shape, as a check on MERRA-2's stronger
night-time wind at Benban.
"""
import glob
import json
import os
import sys

import pandas as pd

ERA_DIR, OUT = sys.argv[1], sys.argv[2]
for tag, site in (("benban", "benban"), ("rasghareb", "rasghareb")):
    fr = []
    for f in sorted(glob.glob(os.path.join(ERA_DIR, f"{tag}_*.json"))):
        h = json.load(open(f))["hourly"]
        fr.append(pd.DataFrame({"ws10m": h["wind_speed_10m"], "ws100m": h["wind_speed_100m"],
                                "t2m": h["temperature_2m"], "ps_kpa": [p / 10.0 for p in h["surface_pressure"]]},
                               index=pd.to_datetime(h["time"], utc=True)))
    df = pd.concat(fr).sort_index()
    df = df[~df.index.duplicated()]
    df = df.loc["2005-01-01":"2023-12-31 23:00"]
    assert len(df) == 166536 and df.notna().all().all(), (site, len(df), int(df.isna().sum().sum()))
    df.index.name = "time_utc"
    df.round(2).to_csv(os.path.join(OUT, f"{site}_wind_era5_2005_2023.csv.gz"))
    print(site, len(df), df.mean().round(3).to_dict())
