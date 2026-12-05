"""Regression check for results reused on the clean basis (CB1): each stored robust design re-dispatched on 2009
with today's code, against the 2009 row stored with it (same design, same weather, reserve held).

    python -B verify/cb1/regress.py [--workers N]

Writes verify/cb1/regress.json: {case: {ok, max_rel_diff, fields}}. A case passes when firm energy, turbine output,
fuel bought and hydrogen made and sold agree within 0.5 % of the firm load's scale (or 1 t / 50 MWh absolute):
the LP can return different hours of equal cost, so hourly paths are not compared.
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
FIELDS = (("unserved_mwh", 50.0), ("gt_mwh", 50.0), ("fuel_bought_t", 1.0), ("h2_prod_t", 1.0), ("h2_sold_t", 1.0),
          ("h2_to_gt_t", 1.0), ("pv_curtailed_mwh", 500.0))


def check(name: str) -> tuple:
    import model as M
    import run_study as RS
    from optimize import Design
    j = json.load(open(os.path.join(ROOT, "results", "cases", name + ".json")))
    old = next((r for r in j.get("robust_validation", []) if r.get("year") == 2009 and "served_frac" in r), None)
    if old is None:
        return name, dict(ok=None, note="no stored 2009 row")
    new = M.simulate(RS.case_assumptions(name), Design(**j["design"]), 2009, keep_reserve=True)
    out, worst = {}, 0.0
    for f, tol in FIELDS:
        a, b = float(old.get(f, 0.0)), float(new.get(f, 0.0))
        rel = abs(a - b) / max(abs(a), 1.0)
        out[f] = dict(stored=a, now=b)
        if abs(a - b) > tol and rel > 0.005:
            worst = max(worst, rel)
    return name, dict(ok=worst == 0.0, max_rel_diff=worst, fields=out)


def main():
    import report_data as RD
    cases = RD.load_cases()
    reg = RD.registry(cases)
    todo = [n for n, r in reg.items() if r["tier"] in ("main", "support") and r["basis"] != "CB1"]
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 1
    path = os.path.join(HERE, "regress.json")
    res = json.load(open(path)) if os.path.exists(path) else {}
    todo = [n for n in todo if n not in res]
    with ProcessPoolExecutor(workers) as ex:
        for name, r in ex.map(check, todo):
            res[name] = r
            print(f"{name:36s} ok={r['ok']} max_rel_diff={r.get('max_rel_diff', 0):.4f}", flush=True)
            json.dump(res, open(path, "w"), indent=1)


if __name__ == "__main__":
    main()
