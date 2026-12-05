"""Do the plants with a seasonal hydrogen store hold the load when the weather years follow one another?

The sizing and the 19-year validation close every weather year on itself: the store must end 31 December at the
level it held on 1 January of the same year, and each year picks that level. Here the 19 years 2005-2023 are run
as one continuous dispatch of the fixed design, with the fuel reserve held back: store and battery levels carry
over each year boundary, so every winter is run as one season.

    python chained_years.py L_lean_cavern_robust [more case names]

Writes chained_<case>.json next to this file.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import model as M            # noqa: E402
import run_study as RS       # noqa: E402
from optimize import Design  # noqa: E402
from params import BASE      # noqa: E402


def run(name, years=None, source="pvgis"):
    years = years or RS.YEARS
    A = BASE.with_(**RS.cases()[name].get("over", {}))
    d = json.load(open(os.path.join(ROOT, "results", "cases", name + ".json")))["design"]
    t0 = time.time()
    r = M.simulate_chain(A, Design(**d), years, source, keep_reserve=True)
    out = dict(case=name, source=source, design_sig=RS.design_sig(name), seconds=round(time.time() - t0), status=r["status"])
    if "years" in r and isinstance(r["years"][0], dict):
        rows = [{k: v for k, v in y.items() if isinstance(v, (int, float, str))} for y in r["years"]]
        out.update(years=rows, hours_short=float(sum(y["hours_short"] for y in rows)),
                   unserved_mwh=float(sum(y["unserved_mwh"] for y in rows)),
                   years_short=int(sum(1 for y in rows if y["unserved_mwh"] > 1.0)),
                   min_served=float(min(y["served_frac"] for y in rows)),
                   gt_hours_mean=float(sum(y["gt_hours"] for y in rows) / len(rows)),
                   h2_sold_t_mean=float(sum(y["h2_sold_t"] for y in rows) / len(rows)))
    tag = "" if source == "pvgis" else "_" + source
    json.dump(out, open(os.path.join(HERE, f"chained_{name}{tag}.json"), "w"), indent=1)
    print({k: v for k, v in out.items() if k != "years"}, flush=True)
    return out


if __name__ == "__main__":
    for n in [a for a in sys.argv[1:] if not a.startswith("--")] or ["L_lean_cavern_robust"]:
        run(n)
