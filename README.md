# Route Planner agent: evaluation

A reproducible evaluation of **Route Planner**, an AI agent that plans delivery routes
from a plain-English email. This repository contains the agent's code, the test scripts,
the raw results, and an honest account of where the agent is better than the
alternatives and where it isn't.

Everything here can be re-run on a laptop. Parts 1 and 2 need no API key and no
network, and they give the same numbers every time.

---

## Contents

1. [Summary of results](#1-summary-of-results)
2. [What the agent is and how it works](#2-what-the-agent-is-and-how-it-works)
3. [The test problem](#3-the-test-problem)
4. [How the tests were conducted](#4-how-the-tests-were-conducted)
5. [Detailed results](#5-detailed-results)
6. [Where the agent is better, and where it isn't](#6-where-the-agent-is-better-and-where-it-isnt)
7. [Limitations and threats to validity](#7-limitations-and-threats-to-validity)
8. [Reproducing the results](#8-reproducing-the-results)
9. [Repository layout](#9-repository-layout)

---

## 1. Summary of results

All figures come from runs on 2026-12-02 and are stored in [`results/`](results/).

| Question | Result | Part |
|---|---|---|
| Does the agent read a customer's email correctly? | **30 / 30** settings read correctly (6 settings × 5 runs) | 3 |
| Does it produce the right plan from the raw email? | **5 / 5** runs gave the proven-best plan, with all 5 attachments | 3 |
| Is its route search really optimal? | **300 / 300** random jobs matched an independent brute-force search; **0** rule violations in 191 plans | 1 |
| Is the demo plan the best possible? | Yes: **151.9 van-minutes**, equal to the brute-force best (0.0% gap) | 1 |
| Does the simulation agree with the plan? | Planned 151.9 vs simulated 153.7 van-minutes (**+1.2%**) | 1 |
| Is it reproducible? | **Identical** results in 3 separate runs (fingerprint `55c3b10b58cab332`) | 1 |
| Savings vs the customer's current routes (demo) | **−33.7% distance, −24.7% van time, −30.5% diesel and CO₂, −$24.65 per run** | 1 |
| vs a standard route-optimiser search (Google OR-tools, guided local search) | 20 jobs: **17 ties, 3 wins (by 0.83–2.96%), 0 losses** | 2 |
| vs `gpt-oss-120b` on its own (no tools) | The model alone: **0 / 5 optimal, +47.7% distance, +35.2% van time**; 4 of 5 answers just repeated the current routes | 4 |
| vs Claude Sonnet 5.5 on its own (no tools) | The model alone: **1 / 5 optimal, +4.0% distance, +5.4% van time** (worst +11.7%); misstated its own distance by 21.9% on average | 4 |

**In one sentence:** the AI model reads the email, and specialist code does the routing
and the maths. That combination gave the provably best plan every time. A strong model
on its own got close but was usually not optimal, and it couldn't say accurately how
long its own plan takes. The agent's own model on its own mostly didn't optimise at all.

---

## 2. What the agent is and how it works

A customer emails the agent their depot, their stops (street addresses or coordinates,
with crates and opening hours), how many vans they have, when the vans leave, and,
optionally, how the vans run today. The agent replies with a plan, what the plan saves
compared with today, and five attachments: a map, an animated replay, a CSV, a working
notebook, and the SUMO simulation itself.

The agent is a fixed pipeline. **The AI model has exactly one job: reading the email.**
Everything that produces a number is done by code, so no figure in the reply is
written by the model.

| Step | Done by |
|---|---|
| 1. Read the email into fields: stops, crates, opening hours, vans, load limit, departure, rush-hour speed, today's routes | **AI model** (`openai/gpt-oss-120b` via OpenRouter, one call). Lines with coordinates or addresses are also parsed directly by code. |
| 2. Turn street addresses into coordinates | U.S. Census Bureau geocoder |
| 3. Load the road network of central Indianapolis (~15 × 15 km) | OpenStreetMap data, converted by SUMO's `netconvert` |
| 4. Driving time between every pair of stops | **SUMO**: each leg is driven in the traffic simulator, so speed limits, one-way streets, turns and traffic lights are all included |
| 5. Choose which van visits which stops, and in what order | **Exact search** (Held-Karp dynamic programming, the agent's own Python) for up to 11 stops; **OR-tools** heuristic search above that |
| 6. Drive the plan (and today's routes) through the simulation | **SUMO**: arrival times, waits at lights, diesel and CO₂ from the HBEFA4 diesel delivery-van emission model |
| 7. Write the reply and attachments | Code (Pillow for the map and replay) |

**The exact search (step 5).** For every set of stops one van could take, it finds that
van's fastest order with Held-Karp dynamic programming. It enforces the load limit and
opening hours as it goes: a van that arrives early waits, and one that arrives late isn't
allowed. It then compares every way of splitting the stops between the vans. Because it
covers every possibility, the plan it returns is the best one for those driving times,
not just a good one. The work doubles with each extra stop, which is why the agent uses
it for up to 11 stops (under a second) and switches to OR-tools above that.

**What "best" means.** The agent minimises *total van time*: driving, plus 5 minutes'
unloading per stop, plus any waiting for a stop to open. That is what "optimal" means
throughout this evaluation.

The code in [`agent/`](agent/) is an unchanged snapshot of the agent as it ran live
(2026-10-17 onwards). `platform_llm.py` is a small helper from the hosting platform that
the agent imports for its model call.

---

## 3. The test problem

Most tests use the **"Saturday pantry run"**, the email used in the agent's live tests.
It is reproduced word for word in [`demo_problem.py`](demo_problem.py):

- 1 depot (Gleaners warehouse) and **8 food pantries** in central Indianapolis.
  4 are given as coordinates and 5 locations, including the depot, as street addresses.
- **2 vans, 40 crates each**. The pantries need 78 crates in total (6–15 each).
- The vans leave at **08:00**. *"Main roads run at about half speed in rush hour"* means
  main roads at 50% of their speed limits, and side streets at the agent's rush-hour
  floor of 58%.
- **Opening hours:** Garfield Park Food Shelf 9:00–10:30; Haughville Pantry 8:30–10:00.
- **Today's routes**, as stated in the email:
  - Van 1: Fountain Square → Butler-Tarkington → Garfield Park → Haughville
  - Van 2: Near Eastside → West Indy → Martindale Brightwood → Bates-Hendricks
- *"We run this 5 days a week."*

Costs use the agent's default assumptions: diesel at $3.60/gallon and driver time at $25/hour.

---

## 4. How the tests were conducted

There are four parts. Each one is a script in this repository, and each script writes
its raw results to `results/`.

### Part 1: planning and simulation ([`prove_planner.py`](prove_planner.py))
*No AI model, no network. Tests the code half of the agent.*

**A. Exact search vs brute force.** 300 random routing jobs are generated with a fixed
seed (7):
- 3–8 stops, 1–3 vans;
- asymmetric driving times, as with one-way streets;
- random load limits, opening hours on about 35% of stops, and a shift limit on about a third of jobs.

Each job is solved twice: once by the agent's own `_solve` function, exactly as it runs
live, and once by [`bruteforce.py`](bruteforce.py). `bruteforce.py` was written
separately and shares no code with the agent. It tries every way of splitting the stops
between the vans and every order within each van. The two answers must have the same
total van time, and every plan the agent returns must pass the brute-force rule checker:
each stop once, the load limit, opening hours, and the shift limit.

**B. The demo on real roads.**
1. The agent's own `_plan_on_roads` runs on the demo. It snaps the stops to the road
   network, drives all 72 legs in SUMO to build the driving-time table, plans, and
   simulates both the plan and today's routes.
2. Brute force is then run on *the same driving-time table*, to confirm the agent's
   plan is the best possible.
3. The simulated vans are checked: each stop is visited once, loads stay within 40 crates,
   no stop is reached after it closes, and no van leaves a stop before it opens.
4. Planned and simulated van time are compared.

**Reproducibility.** The plan and every simulated figure are hashed into a fingerprint.
Part 1 was run three times in separate processes, and the fingerprint was identical
each time.

### Part 2: exact planner vs a standard optimiser search ([`prove_vs_search.py`](prove_vs_search.py))
*No AI model, no network.*

20 random jobs (seed 3) are placed on the **real Indianapolis road network**:
- 10–11 random points in the mapped area, each snapped to a road within 150 m;
- 2–3 vans, a load limit just above the total demand divided by the vans, and opening hours on 0–3 stops;
- driving times are SUMO-driven legs at 65% of the speed limits.

Each job is solved twice, and both plans are scored with the independent brute-force
scorer:

**The algorithm being compared against: Google OR-tools' vehicle-routing solver.** It
runs exactly as configured in the agent (`_solve_once` in `agent/agent.py`). This is
what the agent used for every job before v11, and what it still uses above 11 stops.
1. *First plan:* **path cheapest arc** (`PATH_CHEAPEST_ARC`), a greedy construction.
   Each van repeatedly drives to the cheapest stop it is still allowed to visit.
2. *Improvement:* **guided local search** (`GUIDED_LOCAL_SEARCH`), a metaheuristic.
   It keeps making small changes and accepts any that lower total time: moving a stop to
   another van, swapping two stops, or reversing part of a route. When it gets stuck in
   a local optimum, it penalises the route segments that keep appearing, which pushes
   the search elsewhere.
3. *Time limit:* the agent's own budget, 10 s per job. With opening hours it runs twice
   for 6 s each, once counting waiting time in the cost and once not, and keeps the
   plan with less total van time.

Load limits are enforced as an OR-tools capacity dimension, and opening hours and
shift limits as a time dimension.

**Why a heuristic can lose:** guided local search never examines every possible plan.
It finds very good plans quickly, but it can stop at one that is close to the best
without being the best, and it can't tell whether that has happened.

**The agent's exact search:** Held–Karp dynamic programming for each van's stop order,
then every way of splitting the stops between the vans (section 2). Because it covers
every possibility, OR-tools can tie it but can never beat it. Part 1 checks that
guarantee against brute force.

### Part 3: the whole AI agent, end to end ([`prove_agent.py`](prove_agent.py))
*Uses the AI model (OpenRouter) and the Census geocoder.*

The agent's entry point, `run_agent`, is called with the demo email exactly as a
customer sent it. Nothing is mocked except the email transport.
1. **Reference run.** The same agent, with the model call replaced by the request typed
   in by hand. Its numbers must equal part 1's.
2. **Five AI runs.** In each, the model must read all six settings correctly: 2 vans,
   40 crates, 08:00, main roads at 50%, 5 runs a week, and today's routes in order.
   The reply's plan section must then be identical to the reference, the reply must
   state that the plan is the best possible, and all five attachments must be present.
3. **Follow-up.** A reply in the same thread, *"Thanks! What if main roads run at 40%
   and we add a third van?"*, must change exactly those two settings, then re-plan and
   re-simulate.

### Part 4: the agent vs AI models on their own ([`prove_llm_alone.py`](prove_llm_alone.py))
*Uses OpenRouter.*

This answers "why build an agent rather than just ask a chatbot?". Each model gets
the demo email and is asked to plan the routes itself, with no tools. The prompt is in
the script. It states the goal (least total van time, including the 5-minute unloading
and any waiting) and the rules, and asks for JSON routes plus the model's own estimate
of total km and van-minutes. Each model was asked 5 times.

Every answer is scored on **exactly the same table the agent planned on**: the same
SUMO-driven driving times and the same road distances. The scores are:
- **rule breaks:** a missing or repeated stop, more than 2 vans, over 40 crates, or a stop
  reached after it closes;
- **extra distance and extra van time** compared with the agent's plan;
- **claim error:** how far the model's own km and minutes are from what its plan really takes.

Models tested:
- `openai/gpt-oss-120b`, the agent's own model;
- `anthropic/claude-sonnet-5.5`, a frontier model;
- `openai/gpt-5.5`, also planned, **but every call was refused** because the OpenRouter
  account ran out of credit. It is not in the results.

The model answers are saved in `results/llm_alone.json`. `--rescore` re-scores them
with no key and no model calls.

---

## 5. Detailed results

### Part 1: planning and simulation, 8 / 8 checks passed ([log](results/planner.log), [data](results/planner.json))

**A. Exact search vs brute force**

| Measure | Result |
|---|---|
| Random jobs | 300 |
| Same best plan as brute force | **300 / 300** |
| ...of which no plan was possible (both agreed) | 109 |
| Van routes checked by brute force | 1,011,086 |
| Agent plans breaking a rule | **0 / 191** |

**B. The demo on real roads**

| Measure | Result |
|---|---|
| Agent's plan | 151.9 van-minutes |
| Best of every possible plan (brute force, same driving times) | 151.9 van-minutes (**gap 0.0%**) |
| Agent's own claim | "proven best" (correct) |
| Loads | van 1: 39/40, van 2: 39/40 |
| Opening hours in the simulation | Haughville reached 08:28, waited for 08:30; Garfield Park reached 09:02 (opens 09:00, closes 10:30) |
| Planned vs simulated van time | 151.9 vs 153.7 (+1.2%) |
| Same results in 3 separate runs | yes (`55c3b10b58cab332`) |

**The plan:**
- Van 1: Depot → Fountain Square (08:02) → West Indy (08:17) → Haughville (08:28, waits for 08:30) → Butler-Tarkington (08:54) → Depot (back 09:23), 33.0 km
- Van 2: Depot → Near Eastside (08:15) → Martindale Brightwood (08:27) → Bates-Hendricks (08:50) → Garfield Park (09:02) → Depot (back 09:10), 25.9 km

**Compared with today's routes** (both driven in the same SUMO simulation):

| | Today's routes | Agent's plan | Saving |
|---|---|---|---|
| Distance | 88.8 km | 58.9 km | **29.9 km (33.7%)** |
| Van time | 3 h 24 min (204 min) | 2 h 34 min (154 min) | **50.5 min (24.7%)** |
| Diesel | 12.43 L | 8.64 L | **3.79 L (30.5%)** |
| CO₂ | 32.2 kg | 22.4 kg | **9.8 kg (30.5%)** |
| Cost | $96.93 | $72.28 | **$24.65 (25.4%)** |
| At 5 runs a week | | | **$123 and 49 kg CO₂ a week** |

Maps of both plans are in [`results/ai_reply/route_map.png`](results/ai_reply/route_map.png),
and the animated replay is in [`route_replay.gif`](results/ai_reply/route_replay.gif).

### Part 2: exact planner vs OR-tools search ([log](results/vs_search.log), [data](results/vs_search.json))

| Measure | Result |
|---|---|
| Jobs (10–11 stops, real roads) | 20 |
| OR-tools found the same plan | **17 (85%)** |
| OR-tools was worse | **3 (15%)**: by 0.83%, 0.94% and 2.96% (average 1.57%) |
| OR-tools was better | **0** |
| Exact plans breaking a rule | **0** |
| Average time per job | exact **0.0 s**, OR-tools 11.7 s |

Job by job (total van time; lower is better):

| Job | Stops | Vans | Stops with opening hours | Exact (van-min) | OR-tools (van-min) | OR-tools worse by |
|---|---|---|---|---|---|---|
| 0 | 10 | 3 | 2 | 156.1 | 156.1 | tie |
| 1 | 11 | 2 | 2 | 160.6 | 160.6 | tie |
| 2 | 10 | 2 | 2 | 159.7 | 159.7 | tie |
| 3 | 10 | 2 | 2 | 147.5 | 147.5 | tie |
| 4 | 10 | 3 | 2 | 160.4 | 160.4 | tie |
| 5 | 10 | 3 | 2 | 191.7 | 191.7 | tie |
| 6 | 11 | 3 | 1 | 205.4 | 207.1 | **0.83%** |
| 7 | 10 | 3 | 2 | 185.9 | 185.9 | tie |
| 8 | 10 | 2 | 3 | 149.4 | 149.4 | tie |
| 9 | 10 | 3 | 3 | 161.4 | 161.4 | tie |
| 10 | 10 | 2 | 2 | 147.3 | 147.3 | tie |
| 11 | 11 | 3 | 0 | 157.6 | 157.6 | tie |
| 12 | 11 | 3 | 2 | 192.6 | 192.6 | tie |
| 13 | 11 | 2 | 2 | 156.2 | 156.2 | tie |
| 14 | 10 | 2 | 2 | 153.4 | 153.4 | tie |
| 15 | 10 | 3 | 2 | 142.6 | 146.8 | **2.96%** |
| 16 | 10 | 3 | 2 | 173.2 | 173.2 | tie |
| 17 | 11 | 2 | 0 | 151.6 | 151.6 | tie |
| 18 | 10 | 3 | 1 | 175.6 | 177.3 | **0.94%** |
| 19 | 11 | 2 | 0 | 157.4 | 157.4 | tie |

All three of OR-tools' misses were 3-van jobs, which have more ways to split the stops
between vans. With 20 jobs that is a pattern worth noting, not a proven effect.

On the demo itself (8 stops, part 1), OR-tools found the optimal plan too.

### Part 3: the AI agent end to end, 5 / 5 checks passed ([data](results/agent.json))

| Measure | Result |
|---|---|
| Reference run (no AI) matches part 1 | yes: 88.8 km today, 58.9 km planned |
| Census geocoder gives part 1's coordinates | yes, all 5 addresses identical |
| Settings read correctly by the AI | **30 / 30** |
| Runs whose plan is identical to the reference | **5 / 5** |
| Runs stating "best possible plan" | **5 / 5** |
| Attachments delivered | **25 / 25** |
| Time per email | 12.6–13.5 s with the AI (10.6 s for the reference run) |
| Follow-up applied exactly (vans 2→3, main roads 50→40%) | **yes**, re-planned and re-simulated, with all 5 attachments |
| Unusable model answers | The follow-up's first answer was garbled JSON; the agent's built-in retry recovered. (Logs for AI runs 1–2 weren't kept, so other retries there can't be ruled out; all 5 runs passed.) |

The full replies are in [`results/ai_reply/reply.txt`](results/ai_reply/reply.txt),
[`results/reference_reply/`](results/reference_reply/) and
[`results/ai_followup_reply/`](results/ai_followup_reply/).

### Part 4: the agent vs AI models on their own ([log](results/llm_alone.log), [data](results/llm_alone.json))

All plans are scored on the same driving-time table. On it, the agent's plan is
**58.9 km and 151.9 van-minutes**, and today's routes are 88.8 km and 199.1 van-minutes.

| Planner | Valid | Optimal | Extra distance | Extra van time (avg / worst) | Error in its own km claim | Error in its own time claim | Time per answer | Cost per answer |
|---|---|---|---|---|---|---|---|---|
| **The agent** (gpt-oss-120b + tools) | **5/5** | **5/5** | **+0.0%** | **+0.0% / +0.0%** | n/a (measured, not guessed) | n/a | ~13 s | ~$0.001 (one gpt-oss-120b call; not metered here) |
| gpt-oss-120b on its own | 5/5 | 0/5 | +47.7% | +35.2% / +52.2% | 30.1% | 16.8% | 10.7 s | $0.0009 |
| Claude Sonnet 5.5 on its own | 5/5 | 1/5 | +4.0% | +5.4% / +11.7% | 21.9% | 8.6% | 20.0 s | $0.027 |
| GPT-5.5 on its own | not run: OpenRouter credit ran out (HTTP 402) | | | | | | | |

**The individual answers:**
- **gpt-oss-120b on its own:** in 4 of 5 runs it returned *today's routes unchanged*
  (88.8 km). In the fifth it produced a different plan that was even slower (+52.2% van
  time). Its claimed distances ranged from 45 to 91 km for the same 88.8 km routes.
- **Claude Sonnet 5.5 on its own:** every plan kept the rules. One of 5 was exactly
  the agent's optimal plan. The others were +0.9%, +6.6%, +7.6% and +11.7% van time.
  It underestimated its own distance every time, claiming 42–51 km for plans of
  58.9–66.6 km.

---

## 6. Where the agent is better, and where it isn't

### Where it is clearly better
1. **Against how the vans run today:** 33.7% less distance and 24.7% less van time,
   about $25 a run. *But see the first limitation in section 7: today's routes in the
   demo were written for the test, not taken from a real business.*
2. **Against its own model working alone:** the same model, given tools, turned a plan
   that was 47.7% longer on average into the optimal one. Without tools it mostly copied
   the current routes back.
3. **Reliability against a strong model working alone:** the agent was optimal 5/5 times.
   Claude Sonnet 5.5 was optimal 1/5 times, averaging +5.4% van time and up to +11.7%.
   Over a 5-day week, an extra 5.4% of van time on this job is about 41 minutes of driver time.
4. **Numbers you can trust:** the agent's figures are measured by simulation and
   reproducible to the last digit. Models working alone misstated their own plans'
   distance by 22–30% on average, which makes their "you'll save X" claims unusable.
5. **Proof:** for up to 11 stops the agent proves its plan is the best for its driving
   times. No model working alone, and no heuristic optimiser, can say that.

### Where the advantage is small
- **Against a standard optimiser (OR-tools: greedy start plus guided local search):**
  the plans tied in 85% of jobs, and the agent was better by 0.8–3.0% in the rest.
  It was never worse. The routing-quality advantage over good
  optimisation software is real but small. The bigger differences are the proof, the
  email interface (no software, no developer), and the savings report.

### Where it isn't better, or wasn't tested
- **Commercial routing products** (OptimoRoute, Routific, Google Route Optimization)
  were **not tested**. They use live or historical traffic, which this agent doesn't
  have, and may well produce more accurate arrival times.
- **Larger jobs:** above 11 stops the agent uses OR-tools and makes no optimality
  claim. Part 2 suggests that path is 0–3% from optimal at 10–11 stops. It wasn't
  measured above that.
- **GPT-5.5 and other frontier models working alone** weren't measured (out of credit).
  A stronger model on its own may close more of the gap.

---

## 7. Limitations and threats to validity

- **The "today's routes" baseline is invented.** It was written for the demo email,
  so the 33.7% saving shows what the agent does, not what a real business would
  save. Real routes from a partner would make it real evidence.
- **Driving times are a model, not live traffic.** Road speeds are an assumption: 65%
  of the limit off-peak, and a stated share at rush hour (here 50% on main roads). They
  were calibrated once by looking up 8 legs by hand in Google Maps; distances agreed
  within about 10%. "Optimal" means optimal *for these driving times*. Because both plans
  are timed the same way, the comparison between two plans is more reliable than any
  single arrival time.
- **There is ±2% noise in simulated van time.** The same routes can simulate about 2%
  differently depending on when they start relative to the traffic-light cycles. The
  agent's own today-vs-plan comparison has this noise. On the planning table, without
  it, the van-time saving is 199.1 → 151.9 min (23.7%) instead of 24.7%. Distances are
  not affected. Part 4 avoids the noise by scoring every plan on the planning table.
  (An early version of part 4 simulated each plan separately, and one of Claude's
  answers, identical to the agent's plan, scored 2% "faster" purely from this effect.)
- **Small samples:** one demo email, 5 AI runs per test, 20 jobs in part 2 and 2 models
  in part 4. The results are consistent, but they are not large-sample statistics.
- **Part 2 is timed:** OR-tools gets a fixed number of seconds, so a faster or slower
  machine can change its plans slightly. Nothing else in parts 1 and 2 is timed.
- **Model behaviour can change:** models served through OpenRouter can be updated, so
  parts 3 and 4 may not give identical answers on a later date. The saved answers can
  be re-scored with `--rescore`.
- **Small differences from the October 2026 live emails:** this evaluation uses SUMO
  1.28.0. Its network has 25,935 roads against 26,136 in the live build, so some figures
  differ slightly from an October 17 development test (e.g. 35% → 34% distance saving).
  The plan score, 151.9 van-minutes, matches what the live agent reported by email.
- **Same author:** the agent and this evaluation were written by the same team. The
  brute-force checker was written separately from the agent and shares no code with it,
  but an outside review would strengthen the evidence.

---

## 8. Reproducing the results

Requirements: Python 3.11+ (tested on 3.13) and a POSIX shell (`sh`) for the one-time
road-network build. That means Git Bash on Windows, or any shell on Linux or macOS.

```sh
git clone https://github.com/sais03687/route-planner-agent-evaluation
cd route-planner-agent-evaluation
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # Linux/macOS: .venv/bin/python
.venv/Scripts/python setup_map.py        # builds the road network, ~1 minute
.venv/Scripts/python prove_planner.py    # part 1, ~30 s, no key
.venv/Scripts/python prove_vs_search.py  # part 2, ~4 min, no key
.venv/Scripts/python prove_llm_alone.py --rescore   # part 4 scores from the saved answers, no key
```

Parts 3 and 4 call models and need an [OpenRouter](https://openrouter.ai) key. With the
models measured here they cost about $0.15 together (GPT-5.5 would add more):

```sh
export OPENROUTER_API_KEY=...            # Windows PowerShell: $env:OPENROUTER_API_KEY="..."
.venv/Scripts/python prove_agent.py      # part 3, ~1.5 min
.venv/Scripts/python prove_llm_alone.py  # part 4, ~3 min
```

To run everything in order, use `python run_all.py` (`--quick` for 10 jobs in part 2).

**What you should see:** part 1 prints the fingerprint `55c3b10b58cab332` with the
pinned versions in `requirements.txt`. Other SUMO versions may build a slightly
different road network and give slightly different numbers. The checks should still
pass.

---

## 9. Repository layout

| Path | What it is |
|---|---|
| `agent/` | Snapshot of the Route Planner agent: `agent.py` (pipeline, exact search), `roads.py` (SUMO), `build.sh` (road-network build), `roads.osm.xml.gz` (OpenStreetMap extract, 2026-10-17), reply/map/scenario helpers |
| `demo_problem.py` | The demo email and the same request written out by hand |
| `bruteforce.py` | Independent brute-force planner and rule checker (no agent code) |
| `setup_map.py` | Copies `agent/` to `build/` and runs the agent's own `build.sh` |
| `prove_planner.py` | Part 1 |
| `prove_vs_search.py` | Part 2 |
| `prove_agent.py` | Part 3 |
| `prove_llm_alone.py` | Part 4 |
| `run_all.py` | Runs everything in order |
| `results/` | Raw results (JSON), logs, and the agent's full replies and attachments |

**Data and credits.** Map data © OpenStreetMap contributors, available under the
[Open Database License (ODbL)](https://www.openstreetmap.org/copyright). Addresses
were located with the U.S. Census Bureau Geocoder. Traffic simulation:
[Eclipse SUMO](https://eclipse.dev/sumo/). Optimisation fallback:
[Google OR-tools](https://developers.google.com/optimization).
