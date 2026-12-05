"""Two further re-dispatch checks on the diesel-backed plants, 2005-2023.

1. The two-LM6000 plant with one unit out for the whole year (turbine capacity halved), fuel reserve usable.
   The optimiser sized that plant to lean on both units, so this shows what one unit alone covers.
2. The one-LM6000 plant with the turbine at its site rating, 48 MW instead of 50 (capacity x 0.96), with the fuel
   reserve held back as in the sizing test, and with the reserve usable.

    python extra_checks.py

Writes extra_checks.json next to this file.
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import model as M            # noqa: E402
import run_study as RS       # noqa: E402
from optimize import Design  # noqa: E402
from params import BASE      # noqa: E402

CHECKS = {
    "two_units_one_out": ("L_diesel_two_turbines_robust", dict(gt_mw_iso=0.5), False),
    "one_unit_48mw_reserve_held": ("L_diesel_turbine_robust", dict(gt_mw_iso=0.96), True),
    "one_unit_48mw_reserve_usable": ("L_diesel_turbine_robust", dict(gt_mw_iso=0.96), False),
}


def one(job):
    check, year = job
    name, scale, keep = CHECKS[check]
    A = BASE.with_(**RS.cases()[name].get("over", {}))
    d = json.load(open(os.path.join(ROOT, "results", "cases", name + ".json")))["design"]
    for k, f in scale.items():
        d[k] = d[k] * f
    r = M.simulate(A, Design(**d), year, keep_hourly=True, keep_reserve=keep)
    out = dict(check=check, case=name, year=year, status=r.get("status"), unserved_mwh=r.get("unserved_mwh"),
               hours_short=r.get("hours_short"), gt_mwh=r.get("gt_mwh"), gt_hours=r.get("gt_hours"),
               served_frac=r.get("served_frac"))
    if "hourly" in r:
        ue = r["hourly"]["ue"]
        out["short_hours_of_year"] = [int(i) for i in (ue > 0.5).nonzero()[0][:50]]
        out["worst_hour_mw"] = float(ue.max())
    return out


def main():
    jobs = [(c, y) for c in CHECKS for y in RS.YEARS]
    with ProcessPoolExecutor(int(os.environ.get("WORKERS", "3"))) as ex:
        rows = list(ex.map(one, jobs))
    out = {}
    for c, (name, scale, keep) in CHECKS.items():
        rs = [r for r in rows if r["check"] == c and r["unserved_mwh"] is not None]
        out[c] = dict(case=name, design_sig=RS.design_sig(name), scale=scale, reserve_held=keep, years=len(rs),
                      years_short=sum(1 for r in rs if r["hours_short"] > 0),
                      hours_short=sum(r["hours_short"] for r in rs), unserved_mwh=sum(r["unserved_mwh"] for r in rs),
                      worst_year=max(rs, key=lambda r: r["unserved_mwh"])["year"],
                      worst_year_unserved_mwh=max(r["unserved_mwh"] for r in rs),
                      min_served=min(r["served_frac"] for r in rs),
                      gt_hours_mean=sum(r["gt_hours"] for r in rs) / len(rs), rows=rs)
        print(c, {k: v for k, v in out[c].items() if k != "rows"}, flush=True)
    json.dump(out, open(os.path.join(HERE, "extra_checks.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
