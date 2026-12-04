"""Limited-foresight check of the perfect-foresight LP: operate the fixed F_recommended design with a rolling-horizon
dispatch that sees only the next L hours (perfect forecast inside the window), commits 24 h, then rolls forward.
Same physics and prices as optimize.solve_design. Reserve handling: 'locked' (hs >= reserve, hard) or 'usable'
(reserve may be drawn to avoid unserved energy, penalised per tonne-hour so that it is refilled).

usage: rolling_horizon.py CASE SOURCE L1,L2,... YEAR [YEAR ...]"""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS

VOLL = 1e4

def window(prof, tech, costs, d, t0, L, be0, hs0, reserve_mode, v_b, pen_r=100.0):
    T = len(prof.load); L = min(L, T - t0)
    sl = slice(t0, t0 + L)
    lp = O.LP()
    k_h2 = 1.0 / tech.ely_kwh_per_kg; comp = tech.h2_comp_kwh_per_kg / tech.ely_kwh_per_kg; g = tech.gt_kg_h2_per_mwh / 1000.0
    R = tech.h2_reserve_hours * g * d.gt_mw_iso
    pv = lp.var("pv", L, 0.0, d.pv_mwac * prof.pv_cf[sl])
    bc = lp.var("bc", L); bd = lp.var("bd", L, cost=1e-3)          # 0.001 $/MWh: no pointless simultaneous charge/discharge
    be = lp.var("be", L + 1, 0.0, d.bess_mwh)
    el = lp.var("el", L, 0.0, d.ely_mw, cost=costs.ely_vom)
    hs = lp.var("hs", L + 1, 0.0, d.h2_store_t)
    gt = lp.var("gt", L, 0.0, d.gt_mw_iso * prof.gt_avail[sl], cost=costs.gt_vom)
    hx = lp.var("hx", L, cost=-costs.h2_price_per_t)
    ue = lp.var("ue", L, 0.0, prof.load[sl], cost=VOLL)
    rs = lp.var("rs", L, cost=pen_r if reserve_mode == "usable" else 0.0, ub=(np.inf if reserve_mode == "usable" else 0.0))
    lp.c[3][-1] = -v_b                      # terminal value of battery energy
    lp.c[5][-1] = -1.02 * costs.h2_price_per_t   # terminal value of stored hydrogen: just above the sale price, so the store is kept full
    lp.lb[3][0] = lp.ub[3][0] = be0
    lp.lb[5][0] = lp.ub[5][0] = hs0
    lp.rows([(pv, 1.0), (bd, 1.0), (gt, 1.0), (ue, 1.0), (bc, -1.0), (el, -(1.0 + comp))], prof.load[sl], prof.load[sl], L)
    lp.rows([(bc, 1.0), (bd, 1.0)], -np.inf, d.bess_mw, L)
    lp.rows([(be[1:], 1.0), (be[:-1], -(1.0 - tech.bess_self_discharge_per_h)), (bc, -tech.bess_eta_c), (bd, 1.0 / tech.bess_eta_d)], 0.0, 0.0, L)
    lp.rows([(hs[1:], 1.0), (hs[:-1], -1.0), (el, -k_h2), (gt, g), (hx, 1.0)], 0.0, 0.0, L)
    if R > 0:
        lp.rows([(hs[1:], 1.0), (rs, 1.0)], min(R, hs0) if reserve_mode == "locked" else R, np.inf, L)
    status, x, obj = lp.solve(solver="simplex", obj_scale=1e-3)
    if "ptimal" not in status:
        raise RuntimeError("window LP %s at t0=%d" % (status, t0))
    return {k: np.maximum(x[idx], 0.0) for k, idx in lp.names.items()}

def run_year(A, d, year, source, L, reserve_mode, vb_mult=1.25, commit=24, start_hour=0):
    prof = M.profiles(A, year, source); tech, costs = M.lp_inputs(A)
    comp = tech.h2_comp_kwh_per_kg / tech.ely_kwh_per_kg
    v_elec = (costs.h2_price_per_t / tech.ely_kwh_per_kg - costs.ely_vom) / (1.0 + comp)      # value of 1 MWh AC turned into hydrogen
    v_b = vb_mult * v_elec * tech.bess_eta_d
    T = len(prof.load)
    be0, hs0 = 0.5 * d.bess_mwh, d.h2_store_t
    out = {k: np.zeros(T) for k in ("pv", "bc", "bd", "el", "gt", "hx", "ue")}
    be_tr, hs_tr = np.zeros(T), np.zeros(T)
    t0 = 0
    while t0 < T:
        c = commit if (t0 > 0 or start_hour == 0) else start_hour
        c = min(c, T - t0)
        r = window(prof, tech, costs, d, t0, max(L, c), be0, hs0, reserve_mode, v_b)
        for k in out:
            out[k][t0:t0 + c] = r[k][:c]
        be_tr[t0:t0 + c], hs_tr[t0:t0 + c] = r["be"][:c], r["hs"][:c]
        be0, hs0 = float(r["be"][c]), float(r["hs"][c])
        t0 += c
    ue = out["ue"]
    return dict(year=year, source=source, L=L, reserve=reserve_mode, unserved_mwh=float(ue.sum()), hours_short=int((ue > 0.05).sum()), max_ue=float(ue.max()),
                served=1 - ue.sum() / prof.load.sum(), h2_sold_t=float(out["hx"].sum()), gt_mwh=float(out["gt"].sum()), gt_hours=int((out["gt"] > 0.5).sum()),
                hs_min=float(hs_tr.min()), ely_flh=float(out["el"].sum() / max(d.ely_mw, 1e-9)), short_days=sorted(set((np.where(ue > 0.05)[0] // 24).tolist())))

if __name__ == "__main__":
    name, source = sys.argv[1], sys.argv[2]
    Ls = [int(x) for x in sys.argv[3].split(",")]
    years = [int(y) for y in sys.argv[4:]]
    A = BASE.with_(**RS.cases()[name].get("over", {}))
    d = O.Design(**json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))["design"])
    res = []
    for year in years:
        for L in Ls:
            for mode in (("locked", "usable") if A.h2_reserve_hours > 0 and d.gt_mw_iso > 0 else ("usable",)):
                t0 = time.time()
                r = run_year(A, d, year, source, L, mode)
                res.append(r)
                print("%s %s %d  look-ahead %3d h  reserve %-6s: unserved %8.1f MWh (served %.5f) in %3d h on %2d days, max %5.1f MW | H2 sold %6.0f t | GT %6.0f MWh %3d h | hs min %5.1f t | ely FLH %.0f  [%.0f s]"
                      % (name, source, year, L, mode, r["unserved_mwh"], r["served"], r["hours_short"], len(r["short_days"]), r["max_ue"], r["h2_sold_t"], r["gt_mwh"], r["gt_hours"], r["hs_min"], r["ely_flh"], time.time() - t0), flush=True)
    json.dump(res, open("rolling_%s_%s_%s.json" % (name, source, "_".join(map(str, years))), "w"), indent=0)
