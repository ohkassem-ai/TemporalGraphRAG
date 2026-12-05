"""Run each winter as one season: 18 years that start on 1 July and end on 30 June, 2005/06 to 2022/23.

The sizing and the 19-year validation use calendar years, each closed on itself, so the turn of the year sits in
the middle of the hard season and a store's level on 1 January is free for each year to choose. Here the fixed
design is re-dispatched on July-to-June years with the fuel reserve held back; the year is closed in midsummer,
when hydrogen is plentiful and the store level matters least.

    python winter_years.py L_lean_cavern_robust [more case names]

Writes winter_<case>.json next to this file. chained_years.py is the stricter test (one continuous 19-year run).
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import model as M            # noqa: E402
import optimize as O         # noqa: E402
import run_study as RS       # noqa: E402
from params import BASE      # noqa: E402

START = 181 * 24             # 1 July


def one(job):
    name, year = job
    A = BASE.with_(**RS.cases()[name].get("over", {}))
    d = json.load(open(os.path.join(ROOT, "results", "cases", name + ".json")))["design"]
    two = M.profiles(A, [year, year + 1])
    prof = O.Profiles(**{f: getattr(two, f)[START:START + 8760] for f in ("pv_cf", "csp_q", "t_amb", "load", "gt_avail", "pb_eff")},
                      wind_cf=None if two.wind_cf is None else two.wind_cf[START:START + 8760])
    tech, costs = M.lp_inputs(A)
    r = O.solve_design(prof, tech, costs, fixed=d, objective="reliability", h2_sale_cap_t=A.h2_sale_cap_t,
                       h2_sale_flat=A.h2_sale_flat)
    a = r.get("annual", {})
    return dict(case=name, start_year=year, status=r.get("status"), unserved_mwh=a.get("unserved_mwh"),
                hours_short=a.get("hours_short"), served_frac=a.get("served_frac"), gt_hours=a.get("gt_hours"),
                h2_sold_t=a.get("h2_sold_t"))


def main():
    names = [a for a in sys.argv[1:] if not a.startswith("--")] or ["L_lean_cavern_robust"]
    jobs = [(n, y) for n in names for y in RS.YEARS[:-1]]
    with ProcessPoolExecutor(int(os.environ.get("WORKERS", "3"))) as ex:
        rows = list(ex.map(one, jobs))
    for n in names:
        rs = [r for r in rows if r["case"] == n and r["unserved_mwh"] is not None]
        out = dict(case=n, design_sig=RS.design_sig(n), windows=len(rs), windows_short=sum(1 for r in rs if r["unserved_mwh"] > 1.0),
                   hours_short=sum(r["hours_short"] for r in rs), unserved_mwh=sum(r["unserved_mwh"] for r in rs),
                   min_served=min(r["served_frac"] for r in rs), gt_hours_mean=float(np.mean([r["gt_hours"] for r in rs])),
                   h2_sold_t_mean=float(np.mean([r["h2_sold_t"] for r in rs])), rows=rs)
        json.dump(out, open(os.path.join(HERE, f"winter_{n}.json"), "w"), indent=1)
        print({k: v for k, v in out.items() if k != "rows"}, flush=True)


if __name__ == "__main__":
    main()
