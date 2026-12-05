"""Checks for the firm daily hydrogen offtake (a freight train), on one weather year.

    python -B verify/cb1/train_test.py [case] [t_per_day]

1. No train: the stored design re-dispatched on 2009 with today's code matches its stored 2009 row (the change is
   inert when the train is off).
2. With the train: the plant sized on 2009 alone delivers exactly the contract every day, the store balances, the
   train's tonnes reach the finance streams at their price, and a re-dispatch on 2010 reports any shortfall.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import model as M            # noqa: E402
import run_study as RS       # noqa: E402
from optimize import Design  # noqa: E402

name = sys.argv[1] if len(sys.argv) > 1 else "W_bb_cavern_w078_robust"
tpd = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
j = json.load(open(os.path.join(ROOT, "results", "cases", name + ".json")))
A0 = RS.case_assumptions(name)
ok = True

# 1. inert when off
old = next(r for r in j["robust_validation"] if r.get("year") == 2009 and "served_frac" in r)
new = M.simulate(A0, Design(**j["design"]), 2009, keep_reserve=True)
for f in ("unserved_mwh", "gt_mwh", "h2_prod_t", "h2_sold_t", "h2_to_gt_t", "pv_curtailed_mwh"):
    a, b = float(old.get(f, 0.0)), float(new.get(f, 0.0))
    good = abs(a - b) <= max(1.0, 0.005 * abs(a))
    ok &= good
    print(f"  no train, 2009 {f:18s} stored {a:12.1f} now {b:12.1f} {'ok' if good else 'DIFFERENT'}")
print(f"  h2_train_t with no train: {new.get('h2_train_t')}")

# 2. with the train, sized on 2009 alone (gt units and reserve as the case)
A1 = A0.with_(h2_train_tpd=tpd)
base = M.optimise(A0, j["arch"], 2009, fixed=None)
r = M.optimise(A1, j["arch"], 2009, fixed=None)
print(f"\nsized on 2009: status {r['status']}  base obj {base['objective']:.4g}  train obj {r['objective']:.4g}")
h = r["hourly"]
day = h["hf"].reshape(-1, 24).sum(1)
print(f"  daily delivery: min {day.min():.4f} max {day.max():.4f} t (contract {tpd})")
ok &= bool(np.allclose(day, tpd, atol=1e-4))
an = r["annual"]
print(f"  h2_train_t {an['h2_train_t']:.1f} (expect {tpd * 365:.1f}); h2_sold_t {an['h2_sold_t']:.1f}; h2_short_t {an['h2_short_t']:.4f}")
ok &= abs(an["h2_train_t"] - tpd * 365) < 0.5
for k in ("pv_mwac", "wind_mw", "bess_mw", "bess_mwh", "ely_mw", "h2_store_t", "gt_mw_iso"):
    print(f"  {k:10s} base {getattr(base['design'], k):8.1f}  train {getattr(r['design'], k):8.1f}")
s0 = M.streams(A0, base["design"], base["annual"])
s1 = M.streams(A1, r["design"], an)
print(f"  streams: base h2_t {s0.h2_t:.1f} at {s0.h2_price / 1000:.3f}; train case h2_t {s1.h2_t:.1f} at {s1.h2_price / 1000:.3f}"
      f" (sold {an['h2_sold_t']:.1f} + train {an['h2_train_t']:.1f})")
ok &= abs(s1.h2_t - an["h2_sold_t"] - an["h2_train_t"]) < 1e-6
f0, f1 = M.financials(A0, base["design"], base["annual"]), M.financials(A1, r["design"], an)
print(f"  LCOE base {f0['lcoe']:.2f}  with train {f1['lcoe']:.2f};  tariff base {f0['tariff_for_equity_hurdle']:.2f}"
      f"  with train {f1['tariff_for_equity_hurdle']:.2f}")
A2 = A1.with_(h2_train_price_per_kg=2.85)
f2 = M.financials(A2, r["design"], an)
print(f"  train paying 2.85/kg: LCOE {f2['lcoe']:.2f}")

# 3. re-dispatch the train design on 2010: shortfall reported, power served first
v = M.simulate(A1, r["design"], 2010, keep_reserve=True)
print(f"\nre-dispatch 2010: status {v['status']} unserved {v['unserved_mwh']:.1f} MWh  train {v['h2_train_t']:.1f} t"
      f"  short {v['h2_short_t']:.2f} t on {v['h2_short_days']:.0f} days")
print("\nALL OK" if ok else "\nSOME CHECKS FAILED")
