"""Proof, part 3: the whole AI agent, end to end, on the real demo email.

The agent's entry point (run_agent) gets DEMO_EMAIL exactly as a customer sent it.
Its AI model (the model the listing declares, via OpenRouter) reads the email; the
agent then plans, simulates and writes the reply with its attachments, as it does
live. Nothing is mocked except the email transport.

Checks:
  1. Reference: the same agent with the request typed in by hand (no AI). Its numbers
     must equal part 1's (results/planner.json).
  2. AI runs (--runs N): each must read the email correctly (vans, load limit,
     departure, rush-hour speed, runs a week, today's routes) and produce exactly
     the reference plan, savings and the "best possible plan" statement, with all
     five attachments. The model can vary between calls, so every run is scored.
  3. A follow-up reply in the same thread ("What if main roads run at 40% and we
     add a third van?") must change exactly those two settings and re-plan.

Needs OPENROUTER_API_KEY in the environment, and the network (OpenRouter, and the
U.S. Census geocoder for the five street addresses). Costs well under a cent per run.

Usage: python prove_agent.py [--runs 5]
"""
import argparse
import asyncio
import copy
import json
import os
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
RESULTS = os.path.join(HERE, "results")
sys.path.insert(0, BUILD)
sys.path.insert(0, HERE)

key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
if not key:
    sys.exit("Set OPENROUTER_API_KEY to run the AI agent (part 1 needs no key).")
os.environ["OPENAI_API_KEY"] = key
os.environ.setdefault("OPENAI_BASE_URL", "https://openrouter.ai/api/v1")
os.environ.setdefault("LLM_MODEL", json.load(open(os.path.join(BUILD, "marketplace.json")))["model"])
os.environ["AGENT_DATA_ROOT"] = os.path.join(RESULTS, "agent_data")

import demo_problem as demo   # noqa: E402
import agent                  # noqa: E402
import geocode                # noqa: E402

FILES = ["routes.csv", "route_map.png", "route_replay.gif", "route-planner-working.ipynb", "sumo-scenario.zip"]
FOLLOW_UP = "Thanks! What if main roads run at 40% and we add a third van?"

captured = {}
_extract, _locate_all = agent.extract, geocode.locate_all


async def recording_extract(*a, **kw):
    req = await _extract(*a, **kw)
    captured["req"] = copy.deepcopy(req)
    return req


async def recording_locate_all(addresses):
    found = await _locate_all(addresses)
    captured.setdefault("geocoded", {}).update({a: f for a, f in zip(addresses, found)})
    return found


agent.extract = recording_extract
geocode.locate_all = recording_locate_all


def plan_section(text):
    """The reply from the head line to the 'Total' line: plan, times, savings."""
    lines = text.splitlines()
    end = next((i for i, l in enumerate(lines) if l.startswith("Total:")), len(lines) - 1)
    return "\n".join(lines[:end + 1]).strip()


async def run(email, thread, keep_files=None, request=None):
    files = {}

    def attach(name, data):
        files[name] = data if isinstance(data, bytes) else data.encode("utf-8")
        return True

    captured.clear()
    if request is not None:   # the reference: the request typed in by hand, no AI
        async def by_hand(*a, **kw):
            captured["req"] = copy.deepcopy(request)
            return copy.deepcopy(request)
        agent.extract = by_hand
    t = time.monotonic()
    try:
        out = await agent.run_agent(email, {"thread_id": thread}, attach_fn=attach)
    finally:
        agent.extract = recording_extract
    took = time.monotonic() - t
    if keep_files:
        os.makedirs(keep_files, exist_ok=True)
        for name, data in files.items():
            with open(os.path.join(keep_files, name), "wb") as fh:
                fh.write(data)
        with open(os.path.join(keep_files, "reply.txt"), "w", encoding="utf-8") as fh:
            fh.write(out.get("text", ""))
    return out.get("text", ""), files, copy.deepcopy(captured), took


def read_checks(req):
    """Did the AI read the email's settings correctly? (name, ok, what it read)"""
    req = req or {}
    points = [{"name": p["name"]} for p in demo.POINTS]
    matched, _ = agent._match_current(req.get("current_routes"), points)
    dep = agent._clock_text(req.get("departure_time"))
    return [
        ("vans = 2", req.get("vans") == 2, req.get("vans")),
        ("load limit = 40 crates", req.get("van_capacity") == 40, req.get("van_capacity")),
        ("leaves at 08:00", dep == demo.DEPARTURE_MIN, req.get("departure_time")),
        ("main roads at 50% ('about half speed')", req.get("main_road_speed_pct") == 50, req.get("main_road_speed_pct")),
        ("runs 5 days a week", req.get("deliveries_per_week") == 5, req.get("deliveries_per_week")),
        ("today's routes, in order", matched == demo.TODAY, req.get("current_routes")),
    ]


async def main_async(runs):
    print(f"Route Planner proof, part 3: the AI agent end to end ({os.environ['LLM_MODEL']} via OpenRouter)\n")
    planner = json.load(open(os.path.join(RESULTS, "planner.json")))["demo"]
    results = {"model": os.environ["LLM_MODEL"], "runs": [], "checks": []}

    def check(name, ok, detail=""):
        results["checks"].append({"check": name, "result": "PASS" if ok else "FAIL", "detail": str(detail)})
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""), flush=True)
        return ok

    # 1. Reference run: the agent with the request typed in by hand.
    by_hand = {"depot": {}, "stops": [], "vans": demo.VANS, "van_capacity": demo.CAPACITY, "rush_hour": True,
               "departure_time": "08:00", "main_road_speed_pct": 50, "shift_hours": 0,
               "current_routes": [{"van": k + 1, "stops": s} for k, s in enumerate(demo.TODAY_NAMES)],
               "fuel_price_per_gallon": 0, "driver_cost_per_hour": 0, "deliveries_per_week": demo.RUNS_PER_WEEK,
               "remove_stops": [], "rush_hour_off": False, "unclear": ""}
    print("1. Reference: the agent with the request typed in by hand")
    ref_text, ref_files, ref_cap, took = await run(demo.DEMO_EMAIL, "ref-" + uuid.uuid4().hex,
                                                   os.path.join(RESULTS, "reference_reply"), by_hand)
    ref_plan = plan_section(ref_text)
    t, p = planner["today"], planner["plan"]
    want_lines = [f"Today:     {t['km']:.1f} km", f"This plan: {p['km']:.1f} km"]
    check("reference reply has part 1's numbers", all(w in ref_text for w in want_lines),
          "; ".join(want_lines) + f" ({took:.1f}s)")
    geo = ref_cap.get("geocoded", {})
    drift = [f"{pt['name']}" for pt in demo.POINTS if pt.get("address") and geo.get(pt["address"]) and
             (abs(geo[pt["address"]][0] - pt["lat"]) > 1e-6 or abs(geo[pt["address"]][1] - pt["lon"]) > 1e-6)]
    check("the Census geocoder still gives part 1's coordinates", not drift and len(geo) == 5,
          f"{len(geo)} addresses looked up" + (f"; moved: {', '.join(drift)}" if drift else ""))

    # 2. AI runs.
    print(f"\n2. The AI agent reading the email itself, {runs} runs")
    first_thread = None
    for k in range(1, runs + 1):
        thread = "ai-" + uuid.uuid4().hex
        first_thread = first_thread or thread
        text, files, cap, took = await run(demo.DEMO_EMAIL, thread,
                                           os.path.join(RESULTS, "ai_reply") if k == 1 else None)
        reads = read_checks(cap.get("req"))
        same_plan = plan_section(text) == ref_plan
        proven = "This is the best possible plan" in text
        have = [f for f in FILES if files.get(f)]
        ok = all(r[1] for r in reads) and same_plan and proven and len(have) == len(FILES)
        results["runs"].append({"run": k, "seconds": round(took, 1), "pass": ok,
                                "read": {n: {"ok": o, "value": v} for n, o, v in reads},
                                "same_plan_as_reference": same_plan, "says_proven_best": proven,
                                "attachments": have})
        print(f"  run {k}: {'PASS' if ok else 'FAIL'} ({took:.1f}s) - read {sum(r[1] for r in reads)}/{len(reads)} "
              f"settings right, plan {'identical to' if same_plan else 'DIFFERENT from'} the reference, "
              f"{'says' if proven else 'does NOT say'} proven best, {len(have)}/{len(FILES)} attachments")
        for n, o, v in reads:
            if not o:
                print(f"      misread: {n} - got {v!r}")
    passed = sum(r["pass"] for r in results["runs"])
    check(f"AI agent end to end: {passed}/{runs} runs fully correct", passed == runs)

    # 3. Follow-up in the first AI thread.
    print(f"\n3. Follow-up reply in the same thread: {FOLLOW_UP!r}")
    text, files, cap, took = await run(f"{FOLLOW_UP}\n\n## THE REQUEST\n{FOLLOW_UP}", first_thread,
                                       os.path.join(RESULTS, "ai_followup_reply"))
    first = text.splitlines()[0] if text else ""
    check("follow-up changes exactly vans 2 -> 3 and main roads 50 -> 40",
          "vans 2 → 3" in first and "50 → 40" in first and "added" not in first and "dropped" not in first,
          first)
    check("follow-up is re-planned and re-simulated with all attachments",
          "Saving per run" in text and all(files.get(f) for f in FILES), f"{took:.1f}s")

    failed = [c for c in results["checks"] if c["result"] == "FAIL"]
    print(f"\n{len(results['checks']) - len(failed)} of {len(results['checks'])} checks passed.")
    print(f"Replies and attachments saved in {RESULTS} (reference_reply, ai_reply, ai_followup_reply).")
    with open(os.path.join(RESULTS, "agent.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2, default=str)
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    args = ap.parse_args()
    if not os.path.exists(os.path.join(RESULTS, "planner.json")):
        sys.exit("Run part 1 first: python prove_planner.py")
    sys.exit(asyncio.run(main_async(args.runs)))


if __name__ == "__main__":
    main()
