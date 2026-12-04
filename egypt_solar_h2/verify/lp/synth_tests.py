"""Small synthetic problems with hand-calculated optima for optimize.solve_design."""
import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import optimize as O

OK = []
def check(label, got, want, rtol=2e-4, atol=1e-3):
    ok = abs(got - want) <= atol + rtol * abs(want)
    OK.append(ok)
    print("   %-52s got %14.5f  hand %14.5f  %s" % (label, got, want, "ok" if ok else "<<<<< MISMATCH"))

def prof(T, day_cf=1.0, load=100.0, gt_avail=1.0, pb_eff=0.4, csp=0.0, pv=True):
    hod = np.arange(T) % 24
    day = (hod < 12).astype(float)
    return O.Profiles(pv_cf=day * day_cf * (1.0 if pv else 0.0), csp_q=day * csp, t_amb=np.full(T, 25.0), load=np.full(T, float(load)),
                      gt_avail=np.full(T, gt_avail), pb_eff=np.full(T, pb_eff))

ZERO = {k: 0.0 for k in O.CAP_KEYS}
def fixzero(*free):
    return {k: 0.0 for k in O.CAP_KEYS if k not in free}

T = 48
ec = ed = np.sqrt(0.86)
for solver in ({}, dict(solver="simplex")):
    print("\n######## solver opts", solver or "default ipm, no crossover")
    # ---------------------------------------------------------------- 1. PV + battery, day/night step
    tech = O.Tech(bess_eta_c=ec, bess_eta_d=ed, bess_self_discharge_per_h=0.0, bess_min_hours=1.0, bess_max_hours=12.0)
    costs = O.Costs(cap=dict(pv_mwac=1000.0, bess_mw=300.0, bess_mwh=200.0))
    r = O.solve_design(prof(T), tech, costs, fixed=fixzero("pv_mwac", "bess_mw", "bess_mwh"), solver_opts=solver)
    d = r["design"]
    print("1. PV+battery step load:", r["status"])
    bc = 100.0 / 0.86; e = 1200.0 / ed
    check("pv_mwac", d.pv_mwac, 100 + bc); check("bess_mw", d.bess_mw, bc); check("bess_mwh", d.bess_mwh, e)
    check("objective", r["objective"], 1000 * (100 + bc) + 300 * bc + 200 * e)
    check("annual bess_cycles (=365 x 1200/E)", r["annual"]["bess_cycles"], 365 * 1200 / e)
    check("annual pv_curtailed_mwh", r["annual"]["pv_curtailed_mwh"], 0.0, atol=1.0)
    # 1b. duration bounds
    tech_b = O.Tech(bess_eta_c=ec, bess_eta_d=ed, bess_self_discharge_per_h=0.0, bess_min_hours=12.0, bess_max_hours=20.0)
    r = O.solve_design(prof(T), tech_b, costs, fixed=fixzero("pv_mwac", "bess_mw", "bess_mwh"), solver_opts=solver)
    print("1b. min duration 12 h binding:")
    check("bess_mwh = 12 x bess_mw", r["design"].bess_mwh, 12 * bc); check("bess_mw", r["design"].bess_mw, bc)
    tech_c = O.Tech(bess_eta_c=ec, bess_eta_d=ed, bess_self_discharge_per_h=0.0, bess_min_hours=1.0, bess_max_hours=8.0)
    r = O.solve_design(prof(T), tech_c, costs, fixed=fixzero("pv_mwac", "bess_mw", "bess_mwh"), solver_opts=solver)
    print("1c. max duration 8 h binding:")
    check("bess_mw = bess_mwh / 8", r["design"].bess_mw, e / 8); check("bess_mwh", r["design"].bess_mwh, e)
    # 1d. self discharge sign: must raise the requirement
    sd = 0.001
    tech_d = O.Tech(bess_eta_c=ec, bess_eta_d=ed, bess_self_discharge_per_h=sd, bess_min_hours=1.0, bess_max_hours=12.0)
    r = O.solve_design(prof(T), tech_d, costs, fixed=fixzero("pv_mwac", "bess_mw", "bess_mwh"), solver_opts=solver)
    # recursion: night: be[t+1] = be[t](1-sd) - 100/ed ending at 0 -> E = (100/ed) * sum_{k=1..12} (1-sd)^-k
    a = 1 - sd
    E = (100 / ed) * sum(a ** -k for k in range(1, 13))
    # day: be[12 h later] = E from 0: E = ec*bc*sum_{k=0..11} a^k
    bcd = E / (ec * sum(a ** k for k in range(12)))
    print("1d. self-discharge 0.1 %/h:")
    check("bess_mwh", r["design"].bess_mwh, E); check("bess_mw", r["design"].bess_mw, bcd); check("pv_mwac", r["design"].pv_mwac, 100 + bcd)

    # ---------------------------------------------------------------- 2. H2 sales from surplus PV
    tech2 = O.Tech(ely_kwh_per_kg=49.0, h2_comp_kwh_per_kg=2.0, gt_kg_h2_per_mwh=80.0, bess_eta_c=ec, bess_eta_d=ed,
                   bess_self_discharge_per_h=0.0)
    comp = 2.0 / 49.0
    costs2 = O.Costs(cap=dict(ely_mw=100.0, h2_store_t=50.0), h2_price_per_t=1000.0, ely_vom=2.0)
    fx = fixzero("ely_mw", "h2_store_t"); fx.update(pv_mwac=300.0, bess_mw=bc, bess_mwh=e)
    r = O.solve_design(prof(T), tech2, costs2, fixed=fx, solver_opts=solver)
    el = (300 - 100 - bc) / (1 + comp); h2 = el * 24 / 49.0
    print("2. H2 sales from surplus:", r["status"])
    check("ely_mw", r["design"].ely_mw, el); check("h2 sold (48 h)", r["hourly"]["hx"].sum(), h2)
    check("h2_store_t", r["design"].h2_store_t, 0.0)
    check("objective", r["objective"], 100 * el + 2.0 * el * 24 - 1000 * h2)
    check("annual h2_sold_t (x8760/48)", r["annual"]["h2_sold_t"], h2 * 8760 / 48)
    check("annual comp_mwh", r["annual"]["comp_mwh"], el * 24 * comp * 8760 / 48)
    r = O.solve_design(prof(T), tech2, costs2, fixed=fx, h2_sale_cap_t=20.0, solver_opts=solver)
    print("2b. sales cap 20 t on the horizon:")
    check("h2 sold", r["hourly"]["hx"].sum(), 20.0); check("ely_mw (uniform over 24 day hours)", r["design"].ely_mw, 20.0 * 49 / 24)
    r = O.solve_design(prof(T), tech2, costs2, fixed=fx, h2_sale_flat=True, solver_opts=solver)
    print("2c. flat offtake:")
    check("h2 sold", r["hourly"]["hx"].sum(), h2); check("hx std", r["hourly"]["hx"].std(), 0.0)
    check("h2_store_t = 12 h x half the production rate", r["design"].h2_store_t, 12 * h2 / 48)

    # ---------------------------------------------------------------- 3. turbine must run (PV + electrolyser + store + GT)
    costs3 = O.Costs(cap=dict(pv_mwac=1000.0, ely_mw=500.0, h2_store_t=50.0, gt_mw_iso=800.0), gt_vom=5.0, ely_vom=1.0)
    for res_h in (0.0, 8.0):
        tech3 = O.Tech(ely_kwh_per_kg=49.0, h2_comp_kwh_per_kg=2.0, gt_kg_h2_per_mwh=80.0, h2_reserve_hours=res_h)
        r = O.solve_design(prof(T, gt_avail=0.95), tech3, costs3, fixed=fixzero("pv_mwac", "ely_mw", "h2_store_t", "gt_mw_iso"), solver_opts=solver)
        d = r["design"]
        gt_iso = 100 / 0.95; h2n = 1200 * 0.08; el = h2n * 49 / 12; pvc = 100 + el * (1 + comp); st = h2n + res_h * gt_iso * 0.08
        print("3. PV + H2 turbine, no battery, reserve %g h:" % res_h, r["status"])
        check("gt_mw_iso (derate 0.95)", d.gt_mw_iso, gt_iso); check("ely_mw", d.ely_mw, el); check("pv_mwac", d.pv_mwac, pvc)
        check("h2_store_t", d.h2_store_t, st); check("min hs", r["hourly"]["hs"].min(), res_h * gt_iso * 0.08)
        check("objective", r["objective"], 1000 * pvc + 500 * el + 50 * st + 800 * gt_iso + 5 * 2400 + 1 * el * 24)
        check("annual gt_hours", r["annual"]["gt_hours"], 4380); check("annual gt_starts (wrap-around start missed?)", r["annual"]["gt_starts"], 365)
        check("annual h2_to_gt_t", r["annual"]["h2_to_gt_t"], 96 * 365); check("h2 sold", r["hourly"]["hx"].sum(), 0.0)
        check("ely_hours_fl", r["annual"]["ely_hours_fl"], 4380)

    # ---------------------------------------------------------------- 4. tower + TES + power block
    tech4 = O.Tech(tes_loss_per_h=0.0)
    costs4 = O.Costs(cap=dict(csp_field_mwt=300.0, tes_mwht=20.0, pb_mwt=400.0), pb_vom=3.0)
    r = O.solve_design(prof(T, csp=1.0, pv=False), tech4, costs4, fixed=fixzero("csp_field_mwt", "tes_mwht", "pb_mwt"), solver_opts=solver)
    d = r["design"]
    print("4. tower + TES + PB:", r["status"])
    check("pb_mwt", d.pb_mwt, 250.0); check("csp_field_mwt", d.csp_field_mwt, 500.0); check("tes_mwht", d.tes_mwht, 3000.0)
    check("objective", r["objective"], 300 * 500 + 20 * 3000 + 400 * 250 + 3.0 * 4800)
    tech4b = O.Tech(tes_loss_per_h=0.001)
    r = O.solve_design(prof(T, csp=1.0, pv=False), tech4b, costs4, fixed=fixzero("csp_field_mwt", "tes_mwht", "pb_mwt"), solver_opts=solver)
    a = 1 - 0.001
    E = 250 * sum(a ** -k for k in range(1, 13)); ch = E / sum(a ** k for k in range(12))
    print("4b. TES loss 0.1 %/h:")
    check("tes_mwht", r["design"].tes_mwht, E); check("csp_field_mwt", r["design"].csp_field_mwt, 250 + ch)
    # 4c. PV + heater + TES + PB
    tech4c = O.Tech(tes_loss_per_h=0.0, heater_eff=0.98)
    costs4c = O.Costs(cap=dict(pv_mwac=1000.0, heater_mw=50.0, tes_mwht=20.0, pb_mwt=400.0))
    r = O.solve_design(prof(T), tech4c, costs4c, fixed=fixzero("pv_mwac", "heater_mw", "tes_mwht", "pb_mwt"), solver_opts=solver)
    d = r["design"]
    print("4c. PV + electric heater + TES + PB:")
    check("heater_mw", d.heater_mw, 3000 / 0.98 / 12); check("pv_mwac", d.pv_mwac, 100 + 3000 / 0.98 / 12); check("pb_mwt", d.pb_mwt, 250.0); check("tes_mwht", d.tes_mwht, 3000.0)

    # ---------------------------------------------------------------- 5. nothing from nothing
    techf = O.Tech(ely_kwh_per_kg=49.0, h2_comp_kwh_per_kg=2.0, gt_kg_h2_per_mwh=80.0, bess_eta_c=ec, bess_eta_d=ed)
    costsf = O.Costs(cap={}, h2_price_per_t=1000.0)       # every capacity free, hydrogen valuable
    up = {k: 5000.0 for k in O.CAP_KEYS}
    p0 = prof(T, day_cf=0.0, csp=0.0, load=0.0)
    _as = O.annual_summary
    O.annual_summary = lambda *a, **k: {}          # load = 0 would divide by zero in served_frac (test artefact only)
    r = O.solve_design(p0, techf, costsf, upper=up, fixed=dict(pv_mwac=0.0, csp_field_mwt=0.0), solver_opts=solver)
    O.annual_summary = _as
    print("5. no sun, no load, all storage/conversion free, H2 at 1000 $/t:", r["status"])
    check("objective (must be 0)", r["objective"], 0.0, atol=1e-2); check("h2 sold", r["hourly"]["hx"].sum(), 0.0, atol=1e-4)
    p1 = prof(T, day_cf=1.0, load=100.0)
    # PV fixed at exactly the size where all PV is needed (case 1 optimum), every other capacity free: H2 sold must be 0
    pvx = 216.5                                           # 0.2209 MW above the exact need of 216.2791 MW
    r = O.solve_design(p1, techf, costsf, upper=up, fixed=dict(pv_mwac=pvx, csp_field_mwt=0.0), solver_opts=solver)
    print("5b. PV 0.22 MW above the exact need, everything else free:", r["status"])
    h2max = (pvx - 100 - bc) * 24 / (1 + comp) / 49.0
    check("h2 sold = surplus only", r["hourly"]["hx"].sum(), h2max, atol=2e-4); check("objective", r["objective"], -1000 * h2max, atol=0.2)
    # 5c. unserved-energy allowance turned into hydrogen revenue
    r = O.solve_design(p1, techf, costsf, upper=up, fixed=dict(pv_mwac=pvx, csp_field_mwt=0.0), max_unserved_frac=0.05, solver_opts=solver)
    ue = r["hourly"]["ue"]
    print("5c. as 5b but max_unserved_frac = 5 %%: ue sum %.2f MWh (cap %.1f), max ue %.2f MW vs load 100, hours ue>load %d, h2 sold %.4f t, objective %.2f"
          % (ue.sum(), 0.05 * 4800, ue.max(), (ue > 100.001).sum(), r["hourly"]["hx"].sum(), r["objective"]))
print("\nALL OK" if all(OK) else "\nSOME MISMATCHES: %d of %d" % (len(OK) - sum(OK), len(OK)))
