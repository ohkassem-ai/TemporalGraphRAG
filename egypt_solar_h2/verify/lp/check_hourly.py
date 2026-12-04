"""Item 6: recompute hourly balances and bounds from the saved hourly arrays of F_recommended / F_no_h2_sales."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M
from params import BASE
import run_study as RS

ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
for name in ("F_recommended", "F_no_h2_sales"):
    spec = RS.cases()[name]
    A = BASE.with_(**spec.get("over", {}))
    tech, costs = M.lp_inputs(A)
    j = json.load(open(ROOT + name + ".json"))
    d = j["design"]
    h = {k: v.astype(float) for k, v in np.load(ROOT + name + "_hourly.npz").items()}
    T = len(h["load"])
    print("=====", name, "T", T, "arrays", sorted(h))
    comp = tech.h2_comp_kwh_per_kg / tech.ely_kwh_per_kg
    k_h2 = 1.0 / tech.ely_kwh_per_kg
    nxt = (np.arange(T) + 1) % T
    # electricity
    res_e = h["pv"] + h["csp_e"] + h["bd"] + h["gt"] + h["ue"] - h["bc"] - h["el"] * (1 + comp) - h["qh"] - h["load"]
    print("elec balance residual MW: max|.| %.3e  sum %.3e" % (np.abs(res_e).max(), res_e.sum()))
    # battery
    res_b = h["be"][nxt] - h["be"] * (1 - tech.bess_self_discharge_per_h) - tech.bess_eta_c * h["bc"] + h["bd"] / tech.bess_eta_d
    print("battery balance residual MWh: max|.| %.3e  sum %.3e" % (np.abs(res_b).max(), res_b.sum()))
    res_h = h["hs"][nxt] - h["hs"] - k_h2 * h["el"] + tech.gt_kg_h2_per_mwh / 1000 * h["gt"] + h["hx"]
    print("H2 balance residual t: max|.| %.3e  sum %.3e" % (np.abs(res_h).max(), res_h.sum()))
    prof = M.profiles(A, 2009)
    print("pv_avail vs design*cf maxdiff %.3e" % np.abs(h["pv_avail"] - d["pv_mwac"] * prof.pv_cf).max())
    print("load maxdiff", np.abs(h["load"] - prof.load).max())
    chk = lambda label, v: print("  %-38s max violation %.3e" % (label, v))
    chk("pv <= pv_avail", (h["pv"] - h["pv_avail"]).max())
    chk("bc+bd <= bess_mw", (h["bc"] + h["bd"]).max() - d["bess_mw"])
    chk("be <= bess_mwh", h["be"].max() - d["bess_mwh"])
    chk("el <= ely_mw", h["el"].max() - d["ely_mw"])
    chk("hs <= h2_store_t", h["hs"].max() - d["h2_store_t"])
    chk("gt <= gt_iso*avail", (h["gt"] - d["gt_mw_iso"] * prof.gt_avail).max())
    res_t = tech.h2_reserve_hours * tech.gt_kg_h2_per_mwh / 1000 * d["gt_mw_iso"]
    chk("hs >= reserve (%.2f t)" % res_t, res_t - h["hs"].min())
    for k in ("pv", "bc", "bd", "be", "el", "hs", "gt", "hx", "ue"):
        print("  min %-3s %.3e   max %.4f   sum %.1f" % (k, h[k].min(), h[k].max(), h[k].sum()))
    both = np.minimum(h["bc"], h["bd"])
    print("simultaneous charge&discharge: hours with min(bc,bd)>0.1 MW: %d ; energy sum(min(bc,bd)) = %.0f MWh ; max %.1f MW"
          % ((both > 0.1).sum(), both.sum(), both.max()))
    net = h["bd"] - h["bc"]
    print("  net discharge MWh %.0f  net charge MWh %.0f  (gross: bd %.0f bc %.0f)" %
          (np.clip(net, 0, None).sum(), np.clip(-net, 0, None).sum(), h["bd"].sum(), h["bc"].sum()))
    print("  cycles gross %.1f  net %.1f" % (h["bd"].sum() / d["bess_mwh"], np.clip(net, 0, None).sum() / d["bess_mwh"]))
    egt = np.minimum(h["el"], h["gt"])
    print("simultaneous electrolyser & turbine: hours %d, sum min %.2f" % ((egt > 1e-3).sum(), egt.sum()))
    print("gt hours >1e-3: %d  >0.5 MW: %d  >5 MW: %d ; gt MWh %.1f ; gt max %.2f ; avail min %.3f max %.3f" %
          ((h["gt"] > 1e-3).sum(), (h["gt"] > 0.5).sum(), (h["gt"] > 5).sum(), h["gt"].sum(), h["gt"].max(), prof.gt_avail.min(), prof.gt_avail.max()))
    idx = np.where(h["gt"] > 1e-3)[0]
    print("  gt hours idx", idx.tolist(), "values", np.round(h["gt"][idx], 2).tolist())
    print("ue sum %.4e, hours ue>0.05: %d" % (h["ue"].sum(), (h["ue"] > 0.05).sum()))
    print("hs min %.3f max %.3f ; hx: hours>0 %d, max rate %.3f t/h; total %.1f" % (h["hs"].min(), h["hs"].max(), (h["hx"] > 1e-4).sum(), h["hx"].max(), h["hx"].sum()))
    print("el hours at >99%% cap: %d ; hours el<1%%: %d ; night el MWh (pv_avail<1): %.0f of %.0f" %
          ((h["el"] > 0.99 * d["ely_mw"]).sum(), (h["el"] < 0.01 * d["ely_mw"]).sum(), h["el"][h["pv_avail"] < 1].sum(), h["el"].sum()))
    # compare annual summary
    for k in ("pv_used_mwh", "bess_charge_mwh", "bess_discharge_mwh", "ely_mwh", "h2_sold_t", "gt_mwh"):
        print("  ops %-20s %.1f" % (k, j["ops"][k]))
