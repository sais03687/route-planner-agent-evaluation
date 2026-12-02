"""Proof, part 1: the planning and simulation half of the Route Planner.

Runs the agent's own code (a copy in build/, made by setup_map.py) with no AI model
and no network, and checks it against bruteforce.py, which shares no code with it.

  A. Exact search vs brute force, on random jobs with capacity, opening hours and shift limits.
  B. The demo job on the real Indianapolis road network, driven in SUMO:
     - the agent's plan equals the brute-force best on the same driving times
     - a plain OR-tools search (what the agent used before v11) is compared with it
     - the simulated vans keep every rule: each stop once, capacity, opening hours
     - planned and simulated van time agree
     - what the plan saves against today's routes, both simulated the same way

Usage: python prove_planner.py [--out results/planner.json] [--random 300] [--seed 7]
"""
import argparse
import hashlib
import json
import math
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
sys.path.insert(0, BUILD)
sys.path.insert(0, HERE)
# The agent builds its model client when imported; this half never calls it.
os.environ.setdefault("OPENAI_API_KEY", "not-used-by-the-planning-proof")
os.environ.setdefault("LLM_MODEL", "openai/gpt-oss-120b")

import bruteforce as bf          # noqa: E402  (independent)
import demo_problem as demo      # noqa: E402
import agent                     # noqa: E402  (the agent's own code)

PASS, FAIL = "PASS", "FAIL"
checks = []


def check(name, ok, detail=""):
    checks.append({"check": name, "result": PASS if ok else FAIL, "detail": detail})
    print(f"  [{PASS if ok else FAIL}] {name}" + (f" - {detail}" if detail else ""), flush=True)
    return ok


def hm(seconds):
    m = round(seconds / 60)
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def clock(offset_s):
    t = demo.DEPARTURE_MIN + offset_s / 60
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


# ── A. exact search vs brute force on random jobs ─────────────────────────────
def random_job(rng, n):
    pts = [(rng.uniform(0, 10000), rng.uniform(0, 10000)) for _ in range(n + 1)]
    # Asymmetric, like one-way streets: a->b and b->a differ.
    cost = [[0.0 if i == j else round(math.dist(pts[i], pts[j]) * rng.uniform(1.0, 1.5) / 9.0, 1)
             for j in range(n + 1)] for i in range(n + 1)]
    demands = [0] + [rng.randint(1, 15) for _ in range(n)]
    vans = rng.randint(1, 3)
    capacity = 0 if rng.random() < 0.25 else rng.randint(max(demands), max(max(demands), sum(demands)))
    windows = {}
    for s in range(1, n + 1):
        if rng.random() < 0.35:
            o = rng.uniform(0, 3000)
            windows[s] = (round(o, 1), round(o + rng.uniform(600, 4000), 1))
    shift = rng.choice([None, None, rng.uniform(2400, 9000)])
    service = rng.choice([0, 120, 300])
    return cost, demands, vans, capacity, service, windows or None, shift


def part_a(count, seed):
    print(f"\nA. Exact search vs brute force on {count} random jobs (seed {seed})", flush=True)
    rng = random.Random(seed)
    agent._log = lambda line: None   # quiet: the agent logs every search
    agree = feasible_ok = infeasible_agree = rule_bad = 0
    plans_checked = 0
    worst = []
    t0 = time.monotonic()
    for k in range(count):
        n = 8 if k % 15 == 0 else rng.randint(3, 7)
        cost, demands, vans, cap, service, windows, shift = random_job(rng, n)
        want, orders, checked_n = bf.best_plan(cost, demands, vans, cap, service, windows, shift)
        plans_checked += checked_n
        routes = agent._solve(cost, demands, vans, cap, service, windows, shift)   # exact=True, as the agent runs it
        if want is None:
            if not routes:
                infeasible_agree += 1
                agree += 1
            else:
                worst.append((k, "agent found a plan where brute force says none is allowed"))
            continue
        if not routes:
            worst.append((k, f"agent found no plan; brute force {want:.1f}"))
            continue
        got_orders = [r["seq"][1:-1] for r in routes]
        problems = bf.check_plan(got_orders, cost, demands, vans, cap, service, windows, shift)
        if problems:
            rule_bad += 1
            worst.append((k, "; ".join(problems)))
            continue
        feasible_ok += 1
        got = bf.plan_total(got_orders, cost, service, windows, shift)
        if abs(got - want) < 1e-6:
            agree += 1
        else:
            worst.append((k, f"agent {got:.1f} s, brute force {want:.1f} s"))
    secs = time.monotonic() - t0
    check("exact search finds the brute-force best on every random job", agree == count,
          f"{agree}/{count} agree ({infeasible_agree} correctly found impossible), "
          f"{plans_checked:,} van routes checked by brute force, {secs:.1f}s")
    check("every plan the exact search returns keeps every rule", rule_bad == 0,
          f"{feasible_ok} plans checked for capacity, windows, shift, each stop once")
    for k, why in worst[:5]:
        print(f"      job {k}: {why}")
    return {"jobs": count, "seed": seed, "agree": agree, "infeasible_agree": infeasible_agree,
            "van_routes_checked": plans_checked, "disagreements": worst}


# ── B. the demo on real roads ────────────────────────────────────────────────
def part_b(compare_search=True):
    print("\nB. The demo job on real Indianapolis roads, simulated in SUMO", flush=True)
    points = [{"name": p["name"], "lat": p["lat"], "lon": p["lon"]} for p in demo.POINTS]
    names = [p["name"] for p in points]
    t0 = time.monotonic()
    out = agent._plan_on_roads(points, demo.DEMANDS, demo.VANS, demo.CAPACITY, demo.SPEEDS,
                               demo.WINDOWS, demo.SHIFT_S, demo.TODAY)
    took = time.monotonic() - t0
    if not check("the agent plans the demo on real roads", out is not None and out["routes"], f"{took:.1f}s"):
        return None
    routes, today, secs, metres = out["routes"], out["today"], out["secs"], out["metres"]
    svc, win = demo.STOP_SECONDS, demo.WINDOWS
    # The driving-time table the plan was made on, so other plans can be scored on it too.
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", "demo_matrix.json"), "w", encoding="utf-8") as fh:
        json.dump({"names": names, "secs": secs, "metres": metres}, fh)

    # 1. Optimal: brute force on the very driving times the agent planned with.
    want, bf_orders, n_checked = bf.best_plan(secs, demo.DEMANDS, demo.VANS, demo.CAPACITY, svc, win, demo.SHIFT_S)
    plan_orders = [r["seq"][1:-1] for r in routes]
    got = bf.plan_total(plan_orders, secs, svc, win, demo.SHIFT_S)
    check("agent's plan = brute-force best on the same driving times", abs(got - want) < 1e-6,
          f"agent {got / 60:.1f} van-min, best of every plan {want / 60:.1f} van-min "
          f"({n_checked:,} van routes checked); agent says proven={routes[0].get('proven')}")

    # 2. What a plain heuristic search gives (OR-tools, as the agent ran before v11).
    search = None
    if compare_search:
        heur = agent._solve(secs, demo.DEMANDS, demo.VANS, demo.CAPACITY, svc, win, demo.SHIFT_S, exact=False)
        h_orders = [r["seq"][1:-1] for r in heur]
        h_total = bf.plan_total(h_orders, secs, svc, win, demo.SHIFT_S)
        gap = (h_total - want) / want * 100
        search = {"van_min": round(h_total / 60, 2), "gap_pct": round(gap, 2),
                  "routes": [[names[s] for s in o] for o in h_orders]}
        print(f"  [info] OR-tools search alone: {h_total / 60:.1f} van-min, {gap:.2f}% above the proven best "
              f"(timed search, so this can vary slightly by machine)")

    # 3. The simulated vans keep every rule.
    problems = bf.check_plan(plan_orders, secs, demo.DEMANDS, demo.VANS, demo.CAPACITY, svc, win, demo.SHIFT_S)
    check("plan visits each stop once, within capacity", not problems, "; ".join(problems) or
          ", ".join(f"van {r['van']} load {sum(demo.DEMANDS[s] for s in r['seq'][1:-1])}/{demo.CAPACITY}"
                    for r in routes))
    sim_ok, sim_notes = True, []
    for r in routes:
        stops = r["seq"][1:-1]
        if not r.get("complete") or len(r["arrive_s"]) != len(stops):
            sim_ok = False
            sim_notes.append(f"van {r['van']} did not finish in the simulation")
            continue
        leaves = r["arrive_s"][1:] + [r["back_s"]]
        for s, arr, nxt in zip(stops, r["arrive_s"], leaves):
            if s in win:
                opens, closes = win[s]
                if arr > closes:
                    sim_ok = False
                    sim_notes.append(f"{names[s]} reached {clock(arr)}, after it closes {clock(closes)}")
                elif nxt < opens + svc:
                    sim_ok = False
                    sim_notes.append(f"{names[s]}: van left before it opened")
                else:
                    sim_notes.append(f"{names[s]} reached {clock(arr)} (open {clock(opens)}-{clock(closes)})")
    check("simulated vans finish, arrive before closing, wait for opening", sim_ok, "; ".join(sim_notes))

    # 4. Planned vs simulated.
    planned = agent._van_time(routes, secs, svc, win)
    simulated = sum(r["back_s"] for r in routes)
    diff = (simulated - planned) / planned * 100
    check("planned and simulated van time agree within 3%", abs(diff) <= 3,
          f"planned {planned / 60:.1f}, simulated {simulated / 60:.1f} van-min ({diff:+.1f}%)")

    # 5. Savings against today's routes, both simulated the same way.
    tp = agent._totals(routes, demo.FUEL_PRICE_PER_GALLON, demo.DRIVER_COST_PER_HOUR)
    tt = agent._totals(today, demo.FUEL_PRICE_PER_GALLON, demo.DRIVER_COST_PER_HOUR)
    check("today's routes simulated to the end too", all(r.get("complete") for r in today))
    saving = {k: tt[k] - tp[k] for k in tp}
    print(f"\n  {'':<11}{'distance':>10}{'van time':>14}{'diesel':>9}{'CO2':>8}{'cost':>8}")
    for label, t in (("Today", tt), ("Agent plan", tp), ("Saving", saving)):
        print(f"  {label:<11}{t['km']:>8.1f} km{hm(t['hours'] * 3600):>14}{t['fuel_l']:>7.1f} L"
              f"{t['co2_kg']:>6.0f} kg{t['cost']:>7.0f} $")
    print(f"  Saving per run: {saving['km'] / tt['km'] * 100:.0f}% of the distance; at {demo.RUNS_PER_WEEK} runs a "
          f"week about ${saving['cost'] * demo.RUNS_PER_WEEK:.0f} and {saving['co2_kg'] * demo.RUNS_PER_WEEK:.0f} kg CO2")
    print("\n  The plan:")
    for r in routes:
        stops = " -> ".join(f"{names[s]} ({clock(a)})" for s, a in zip(r["seq"][1:-1], r["arrive_s"]))
        print(f"    Van {r['van']}: Depot -> {stops} -> Depot (back {clock(r['back_s'])}), {r['km']:.1f} km")

    def rnd(x, d=3):
        return round(x, d)

    sim = {"plan": [{"van": r["van"], "stops": [names[s] for s in r["seq"][1:-1]],
                     "arrive": [rnd(a, 1) for a in r["arrive_s"]], "back": rnd(r["back_s"], 1),
                     "km": rnd(r["km"]), "fuel_l": rnd(r["fuel_l"], 4), "co2_kg": rnd(r["co2_kg"], 4)}
                    for r in routes],
           "today": [{"van": r["van"], "back": rnd(r["back_s"], 1), "km": rnd(r["km"]),
                      "fuel_l": rnd(r["fuel_l"], 4)} for r in today],
           "matrix_van_min_best": rnd(want / 60, 3)}
    fingerprint = hashlib.sha256(json.dumps(sim, sort_keys=True).encode()).hexdigest()[:16]
    print(f"\n  fingerprint of the plan and simulation: {fingerprint}")
    return {"seconds": round(took, 1), "best_van_min": rnd(want / 60, 2), "agent_van_min": rnd(got / 60, 2),
            "van_routes_checked": n_checked, "search_only": search,
            "planned_van_min": rnd(planned / 60, 2), "simulated_van_min": rnd(simulated / 60, 2),
            "today": {k: rnd(v, 2) for k, v in tt.items()}, "plan": {k: rnd(v, 2) for k, v in tp.items()},
            "saving": {k: rnd(v, 2) for k, v in saving.items()}, "simulation": sim, "fingerprint": fingerprint}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "results", "planner.json"))
    ap.add_argument("--random", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-search", action="store_true", help="skip the 12-second OR-tools comparison")
    args = ap.parse_args()
    if not os.path.exists(os.path.join(BUILD, "roads.net.xml")):
        sys.exit("The road network is not built yet: run  python setup_map.py  first.")
    print("Route Planner proof, part 1: planning and simulation (no AI model, no network)")
    log = agent._log
    a = part_a(args.random, args.seed)
    agent._log = log
    b = part_b(compare_search=not args.no_search)
    failed = [c for c in checks if c["result"] == FAIL]
    print(f"\n{len(checks) - len(failed)} of {len(checks)} checks passed.")
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"checks": checks, "random_jobs": a, "demo": b}, fh, indent=2)
    print(f"Results written to {args.out}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
