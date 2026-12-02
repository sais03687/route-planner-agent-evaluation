"""An independent check of route plans: written separately from the agent, shares no code with it.

It finds the best plan the slow, obvious way: every way of splitting the stops
between the vans, and every order of stops within each van. It is only practical
for small jobs (up to about 9 stops), which is exactly what it is for: checking
that the agent's fast exact search (Held-Karp, in agent.py) gets the same answer.

The rules, as the agent states them in its replies:
- each van leaves the depot at time 0 and comes back to it;
- driving from a to b takes cost[a][b] seconds;
- a van that reaches a stop before it opens waits; one that arrives after it closes
  cannot serve it, so that plan is not allowed;
- each stop takes `service` seconds to unload;
- a van carries at most `capacity` (0 = no limit) and may be out at most `shift`
  seconds (None = no limit);
- the score is total van time: the sum of each van's time out, waiting included.
"""
import itertools
import math


def van_time(order, cost, service, windows=None, shift=None):
    """Seconds out for one van visiting `order` (stop numbers, no depot); None if not allowed."""
    t, here = 0.0, 0
    for stop in order:
        t += cost[here][stop]
        if windows and stop in windows:
            opens, closes = windows[stop]
            if t > closes:
                return None
            t = max(t, opens)
        t += service
        here = stop
    t += cost[here][0]
    if shift is not None and t > shift:
        return None
    return t


def _partitions(items, max_blocks):
    """Every way to split `items` into at most max_blocks non-empty groups (each split once)."""
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for split in _partitions(rest, max_blocks):
        for k in range(len(split)):
            yield split[:k] + [[first] + split[k]] + split[k + 1:]
        if len(split) < max_blocks:
            yield split + [[first]]


def best_plan(cost, demands, vans, capacity, service, windows=None, shift=None):
    """(total seconds, [orders], plans checked) for the best plan, or (None, None, checked) if none is allowed."""
    n = len(cost) - 1
    best_for = {}
    checked = 0

    def best_order(group):
        nonlocal checked
        key = frozenset(group)
        if key not in best_for:
            best = (math.inf, None)
            for order in itertools.permutations(sorted(group)):
                checked += 1
                t = van_time(order, cost, service, windows, shift)
                if t is not None and t < best[0]:
                    best = (t, list(order))
            best_for[key] = best
        return best_for[key]

    best_total, best_orders = math.inf, None
    for split in _partitions(list(range(1, n + 1)), vans):
        if capacity and any(sum(demands[s] for s in g) > capacity for g in split):
            continue
        total, orders = 0.0, []
        for g in split:
            t, order = best_order(g)
            if order is None:
                break
            total += t
            orders.append(order)
        else:
            if total < best_total:
                best_total, best_orders = total, orders
    if best_orders is None:
        return None, None, checked
    return best_total, best_orders, checked


def check_plan(orders, cost, demands, vans, capacity, service, windows=None, shift=None):
    """Problems with a plan, as a list of sentences; [] means it keeps every rule."""
    problems = []
    n = len(cost) - 1
    visited = [s for o in orders for s in o]
    if sorted(visited) != list(range(1, n + 1)):
        problems.append(f"stops visited {sorted(visited)} instead of each of 1..{n} exactly once")
    if len(orders) > vans:
        problems.append(f"{len(orders)} vans used, only {vans} available")
    for k, o in enumerate(orders, 1):
        load = sum(demands[s] for s in o)
        if capacity and load > capacity:
            problems.append(f"van {k} carries {load}, capacity {capacity}")
        if van_time(o, cost, service, windows, shift) is None:
            problems.append(f"van {k} misses an opening window or its shift limit")
    return problems


def plan_total(orders, cost, service, windows=None, shift=None):
    return sum(van_time(o, cost, service, windows, shift) for o in orders)
