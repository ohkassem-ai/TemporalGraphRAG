"""Stress tests on the clean basis (CB1): each finalist's stored design, held fixed, re-dispatched on all 19 weather
years (2005-2023, each year closed on itself, hydrogen reserve held) in a downside state it was not sized for.

    python -B verify/cb1/stress.py [--workers N] [--only case__state,...] [--list]

Writes verify/cb1/stress/<case>__<state>.json: per-year operation, years and hours short, and the 19-year mean.
A design that falls short serves less firm energy; report_data prices the gap at the import-parity diesel genset
benchmark. States:
  pv95    PV yield 95 % of the modelled 2,604 kWh/kWp (a lender's P90-style haircut)
  e535    electrolyser at 53.5 kWh/kg instead of 49 (what working plants report)
  w078    a Benban wind design built for 0.89 of MERRA-2 meeting the central 0.78
  w070    a Benban wind design meeting the low bracket, 0.70
  era5    Benban wind with ERA5's hourly shape, held to the Ras Ghareb level (weaker at night than MERRA-2)
  rg93    Gulf of Suez wind 7 % slower (0.93, a lender's P90-style haircut) and a 6 % transmission loss instead of 3 %
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
OUT = os.path.join(HERE, "stress")

STATES = {
    "pv95": dict(pv_yield_factor=0.95),
    "e535": dict(ely_kwh_per_kg=53.5),
    "w078": dict(wind_speed_scale=0.78),
    "w070": dict(wind_speed_scale=0.70),
    "era5": dict(wind_source="era5", wind_speed_scale=1.0),
    "rg93": dict(wind_speed_scale=0.93, wind_grid_loss=0.06),
    "rgw93": dict(wind_speed_scale=0.93),                  # co-located at Ras Ghareb: wind 7% slower, no grid loss
}
# (case, state): finalists and wind designs
FIN = ["L_diesel_turbine_robust", "L_diesel_h2asmade_e20_robust", "L_diesel_h2asmade_robust", "L_hybrid_cap320_robust",
       "L_lean_cavern_robust", "W_split_diesel_robust", "W_split_cavern_robust", "W_bb_diesel_w078_robust",
       "W_bb_cavern_w078_robust", "W_bb_h2asmade_e20_w078_robust", "W_rg_h2asmade_e20_robust", "W_rg_diesel_robust",
       "W_rg_salt_100_robust", "W_bb_hybrid_cap320_w078_robust", "W_rg_hybrid_cap320_robust"]
JOBS = [(c, "pv95") for c in FIN]
JOBS += [(c, "e535") for c in ("L_diesel_h2asmade_e20_robust", "L_hybrid_cap320_robust", "L_lean_cavern_robust",
                               "W_split_cavern_robust", "W_bb_cavern_w078_robust")]
JOBS += [("W_bb_cavern_robust", "w078"), ("W_bb_diesel_robust", "w078"), ("W_bb_cavern_robust", "w070"),
         ("W_bb_diesel_robust", "w070"), ("W_bb_cavern_w078_robust", "w070"), ("W_bb_diesel_w078_robust", "w070"),
         ("W_bb_cavern_w078_robust", "era5"), ("W_bb_diesel_w078_robust", "era5"),
         ("W_bb_h2asmade_e20_w078_robust", "w070"), ("W_bb_h2asmade_e20_w078_robust", "era5"),
         ("W_bb_hybrid_cap320_w078_robust", "w070"),
         ("W_split_cavern_robust", "rg93"), ("W_split_diesel_robust", "rg93"),
         ("W_rg_diesel_robust", "rgw93"), ("W_rg_h2asmade_e20_robust", "rgw93"), ("W_rg_salt_100_robust", "rgw93"),
         ("W_rg_hybrid_cap320_robust", "rgw93"), ("W_rg_h2asmade_e20_robust", "era5"), ("W_rg_diesel_robust", "era5")]


def run(case: str, state: str) -> dict:
    import numpy as np
    import model as M
    import run_study as RS
    from optimize import Design
    t0 = time.time()
    j = json.load(open(os.path.join(ROOT, "results", "cases", case + ".json")))
    A = RS.case_assumptions(case).with_(**STATES[state])
    d = Design(**j["design"])
    rows = []
    for y in RS.YEARS:
        r = M.simulate(A, d, y, keep_reserve=True)
        rows.append({k: v for k, v in r.items() if k != "hourly"})
    ok = [r for r in rows if "served_frac" in r]
    keys = [k for k, v in ok[0].items() if isinstance(v, (int, float)) and k != "year"] if ok else []
    mean = {k: float(np.mean([r[k] for r in ok])) for k in keys}
    out = dict(case=case, state=state, over=STATES[state], design=j["design"], n_years=len(ok), years=rows,
               mean_ops=mean, years_short=sum(1 for r in ok if r["unserved_mwh"] > 1.0),
               unserved_mwh=float(sum(r["unserved_mwh"] for r in ok)), hours_short=float(sum(r["hours_short"] for r in ok)),
               worst_year=max(ok, key=lambda r: r["unserved_mwh"])["year"] if ok else None,
               seconds=round(time.time() - t0, 1))
    json.dump(out, open(os.path.join(OUT, f"{case}__{state}.json"), "w"), indent=1, default=float)
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 1
    jobs = JOBS
    if "--only" in sys.argv:
        want = set(sys.argv[sys.argv.index("--only") + 1].split(","))
        jobs = [jb for jb in jobs if f"{jb[0]}__{jb[1]}" in want]
    have = lambda c: os.path.exists(os.path.join(ROOT, "results", "cases", c + ".json"))
    done = lambda c, s: os.path.exists(os.path.join(OUT, f"{c}__{s}.json"))
    jobs = [jb for jb in jobs if have(jb[0]) and not done(*jb)]
    if "--list" in sys.argv:
        print("\n".join(f"{c}__{s}" for c, s in jobs))
        return
    with ProcessPoolExecutor(workers) as ex:
        futs = {ex.submit(run, c, s): (c, s) for c, s in jobs}
        for f in as_completed(futs):
            c, s = futs[f]
            try:
                r = f.result()
                print(f"{c:34s} {s:5s} years short {r['years_short']:2d}  unserved {r['unserved_mwh']:9.1f} MWh  "
                      f"hours {r['hours_short']:6.0f}  sold {r['mean_ops'].get('h2_sold_t', 0):7.0f} t  {r['seconds']:.0f}s", flush=True)
            except Exception as e:      # noqa: BLE001
                print(f"{c} {s} failed: {e!r}", flush=True)


if __name__ == "__main__":
    main()
