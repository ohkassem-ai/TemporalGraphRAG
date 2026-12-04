"""Does the hydrogen turbine cover equipment outages?

Re-dispatch a fixed design on every weather year with part of the plant unavailable for the whole year. A whole-year
derate is a harsh stand-in for random forced outages (utility PV and battery plants are typically 97-99 % available),
so a design that still serves the load here has real margin.

    python outage_check.py F_recommended [more case names]
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import model as M            # noqa: E402
import run_study as RS       # noqa: E402
from optimize import Design  # noqa: E402
from params import BASE      # noqa: E402

VARIANTS = {
    "as designed": {},
    "battery 5% unavailable": dict(bess_mw=0.95, bess_mwh=0.95),
    "battery 10% unavailable": dict(bess_mw=0.90, bess_mwh=0.90),
    "PV 5% unavailable": dict(pv_mwac=0.95),
    "PV 5% and battery 5% unavailable": dict(pv_mwac=0.95, bess_mw=0.95, bess_mwh=0.95),
    "turbine unavailable": dict(gt_mw_iso=0.0),
}


def one(job):
    name, variant, year = job
    spec = RS.cases()[name]
    A = BASE.with_(**spec.get("over", {}))
    d = json.load(open(os.path.join(ROOT, "results", "cases", name + ".json")))["design"]
    for k, f in VARIANTS[variant].items():
        d[k] = d[k] * f
    r = M.simulate(A, Design(**d), year)
    return dict(case=name, variant=variant, year=year, status=r.get("status"), unserved_mwh=r.get("unserved_mwh"),
                hours_short=r.get("hours_short"), gt_mwh=r.get("gt_mwh"), gt_hours=r.get("gt_hours"),
                h2_sold_t=r.get("h2_sold_t"))


def main():
    names = [a for a in sys.argv[1:] if not a.startswith("--")] or ["F_recommended"]
    only = next((a.split("=", 1)[1].split(";") for a in sys.argv[1:] if a.startswith("--variants=")), None)
    if only:                                   # e.g. --variants="PV 5% and battery 5% unavailable;turbine unavailable"
        for k in [k for k in VARIANTS if k not in only]:
            del VARIANTS[k]
    jobs = [(n, v, y) for n in names for v in VARIANTS for y in RS.YEARS]
    with ProcessPoolExecutor(int(os.environ.get("WORKERS", "3"))) as ex:
        rows = list(ex.map(one, jobs))
    json.dump(rows, open(os.path.join(HERE, "outage_results.json"), "w"), indent=0)
    out = {}
    for n in names:
        for v in VARIANTS:
            rs = [r for r in rows if r["case"] == n and r["variant"] == v and r["unserved_mwh"] is not None]
            if not rs:
                continue
            s = dict(years=len(rs), years_short=sum(1 for r in rs if r["hours_short"] > 0),
                     hours_short=sum(r["hours_short"] for r in rs), unserved_mwh=sum(r["unserved_mwh"] for r in rs),
                     worst_year_unserved_mwh=max(r["unserved_mwh"] for r in rs),
                     gt_hours_mean=sum(r["gt_hours"] for r in rs) / len(rs), gt_hours_max=max(r["gt_hours"] for r in rs),
                     h2_sold_t_mean=sum(r["h2_sold_t"] for r in rs) / len(rs))
            out[f"{n}|{v}"] = s
            print(f"{n:24s} {v:36s} short {s['hours_short']:6.0f} h in {s['years_short']:2d} of {s['years']} yrs, "
                  f"unserved {s['unserved_mwh']:8.0f} MWh, turbine {s['gt_hours_mean']:5.0f} h/yr (max {s['gt_hours_max']:.0f}), "
                  f"H2 sold {s['h2_sold_t_mean']:7.0f} t/yr", flush=True)
    json.dump(out, open(os.path.join(HERE, "outage_summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
