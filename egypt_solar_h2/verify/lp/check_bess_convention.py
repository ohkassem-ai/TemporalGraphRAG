"""(a) Battery energy convention: cost is per usable AC kWh (params.py, research log) but the LP state of charge is internal
    energy with sqrt(RTE) on both sides, so a battery of nameplate E delivers only eta_d x E at the AC terminals.
    Re-optimise F_recommended with the loss booked entirely on the charge side (eta_c = RTE, eta_d = 1), which makes
    bess_mwh = AC energy deliverable.
(b) Battery throughput degeneracy: tiny bess_vom removes simultaneous charge/discharge without changing economics."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, optimize as O, finance as F
from params import BASE
import run_study as RS
name = "F_recommended"
A = BASE.with_(**RS.cases()[name]["over"])
j = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))
d0 = O.Design(**j["design"])
prof = M.profiles(A, 2009)
tech, costs = M.lp_inputs(A)
what = sys.argv[1]
if what == "b":
    for vom in (0.0, 0.01):
        r = O.solve_design(prof, tech, replace(costs, bess_vom=vom), fixed=d0.as_dict(), objective="reliability")
        h, a = r["hourly"], r["annual"]
        both = np.minimum(h["bc"], h["bd"])
        print("bess_vom %.2f $/MWh: h2 sold %.1f t, unserved %.3f, bess discharge %.0f MWh, bess_cycles %.1f, simultaneous bc&bd %.0f MWh (hours>0.1 MW: %d), pv_used %.0f, curtailed %.0f, gt_mwh %.1f"
              % (vom, a["h2_sold_t"], a["unserved_mwh"], a["bess_discharge_mwh"], a["bess_cycles"], both.sum(), (both > 0.1).sum(), a["pv_used_mwh"], a["pv_curtailed_mwh"], a["gt_mwh"]))
if what == "a":
    fx = {k: 0.0 for k in M.ARCHITECTURES[RS.cases()[name]["arch"]]}; fx["heater_mw"] = 0.0; fx["gt_mw_iso"] = A.gt_units * A.gt_unit_mw_iso
    t0 = time.time()
    tech2 = replace(tech, bess_eta_c=A.bess_rte, bess_eta_d=1.0)
    r = O.solve_design(prof, tech2, costs, fixed=fx, upper={"pv_mwac": A.pv_max_mwac})
    d, a = r["design"], r["annual"]
    print("status", r["status"], "%.0f s" % (time.time() - t0))
    print("as coded        : obj %.0f = %.2f $/MWh  PV %.1f  BESS %.1f MW / %.1f MWh  ely %.1f  store %.2f" % (j["lp_objective"], j["lp_objective"] / 876000, d0.pv_mwac, d0.bess_mw, d0.bess_mwh, d0.ely_mw, d0.h2_store_t))
    print("AC-usable energy: obj %.0f = %.2f $/MWh  PV %.1f  BESS %.1f MW / %.1f MWh  ely %.1f  store %.2f  h2 sold %.0f" % (r["objective"], r["objective"] / 876000, d.pv_mwac, d.bess_mw, d.bess_mwh, d.ely_mw, d.h2_store_t, a["h2_sold_t"]))
    f0 = M.financials(A, d0, j["ops"]); f1 = M.financials(A, d, a)
    print("tariff for 14 %% equity IRR: %.2f -> %.2f (%.2f %%) ; capex %.1f -> %.1f M ; LCOE %.2f -> %.2f" %
          (f0["tariff_for_equity_hurdle"], f1["tariff_for_equity_hurdle"], 100 * (f1["tariff_for_equity_hurdle"] / f0["tariff_for_equity_hurdle"] - 1),
           f0["capex_total"] / 1e6, f1["capex_total"] / 1e6, f0["lcoe"], f1["lcoe"]))
    print("first-order estimate (1-eta_d) x bess_mwh x unit cost = %.0f USD/yr = %.2f $/MWh" % ((1 - tech.bess_eta_d) * d0.bess_mwh * costs.cap["bess_mwh"], (1 - tech.bess_eta_d) * d0.bess_mwh * costs.cap["bess_mwh"] / 876000))
    json.dump(dict(design=d.as_dict(), ops=a, objective=r["objective"]), open("F_bess_ac_usable.json", "w"), indent=1)
