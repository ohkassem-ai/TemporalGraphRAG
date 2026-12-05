"""Does a longer life change the best design? Sizes the diesel-backed and hydrogen (rock cavern) plants on the 2009
weather year for 25, 35 and 50 years, then prices each design over each life. Writes reopt_one_year.json.

Usage: python3 -B verify/life/reopt_one_year.py"""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import model as M, run_study as RS

BASES = {"L_diesel_turbine_robust": "L_diesel_turbine_life{}_robust", "L_lean_cavern_robust": "L_lean_cavern_life{}_robust"}
LIVES = (25, 35, 50)
out = {}
for base, pat in BASES.items():
    runs = {}
    for L in LIVES:
        name = base if L == 25 else pat.format(L)
        spec = RS.cases()[name]; A = RS.case_assumptions(name)
        t0 = time.time()
        r = M.optimise(A, spec["arch"], 2009, fixed=spec.get("fixed"))
        runs[L] = (A, r)
        print(f"{name}: sized in {time.time() - t0:.0f}s", flush=True)
    res = {}
    for Ls, (_, r) in runs.items():
        d = r["design"]
        row = dict(design={k: round(v, 1) for k, v in d.as_dict().items() if v},
                   gt_mwh=r["annual"]["gt_mwh"], h2_sold_t=r["annual"]["h2_sold_t"], priced={})
        for Lp, (Ap, _) in runs.items():
            f = M.financials(Ap, d, r["annual"])
            row["priced"][Lp] = dict(lcoe=f["lcoe"], tariff=f["tariff_for_equity_hurdle"])
        res[Ls] = row
    out[base] = res
    for Ls, row in res.items():
        print(base, "sized for", Ls, row["design"], {k: round(v["lcoe"], 2) for k, v in row["priced"].items()}, flush=True)
json.dump(out, open(os.path.join(HERE, "reopt_one_year.json"), "w"), indent=1)
print("REOPT_DONE")
