# -*- coding: utf-8 -*-
"""Promise Guard - queueing math (pure Python, no Odoo import).

The order-fulfilment system is treated as a FIFO queue:

* Demand  : confirmed sales orders arrive with a quantity (units).
* Service : the plant/warehouse ships units at a measured rate lambda
            (throughput, units/day) observed over a sliding window.
* Backlog : units confirmed but not yet shipped (work in progress, L).

Little's Law (L = lambda * W) links the three averages. But lambda (units
shipped per calendar day) also counts the days the plant was idle, so it
under-estimates how fast a queue really drains. The rate that matters for an
order joining the queue is the service rate mu: units shipped per *busy* day
(a day during which the backlog was not empty). Their ratio is utilisation:

        rho = lambda / mu            (share of time the plant is busy)

For one specific order, the time to clear it is the work already ahead of it
plus its own quantity, drained at rate mu:

        lead_time_days = (backlog_ahead + own_qty) / mu

Everything here works on plain tuples so it can be unit-tested without Odoo.

    demand     : list of Order(order_id, confirmed_at: datetime, qty: float)
    deliveries : list of Delivery(order_id, done_at: datetime, qty: float)
"""
from collections import defaultdict, namedtuple
from datetime import timedelta

Order = namedtuple("Order", "order_id confirmed_at qty")
Delivery = namedtuple("Delivery", "order_id done_at qty")
Estimate = namedtuple("Estimate", "realistic_at lead_days ahead_qty own_qty rate method")

DAY = 86400.0


def days_between(start, end):
    """Signed difference end - start in (fractional) days."""
    return (end - start).total_seconds() / DAY


def throughput(deliveries, at, window_days):
    """Units shipped per day during the window (at - window_days, at]."""
    if window_days <= 0:
        return 0.0
    start = at - timedelta(days=window_days)
    shipped = sum(d.qty for d in deliveries if start < d.done_at <= at)
    return shipped / float(window_days)


def delivered_by(deliveries, at):
    """{order_id: units shipped up to and including `at`}."""
    done = defaultdict(float)
    for d in deliveries:
        if d.done_at <= at:
            done[d.order_id] += d.qty
    return done


def backlog(demand, deliveries, at, confirmed_before=None, exclude=None):
    """Units confirmed by `at` and still not shipped at `at`.

    confirmed_before: only count orders confirmed strictly before this instant
                      (the orders that are *ahead* in a FIFO queue).
    exclude:          an order id to leave out (the order being evaluated).
    """
    done = delivered_by(deliveries, at)
    total = 0.0
    for o in demand:
        if o.order_id == exclude or o.confirmed_at > at:
            continue
        if confirmed_before is not None and o.confirmed_at >= confirmed_before:
            continue
        total += max(o.qty - done.get(o.order_id, 0.0), 0.0)
    return total


def busy_days(demand, deliveries, start, end):
    """Days within (start, end] during which the backlog was > 0.

    Exact event sweep: +qty when an order is confirmed, -qty when units ship.
    """
    events = [(o.confirmed_at, 1, o.qty) for o in demand]
    events += [(d.done_at, 0, -d.qty) for d in deliveries]
    events.sort(key=lambda e: (e[0], e[1]))  # ship before confirm at equal instants
    level, busy, prev = 0.0, 0.0, None
    eps = 1e-9
    for when, _kind, delta in events:
        if prev is not None and level > eps:
            lo, hi = max(prev, start), min(when, end)
            if hi > lo:
                busy += days_between(lo, hi)
        level += delta
        prev = when
    if prev is not None and level > eps and end > max(prev, start):
        busy += days_between(max(prev, start), end)
    return busy


def last_shipment(deliveries, at):
    """Instant of the last shipment at or before `at` (None if none)."""
    past = [d.done_at for d in deliveries if d.done_at <= at]
    return max(past) if past else None


def service_rate(demand, deliveries, at, window_days):
    """mu: units shipped per busy day during the window (at - window_days, at].

    Busy time is counted only up to the last shipment of the window: work in
    progress after it has not produced any output yet and would bias mu down.
    """
    start = at - timedelta(days=window_days)
    window = [d for d in deliveries if start < d.done_at <= at]
    if not window:
        return 0.0
    shipped = sum(d.qty for d in window)
    busy = busy_days(demand, deliveries, start, max(d.done_at for d in window))
    return shipped / busy if busy > 0 else 0.0


def work_in_progress_done(demand, deliveries, at, rate):
    """Units already processed but not shipped yet: the plant has been busy
    since its last shipment, at rate mu, on the order at the head of the queue."""
    last = last_shipment(deliveries, at)
    if last is None or rate <= 0:
        return 0.0
    return rate * busy_days(demand, deliveries, last, at)


def estimate(demand, deliveries, at, own_qty, window_days, fallback_days,
             confirmed_before=None, exclude=None):
    """Realistic completion instant for `own_qty` units joining the queue at `at`."""
    ahead = backlog(demand, deliveries, at, confirmed_before, exclude)
    rate = service_rate(demand, deliveries, at, window_days)
    if rate > 0:
        # Work already performed on the head-of-queue order shortens the queue.
        # If our own order is already in the queue (confirmed before `at`) and
        # nothing is ahead of it, that progress was made on our order.
        progress = work_in_progress_done(demand, deliveries, at, rate)
        leftover = max(progress - ahead, 0.0)
        ahead = max(ahead - progress, 0.0)
        if confirmed_before is not None and confirmed_before < at:
            own_qty = max(own_qty - leftover, 0.0)
        lead = (ahead + own_qty) / rate
        method = "littles_law"
    else:
        lead = float(fallback_days)
        method = "fallback"
    return Estimate(at + timedelta(days=lead), lead, ahead, own_qty, rate, method)


def classify(promised_at, realistic_at, tight_margin_days):
    """'over' if the promise is before the realistic date, 'tight' if the slack
    is under the margin, 'safe' otherwise, 'none' when nothing was promised."""
    if not promised_at:
        return "none"
    slack = days_between(realistic_at, promised_at)
    if slack < 0:
        return "over"
    if slack < tight_margin_days:
        return "tight"
    return "safe"


def completion_dates(demand, deliveries, tolerance=1e-6):
    """{order_id: datetime of the delivery that completed the order}."""
    by_order = defaultdict(list)
    for d in deliveries:
        by_order[d.order_id].append(d)
    result = {}
    for o in demand:
        shipped = 0.0
        for d in sorted(by_order.get(o.order_id, []), key=lambda x: x.done_at):
            shipped += d.qty
            if shipped >= o.qty - tolerance:
                result[o.order_id] = d.done_at
                break
    return result


def backtest(demand, deliveries, promises, window_days, fallback_days, tight_margin_days):
    """Replay history: for every fully delivered order, predict its delivery as it
    would have been predicted *on its confirmation day*, using only the data that
    existed then, and compare with what really happened.

    promises: {order_id: promised datetime or None}
    Returns (rows, metrics).
    """
    completed = completion_dates(demand, deliveries)
    rows = []
    for o in sorted(demand, key=lambda x: x.confirmed_at):
        actual = completed.get(o.order_id)
        if actual is None:
            continue
        est = estimate(demand, deliveries, o.confirmed_at, o.qty, window_days,
                       fallback_days, confirmed_before=o.confirmed_at, exclude=o.order_id)
        promised = promises.get(o.order_id)
        rows.append({
            "order_id": o.order_id,
            "confirmed_at": o.confirmed_at,
            "qty": o.qty,
            "promised_at": promised,
            "predicted_at": est.realistic_at,
            "actual_at": actual,
            "method": est.method,
            "rate": est.rate,
            "ahead_qty": est.ahead_qty,
            "model_error_days": days_between(est.realistic_at, actual),
            "promise_error_days": days_between(promised, actual) if promised else None,
            "late": bool(promised) and actual > promised,
            "flagged": classify(promised, est.realistic_at, tight_margin_days) == "over",
        })
    return rows, backtest_metrics(rows)


def backtest_metrics(rows):
    scored = [r for r in rows if r["method"] == "littles_law"]
    promised = [r for r in scored if r["promise_error_days"] is not None]
    late = [r for r in promised if r["late"]]
    flagged = [r for r in promised if r["flagged"]]
    caught = [r for r in late if r["flagged"]]
    false_alarms = [r for r in flagged if not r["late"]]

    def mae(values):
        return sum(abs(v) for v in values) / len(values) if values else None

    return {
        "orders": len(rows),
        "scored": len(scored),
        "warmup": len(rows) - len(scored),
        "mae_model": mae([r["model_error_days"] for r in scored]),
        "mae_promise": mae([r["promise_error_days"] for r in promised]),
        "late": len(late),
        "flagged": len(flagged),
        "caught": len(caught),
        "false_alarms": len(false_alarms),
        "recall": (len(caught) / len(late)) if late else None,
    }


def littles_law_check(demand, deliveries):
    """Measure the three terms of Little's Law on the fully delivered orders,
    from the first confirmation to the last completion:

    L      : time-average number of units waiting (exact, by event sweep)
    lambda : units completed per day over that period
    W      : unit-weighted average time from confirmation to shipment (days)

    Returns None when there is nothing completed yet.
    """
    completed = completion_dates(demand, deliveries)
    done_demand = [o for o in demand if o.order_id in completed]
    if not done_demand:
        return None
    ids = {o.order_id for o in done_demand}
    done_deliv = [d for d in deliveries if d.order_id in ids]
    start = min(o.confirmed_at for o in done_demand)
    end = max(completed.values())
    period = days_between(start, end)
    if period <= 0:
        return None
    # area under the backlog curve (unit-days), by event sweep
    events = sorted([(o.confirmed_at, o.qty) for o in done_demand] +
                    [(d.done_at, -d.qty) for d in done_deliv])
    area, level, prev = 0.0, 0.0, start
    for when, delta in events:
        area += level * days_between(prev, when)
        level += delta
        prev = when
    confirmed = {o.order_id: o.confirmed_at for o in done_demand}
    units = sum(d.qty for d in done_deliv)
    W = sum(d.qty * days_between(confirmed[d.order_id], d.done_at) for d in done_deliv) / units
    L = area / period
    lam = units / period
    return {"L": L, "lambda": lam, "W": W, "lambda_W": lam * W, "period_days": period, "units": units}


def kpis(demand, deliveries, at, window_days):
    """Headline numbers for the dashboard at instant `at`."""
    lam = throughput(deliveries, at, window_days)
    mu = service_rate(demand, deliveries, at, window_days)
    wip = backlog(demand, deliveries, at)
    return {
        "wip": wip,
        "lambda": lam,
        "mu": mu,
        "rho": (lam / mu) if mu else None,
        "queue_days": (wip / mu) if mu else None,
    }
