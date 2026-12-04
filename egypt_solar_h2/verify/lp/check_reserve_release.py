"""Does the locked 8 h hydrogen reserve explain the unserved energy in validation years? Re-dispatch F_recommended with the
reserve constraint switched off (store fully usable), reliability objective, same design."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS
name = "F_recommended"
A = BASE.with_(**RS.cases()[name]["over"])
d = O.Design(**json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))["design"])
tech, costs = M.lp_inputs(A)
for year, source in [(2005, "pvgis"), (2019, "pvgis")] + [(int(y), "nasa") for y in sys.argv[1:]]:
    prof = M.profiles(A, year, source)
    for res_h in (8.0, 0.0):
        r = O.solve_design(prof, replace(tech, h2_reserve_hours=res_h), costs, fixed=d.as_dict(), objective="reliability")
        if "annual" not in r:
            print(source, year, res_h, r["status"]); continue
        a, h = r["annual"], r["hourly"]
        print("%s %d reserve %g h: unserved %.1f MWh (served %.6f), hours ue>0.05: %d, max ue %.1f MW, gt_mwh %.1f, gt hours>0.5: %d, hs min %.2f t, h2 sold %.0f t"
              % (source, year, res_h, a["unserved_mwh"], a["served_frac"], a["hours_short"], h["ue"].max(), a["gt_mwh"], (h["gt"] > 0.5).sum(), h["hs"].min(), a["h2_sold_t"]))
