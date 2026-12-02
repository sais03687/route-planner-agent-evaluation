"""Run the whole proof in order and print a one-screen summary.

  python run_all.py            everything (part 3 only if OPENROUTER_API_KEY is set)
  python run_all.py --quick    10 head-to-head jobs instead of 20

Steps: build the road network (once) -> part 1 twice in separate processes (the
two fingerprints must match) -> part 2 -> part 3 -> part 4.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
R = os.path.join(HERE, "results")


def step(title, args):
    print(f"\n===== {title} =====", flush=True)
    return subprocess.run([PY, "-u"] + args, cwd=HERE).returncode


def main():
    quick = "--quick" in sys.argv
    status = {}
    if step("Build the road network", ["setup_map.py"]) != 0:
        sys.exit("road network build failed")
    status["part 1: planning + simulation"] = step("Part 1", ["prove_planner.py"]) == 0
    step("Part 1 again, fresh process (determinism)",
         ["prove_planner.py", "--random", "20", "--no-search", "--out", os.path.join(R, "planner_repeat.json")])
    a = json.load(open(os.path.join(R, "planner.json")))["demo"]["fingerprint"]
    b = json.load(open(os.path.join(R, "planner_repeat.json")))["demo"]["fingerprint"]
    status[f"same numbers twice ({a} = {b})"] = a == b
    status["part 2: exact vs OR-tools search"] = step(
        "Part 2", ["prove_vs_search.py", "--jobs", "10" if quick else "20"]) == 0
    if os.environ.get("OPENROUTER_API_KEY"):
        status["part 3: AI agent end to end"] = step("Part 3", ["prove_agent.py"]) == 0
        status["part 4: AI models on their own (ran)"] = step("Part 4", ["prove_llm_alone.py"]) == 0
    else:
        print("\n(parts 3 and 4 skipped: set OPENROUTER_API_KEY to run the AI agent and the models on their own)")
    print("\n===== Summary =====")
    for name, ok in status.items():
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    sys.exit(0 if all(status.values()) else 1)


if __name__ == "__main__":
    main()
