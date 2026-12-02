"""Proof, part 2: the agent's exact planner vs a standard route-optimiser search, on bigger jobs.

Route-planning products (and the Route Planner before v11) use a heuristic search:
fast and usually very good, but never proven best. The agent now solves jobs of up
to 11 stops exactly. This compares the two on random jobs placed on the real
Indianapolis roads, with SUMO-driven times (traffic lights included):

  - stops are random points in the mapped area, snapped to the nearest road;
  - 2-3 vans with a load limit, and opening hours on some stops;
  - the search is OR-tools with guided local search, run by the agent's own code with
    the agent's own time budget (10 s, or 2 x 6 s with opening hours);
  - the exact plan is the agent's Held-Karp search (checked against brute force in part 1).

Usage: python prove_vs_search.py [--jobs 20] [--seed 3] [--out results/vs_search.json]
The search is timed, so its results can vary a little between machines; the exact
plans cannot.
"""
import argparse
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
sys.path.insert(0, BUILD)
sys.path.insert(0, HERE)
os.environ.setdefault("OPENAI_API_KEY", "not-used-by-this-proof")
os.environ.setdefault("LLM_MODEL", "openai/gpt-oss-120b")

import bruteforce as bf   # noqa: E402
import agent              # noqa: E402
import roads              # noqa: E402

SERVICE = agent.STOP_MINUTES * 60


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=20)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", default=os.path.join(HERE, "results", "vs_search.json"))
    args = ap.parse_args()
    rng = random.Random(args.seed)
    area = roads.area()
    agent._log = lambda line: None
    R = roads.Roads(roads.NET)
    print(f"Exact plan vs OR-tools search on {args.jobs} random jobs on real roads (seed {args.seed})\n")
    print(f"{'job':>4} {'stops':>5} {'vans':>4} {'windows':>7} {'exact':>9} {'search':>9} {'gap':>7}")
    rows = []
    for k in range(args.jobs):
        n = rng.choice([10, 11])
        pts = []
        while len(pts) < n + 1:
            lat = rng.uniform(area["south"] + 0.02, area["north"] - 0.02)
            lon = rng.uniform(area["west"] + 0.02, area["east"] - 0.02)
            edge, pos, gap = R.snap(lat, lon)
            if gap < 150:
                pts.append((edge, pos))
        R.prepare()
        R.apply_peak(65.0, 65.0)
        edges = [p[0] for p in pts]
        secs, _, missing = R.matrices(edges)
        if missing:
            continue
        secs = R.simulated_matrix(edges, [p[1] for p in pts], secs, log=lambda line: None)
        demands = [0] + [rng.randint(3, 15) for _ in range(n)]
        vans = rng.choice([2, 3])
        capacity = -(-sum(demands) // vans) + rng.randint(4, 12)
        windows = {}
        for s in rng.sample(range(1, n + 1), rng.randint(0, 3)):
            o = rng.choice([0, 1800, 3600])
            windows[s] = (o, o + rng.choice([3600, 5400, 7200]))
        windows = windows or None

        t = time.monotonic()
        exact = agent._solve(secs, demands, vans, capacity, SERVICE, windows, None)          # exact=True
        t_exact = time.monotonic() - t
        t = time.monotonic()
        search = agent._solve(secs, demands, vans, capacity, SERVICE, windows, None, exact=False)
        t_search = time.monotonic() - t
        if not exact:
            print(f"{k:>4} {n:>5} {vans:>4}  no plan fits (search {'found one!' if search else 'agrees'})")
            rows.append({"job": k, "stops": n, "vans": vans, "feasible": False, "search_found": bool(search)})
            continue
        e_orders = [r["seq"][1:-1] for r in exact]
        problems = bf.check_plan(e_orders, secs, demands, vans, capacity, SERVICE, windows)
        e = bf.plan_total(e_orders, secs, SERVICE, windows)
        s = None
        if search:
            s_orders = [r["seq"][1:-1] for r in search]
            if not bf.check_plan(s_orders, secs, demands, vans, capacity, SERVICE, windows):
                s = bf.plan_total(s_orders, secs, SERVICE, windows)
        gap = (s - e) / e * 100 if s is not None else None
        rows.append({"job": k, "stops": n, "vans": vans, "windows": len(windows or {}), "feasible": True,
                     "exact_van_min": round(e / 60, 2), "search_van_min": round(s / 60, 2) if s else None,
                     "gap_pct": round(gap, 3) if gap is not None else None, "exact_s": round(t_exact, 1),
                     "search_s": round(t_search, 1), "exact_plan_problems": problems})
        print(f"{k:>4} {n:>5} {vans:>4} {len(windows or {}):>7} {e / 60:>8.1f}m "
              f"{(f'{s / 60:8.1f}m') if s else '    none'} {(f'{gap:6.2f}%') if gap is not None else '    -'}"
              + (f"  RULE BROKEN: {problems}" if problems else ""), flush=True)
    R.close()

    done = [r for r in rows if r.get("feasible") and r.get("gap_pct") is not None]
    worse = [r for r in done if r["gap_pct"] > 0.01]
    better = [r for r in done if r["gap_pct"] < -0.01]
    broken = [r for r in rows if r.get("exact_plan_problems")]
    print(f"\nJobs compared: {len(done)}")
    print(f"Search matched the exact plan: {len(done) - len(worse) - len(better)}")
    print(f"Search was worse: {len(worse)}" + (f" (by {min(r['gap_pct'] for r in worse):.2f}% to "
                                               f"{max(r['gap_pct'] for r in worse):.2f}%, average "
                                               f"{sum(r['gap_pct'] for r in worse) / len(worse):.2f}%)" if worse else ""))
    print(f"Search was better than the 'exact' plan: {len(better)}  (must be 0)")
    print(f"Exact plans breaking a rule: {len(broken)}  (must be 0)")
    if done:
        print(f"Average time: exact {sum(r['exact_s'] for r in done) / len(done):.1f}s, "
              f"search {sum(r['search_s'] for r in done) / len(done):.1f}s")
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"seed": args.seed, "jobs": rows}, fh, indent=2)
    print(f"Results written to {args.out}")
    sys.exit(1 if better or broken else 0)


if __name__ == "__main__":
    main()
