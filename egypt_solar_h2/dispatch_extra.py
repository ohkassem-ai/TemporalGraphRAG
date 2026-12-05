"""Hourly dispatch of the diesel-backed plant for the report: one full year saved hour by hour, and the turbine's
running hours and the unused PV output by month in every weather year.

    python dispatch_extra.py [case] [workers]

Writes results/cases/<case>_hourly.npz (2009) and results/<case>_monthly.json.
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import model as M
import run_study as RS
from optimize import Design

HERE = os.path.dirname(os.path.abspath(__file__))
SIZES = [5, 10, 20, 30, 50, 75, 100, 150]
MONTH_END = np.cumsum([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]) * 24


def one(job):
    name, year = job
    A = RS.case_assumptions(name)          # carries the export price an own-tariff export case was sized at
    d = json.load(open(os.path.join(HERE, "results", "cases", name + ".json")))["design"]
    r = M.simulate(A, Design(**d), year, keep_hourly=True, keep_reserve=True)
    if "hourly" not in r:
        return dict(year=year, status=r.get("status"))
    h = r["hourly"]
    gt = np.asarray(h["gt"], float)
    on = gt > 0.05 * d["gt_mw_iso"]
    lo = np.concatenate([[0], MONTH_END[:-1]])
    spare = np.asarray(h["pv_avail"], float) - np.asarray(h["pv"], float)       # PV output with nowhere to go
    out = dict(year=year, status=r["status"], unserved_mwh=r["unserved_mwh"],
               gt_hours=[int(on[a:b].sum()) for a, b in zip(lo, MONTH_END)],
               gt_mwh=[float(gt[a:b].sum()) for a, b in zip(lo, MONTH_END)],
               surplus_mwh=[float(spare[a:b].sum()) for a, b in zip(lo, MONTH_END)],
               # energy an electrolyser of X MW could take if it ran on this surplus alone
               surplus_cap_mwh={str(X): float(np.minimum(spare, X).sum()) for X in SIZES},
               gt_hours_by_hour_of_day=[int(on.reshape(365, 24)[:, k].sum()) for k in range(24)],
               days_with_turbine=int(on.reshape(365, 24).any(1).sum()),
               longest_run_h=int(max((len(s) for s in "".join("1" if x else "0" for x in on).split("0")), default=0)))
    if year == RS.DESIGN_YEAR:
        np.savez_compressed(os.path.join(HERE, "results", "cases", name + "_hourly.npz"),
                            **{k: np.asarray(v, np.float32) for k, v in h.items()})
    return out


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "L_diesel_turbine_robust"
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    with ProcessPoolExecutor(workers) as ex:
        rows = list(ex.map(one, [(name, y) for y in RS.YEARS]))
    json.dump(dict(case=name, years=rows), open(os.path.join(HERE, "results", name + "_monthly.json"), "w"), indent=1)
    ok = [r for r in rows if "gt_hours" in r]
    print(name, "years", len(ok), "mean turbine hours by month:",
          [round(float(np.mean([r["gt_hours"][m] for r in ok])), 1) for m in range(12)])
    print("days a year with the turbine on:", round(float(np.mean([r["days_with_turbine"] for r in ok])), 1),
          " longest run, h:", max(r["longest_run_h"] for r in ok))


if __name__ == "__main__":
    main()
