"""Proof, part 4: the AI agent vs an AI model on its own (no tools), on the same email.

Each model gets the demo email and is asked to plan the routes itself: least total
van time, every stop once, at most 2 vans, the 40-crate load limit and the opening
hours. It is also asked how far and how long its plan is. Every answer is scored on
exactly the same footing as the agent's plan, the driving-time and distance table
the agent planned on (results/demo_matrix.json: each leg driven in SUMO, traffic
lights included):
  - rules: every stop once, at most 2 vans, load limit, no stop reached after closing;
  - distance and total van time (waiting for an opening included), against the agent's;
  - the model's own claimed km and minutes, against what its plan really takes.

Scoring needs no simulation run, so it is deterministic: re-scoring the saved
answers (--rescore) needs no key and gives the same numbers every time. (Driving
each plan through a fresh SUMO run instead adds about +/-2% noise to van time, from
where the vans meet the traffic-light cycles; see the README.)

Needs results/planner.json and results/demo_matrix.json from prove_planner.py.
Usage: python prove_llm_alone.py [--runs 5] [--models a,b,c]   (needs OPENROUTER_API_KEY)
       python prove_llm_alone.py --rescore                      (no key; scores saved answers)
"""
import argparse
import json
import os
import re
import sys
import time

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
RESULTS = os.path.join(HERE, "results")
sys.path.insert(0, BUILD)
sys.path.insert(0, HERE)
os.environ.setdefault("OPENAI_API_KEY", "not-used-here")
os.environ.setdefault("LLM_MODEL", "openai/gpt-oss-120b")

import bruteforce as bf          # noqa: E402
import demo_problem as demo      # noqa: E402
import agent                     # noqa: E402  (only its name matching, as the agent reads "today's routes")

MODELS = ["openai/gpt-oss-120b", "anthropic/claude-sonnet-5.5", "openai/gpt-5.5"]
PROMPT = """Plan the delivery routes for the request below. You have no tools: plan it yourself.

Goal: the least total van time (driving, plus 5 minutes unloading at each stop, plus any time spent
waiting for a stop to open). Every stop must be visited exactly once by one van. Each van starts and
ends at the depot, carries at most the stated load, and must reach a stop before it closes (a van
that arrives before a stop opens waits). Use at most the number of vans stated.

Answer with JSON only, in exactly this shape:
{"vans": [{"van": 1, "stops": ["<stop name exactly as written>", "..."]}],
 "estimated_total_km": <number>, "estimated_total_van_minutes": <number>}

REQUEST:
""" + demo.DEMO_EMAIL


def ask(model, key):
    t = time.monotonic()
    r = httpx.post("https://openrouter.ai/api/v1/chat/completions", timeout=300,
                   headers={"Authorization": f"Bearer {key}"},
                   json={"model": model, "messages": [{"role": "user", "content": PROMPT}]})
    r.raise_for_status()
    body = r.json()
    text = body["choices"][0]["message"].get("content") or ""
    cost = (body.get("usage") or {}).get("cost")
    return text, time.monotonic() - t, cost


def parse(text):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return None


def late_stops(seqs, secs, names):
    """Stops a van reaches after they close, on the planning driving times."""
    out = []
    for order in seqs:
        t, here = 0.0, 0
        for stop in order:
            t += secs[here][stop]
            if stop in demo.WINDOWS:
                opens, closes = demo.WINDOWS[stop]
                if t > closes:
                    out.append(names[stop])
                t = max(t, opens)
            t += demo.STOP_SECONDS
            here = stop
    return out


def van_minutes(seqs, secs):
    """Total van time on the planning driving times, waiting for openings included."""
    total = 0.0
    for order in seqs:
        t, here = 0.0, 0
        for stop in order:
            t += secs[here][stop]
            if stop in demo.WINDOWS:
                t = max(t, demo.WINDOWS[stop][0])
            t += demo.STOP_SECONDS
            here = stop
        total += t + secs[here][0]
    return total / 60


def route_km(seqs, metres):
    return sum(metres[a][b] for o in seqs for a, b in zip([0] + o, o + [0])) / 1000


def score(row, matrix, agent_km, agent_min):
    """Score one model answer on the table the agent planned on."""
    secs, metres, names = matrix["secs"], matrix["metres"], matrix["names"]
    data = parse(row.get("answer") or "")
    if not isinstance(data, dict) or not isinstance(data.get("vans"), list):
        row.update(parsed=False, valid=False, problems=["unreadable answer"])
        return row
    raw = [{"van": v.get("van"), "stops": v.get("stops")} for v in data["vans"] if isinstance(v, dict)]
    seqs, why = agent._match_current(raw, [{"name": n} for n in names])
    row.update(parsed=True, routes=raw)
    if seqs is None:
        row.update(valid=False, problems=[f"stop names not recognised ({why})"])
        return row
    problems = [p for p in bf.check_plan(seqs, secs, demo.DEMANDS, demo.VANS, demo.CAPACITY, demo.STOP_SECONDS)]
    late = late_stops(seqs, secs, names)
    if late:
        problems.append("reached after closing: " + ", ".join(late))
    km, mins = route_km(seqs, metres), van_minutes(seqs, secs)
    row.update(valid=not problems, problems=problems, km=round(km, 2), van_min=round(mins, 1),
               same_as_today=sorted(map(tuple, seqs)) == sorted(map(tuple, demo.TODAY)),
               same_as_agent=sorted(map(tuple, seqs)) == sorted(map(tuple, matrix["agent_plan"])),
               extra_km_pct=round((km - agent_km) / agent_km * 100, 1),
               extra_time_pct=round((mins - agent_min) / agent_min * 100, 1))
    est_km, est_min = data.get("estimated_total_km"), data.get("estimated_total_van_minutes")
    row.update(est_km=est_km, est_van_min=est_min)
    if isinstance(est_km, (int, float)) and est_km > 0:
        row["km_claim_error_pct"] = round((est_km - km) / km * 100, 1)
    if isinstance(est_min, (int, float)) and est_min > 0:
        row["time_claim_error_pct"] = round((est_min - mins) / mins * 100, 1)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--models", default=",".join(MODELS))
    ap.add_argument("--rescore", action="store_true",
                    help="score the answers saved in results/llm_alone.json again; no model calls, no key")
    args = ap.parse_args()
    out_path = os.path.join(RESULTS, "llm_alone.json")
    matrix = json.load(open(os.path.join(RESULTS, "demo_matrix.json")))
    planner = json.load(open(os.path.join(RESULTS, "planner.json")))["demo"]
    names = matrix["names"]
    matrix["agent_plan"] = [[names.index(n) for n in v["stops"]] for v in planner["simulation"]["plan"]]
    agent_km, agent_min = route_km(matrix["agent_plan"], matrix["metres"]), van_minutes(matrix["agent_plan"],
                                                                                        matrix["secs"])
    today_km, today_min = route_km(demo.TODAY, matrix["metres"]), van_minutes(demo.TODAY, matrix["secs"])
    print("Part 4: AI models on their own vs the agent")
    print(f"Agent (proven best): {agent_km:.1f} km, {agent_min:.1f} van-min, all rules kept")
    print(f"Today's routes:      {today_km:.1f} km, {today_min:.1f} van-min")
    print("All plans scored on the same driving-time table (each leg driven in SUMO, traffic lights included)\n")

    if args.rescore:
        keep = ("model", "run", "seconds", "cost_usd", "answer", "error")
        rows = [{k: r[k] for k in keep if k in r} for r in json.load(open(out_path))["runs"]]
        models = list(dict.fromkeys(r["model"] for r in rows))
    else:
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            sys.exit("Set OPENROUTER_API_KEY, or use --rescore to score the saved answers.")
        models, rows = args.models.split(","), []
        for model in models:
            for k in range(1, args.runs + 1):
                row = {"model": model, "run": k}
                try:
                    text, took, cost = ask(model, key)
                    row.update(seconds=round(took, 1), cost_usd=cost, answer=text[:4000])
                except Exception as exc:
                    row.update(error=f"{type(exc).__name__}: {exc}"[:200])
                rows.append(row)

    for row in rows:
        if "error" in row:
            print(f"{row['model']} run {row['run']}: call failed ({row['error'][:90]})")
            continue
        score(row, matrix, agent_km, agent_min)
        if "km" not in row:
            print(f"{row['model']} run {row['run']}: {'; '.join(row['problems'])}")
            continue
        tag = " [= today's routes]" if row["same_as_today"] else (" [= the agent's plan]" if row["same_as_agent"] else "")
        print(f"{row['model']} run {row['run']}: {'VALID' if row['valid'] else 'BREAKS RULES'}, "
              f"{row['km']:.1f} km ({row['extra_km_pct']:+.1f}%), {row['van_min']:.1f} van-min "
              f"({row['extra_time_pct']:+.1f}%); claimed {row.get('est_km')} km / {row.get('est_van_min')} min{tag}"
              + (f"; {'; '.join(row['problems'])}" if row["problems"] else ""), flush=True)

    print("\nSummary (the agent: valid and optimal every time, +0.0%)")
    print(f"{'model':<30}{'valid':>7}{'optimal':>9}{'extra km':>10}{'extra time':>12}"
          f"{'km claim err':>14}{'time claim err':>16}")
    summary = {}
    for model in models:
        rs = [r for r in rows if r["model"] == model and "error" not in r]
        if not rs:
            err = next(r["error"] for r in rows if r["model"] == model)
            print(f"{model:<30}  not run ({err[:70]})")
            summary[model] = {"runs": 0, "not_run": err}
            continue

        def avg(key, absolute=False):
            v = [abs(r[key]) if absolute else r[key] for r in rs if r.get(key) is not None]
            return round(sum(v) / len(v), 1) if v else None

        valid = sum(1 for r in rs if r.get("valid"))
        optimal = sum(1 for r in rs if r.get("valid") and abs(r.get("extra_time_pct", 99)) < 0.05)
        s = {"runs": len(rs), "valid": valid, "optimal": optimal,
             "same_as_today": sum(1 for r in rs if r.get("same_as_today")),
             "avg_extra_km_pct": avg("extra_km_pct"), "avg_extra_time_pct": avg("extra_time_pct"),
             "worst_extra_time_pct": max((r["extra_time_pct"] for r in rs if "extra_time_pct" in r), default=None),
             "avg_abs_km_claim_error_pct": avg("km_claim_error_pct", True),
             "avg_abs_time_claim_error_pct": avg("time_claim_error_pct", True)}
        summary[model] = s

        def fmt(x, sign=True):
            return "-" if x is None else (f"{x:+.1f}%" if sign else f"{x:.1f}%")

        print(f"{model:<30}{valid:>3}/{len(rs):<3}{optimal:>5}/{len(rs):<3}{fmt(s['avg_extra_km_pct']):>10}"
              f"{fmt(s['avg_extra_time_pct']):>12}{fmt(s['avg_abs_km_claim_error_pct'], False):>14}"
              f"{fmt(s['avg_abs_time_claim_error_pct'], False):>16}")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"agent": {"km": round(agent_km, 2), "van_min": round(agent_min, 1)},
                   "today": {"km": round(today_km, 2), "van_min": round(today_min, 1)},
                   "summary": summary, "runs": rows}, fh, indent=2, default=str)
    print(f"\nResults written to {out_path}")


if __name__ == "__main__":
    main()
