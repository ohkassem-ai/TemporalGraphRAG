"""Item 3: LP objective per MWh versus the full cash-flow tariff, for every finished case."""
import sys, json, glob, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, finance as F, optimize as O
from params import BASE
import run_study as RS

ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
allc = RS.cases()
print("%-26s %8s %8s %8s %8s %8s %8s | %7s %7s %7s" % ("case", "lp/MWh", "recomp", "lin0", "lin2%", "full", "lcoe", "gap%", "levy%", "tax%"))
rows = []
for f in sorted(glob.glob(ROOT + "*.json")):
    j = json.load(open(f))
    if "design" not in j:
        print(os.path.basename(f), j.get("status")); continue
    name = j["name"]
    spec = allc[name]
    A = BASE.with_(**spec.get("over", {}))
    d = O.Design(**j["design"])
    ops = j["ops"]
    tech, costs = M.lp_inputs(A)
    # recompute the LP objective from design and annual ops with the LP coefficients
    dd = d.as_dict()
    capc = sum(costs.cap[k] * dd[k] for k in O.CAP_KEYS)
    varc = costs.gt_vom * ops["gt_mwh"] + costs.pb_vom * ops["csp_e_mwh"] + costs.ely_vom * ops["ely_mwh"]
    h2 = costs.h2_price_per_t * ops["h2_sold_t"]
    recomp = capc + varc - h2
    E = ops["load_mwh"] - ops["unserved_mwh"]
    s = M.streams(A, d, ops)
    lin0 = F.tariff_for_equity_irr(s, replace(A.fin, linear_tax=True))                       # linear tax, no levy
    lin2 = F.tariff_for_equity_irr(s, replace(A.fin, linear_tax=True, elec_revenue_levy=A.land_levy))
    fin = M.financials(A, d, ops)
    full = fin["tariff_for_equity_hurdle"]
    lp = j["lp_objective"] / E
    rows.append((name, lp, recomp / E, lin0, lin2, full, fin["lcoe"]))
    print("%-26s %8.2f %8.2f %8.2f %8.2f %8.2f %8.2f | %7.2f %7.2f %7.2f   capex %.0f M  eqIRR %.4f  minDSCR %.2f" %
          (name, lp, recomp / E, lin0, lin2, full, fin["lcoe"], 100 * (full / lp - 1), 100 * (lin2 / lin0 - 1), 100 * (full / lin2 - 1),
           fin["capex_total"] / 1e6, fin["at_hurdle"]["equity_irr"], fin["at_hurdle"]["min_dscr"]))
A = BASE
tech, costs = M.lp_inputs(A)
cc = M.component_costs(A)
print("\nLP coefficients (base): levelisation %.4f  lev_h2 %.4f" % (F.levelisation_factor(A.fin), F.levelisation_factor(A.fin, A.fin.inflation)))
for k in O.CAP_KEYS:
    print("  %-14s capex %12.0f  fom %10.0f  annual %12.1f  => CRF-equivalent %.4f (annual-fom*lev)/capex %.4f" %
          (k, cc[k]["capex"], cc[k]["fom"], costs.cap[k], costs.cap[k] / cc[k]["capex"], (costs.cap[k] - cc[k]["fom"] * F.levelisation_factor(A.fin)) / cc[k]["capex"]))
print("  gt_vom %.3f pb_vom %.3f ely_vom %.3f bess_vom %.3f h2 %.1f $/t (year-1 %.1f)" % (costs.gt_vom, costs.pb_vom, costs.ely_vom, costs.bess_vom, costs.h2_price_per_t, M.variable_costs(A)["h2_price_per_t"]))
print("  tech:", tech)
