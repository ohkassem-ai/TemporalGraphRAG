"""Cache the hourly profiles (as produced by model.profiles) for 2005-2023 so the dispatch tests start fast."""
import sys, json, time
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE
t0 = time.time()
out = {}
for src in ('pvgis', 'nasa'):
    for y in range(2005, 2024):
        p = M.profiles(BASE, y, src)
        out[f'{src}_pv_{y}'] = p.pv_cf.astype(np.float64)
        out[f'{src}_gt_{y}'] = p.gt_avail.astype(np.float64)
        out[f'{src}_ta_{y}'] = p.t_amb.astype(np.float64)
    print(src, 'done', round(time.time() - t0, 1), flush=True)
out['load'] = M.load_profile(BASE)
np.savez_compressed('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/dispatch/profiles_cache.npz', **out)
for src in ('pvgis', 'nasa'):
    print(src, {y: round(float(out[f'{src}_pv_{y}'].sum()), 0) for y in range(2005, 2024)})
