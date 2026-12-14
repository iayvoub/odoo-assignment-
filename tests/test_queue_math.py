# -*- coding: utf-8 -*-
"""Unit tests for the queueing math. No Odoo needed:

    python -m unittest discover -s tests -v
"""
import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'promise_guard', 'lib'))
import queue_math as qm  # noqa: E402

T = datetime(2026, 1, 1, 0, 0)


def d(days):
    return T + timedelta(days=days)


class TestBasics(unittest.TestCase):

    def test_throughput_counts_only_window(self):
        deliv = [qm.Delivery('A', d(1), 4), qm.Delivery('B', d(9), 6)]
        self.assertAlmostEqual(qm.throughput(deliv, d(10), 5), 6 / 5)
        self.assertAlmostEqual(qm.throughput(deliv, d(10), 10), 10 / 10)

    def test_backlog_and_fifo_filter(self):
        demand = [qm.Order('A', d(0), 4), qm.Order('B', d(2), 6), qm.Order('C', d(5), 3)]
        deliv = [qm.Delivery('A', d(3), 4)]
        self.assertEqual(qm.backlog(demand, deliv, d(2.5)), 10)       # A + B waiting
        self.assertEqual(qm.backlog(demand, deliv, d(6)), 9)          # B + C
        self.assertEqual(qm.backlog(demand, deliv, d(6), confirmed_before=d(5)), 6)  # only B ahead of C
        self.assertEqual(qm.backlog(demand, deliv, d(6), exclude='B'), 3)

    def test_busy_days_ignores_idle_time(self):
        # busy from day 0 to 4 (A), idle 4..10, busy 10..12 (B)
        demand = [qm.Order('A', d(0), 4), qm.Order('B', d(10), 2)]
        deliv = [qm.Delivery('A', d(4), 4), qm.Delivery('B', d(12), 2)]
        self.assertAlmostEqual(qm.busy_days(demand, deliv, d(0), d(12)), 6)

    def test_service_rate_vs_throughput(self):
        # plant ships 1 unit/busy day but is idle half the time
        demand = [qm.Order('A', d(0), 5), qm.Order('B', d(10), 5)]
        deliv = [qm.Delivery('A', d(5), 5), qm.Delivery('B', d(15), 5)]
        self.assertAlmostEqual(qm.service_rate(demand, deliv, d(20), 20), 1.0)
        self.assertAlmostEqual(qm.throughput(deliv, d(20), 20), 0.5)

    def test_classify(self):
        self.assertEqual(qm.classify(None, d(5), 2), 'none')
        self.assertEqual(qm.classify(d(4), d(5), 2), 'over')
        self.assertEqual(qm.classify(d(6), d(5), 2), 'tight')
        self.assertEqual(qm.classify(d(8), d(5), 2), 'safe')


class TestEstimate(unittest.TestCase):

    def setUp(self):
        # history: service rate exactly 1 unit/day
        self.demand = [qm.Order('A', d(0), 5), qm.Order('B', d(10), 5)]
        self.deliv = [qm.Delivery('A', d(5), 5), qm.Delivery('B', d(15), 5)]

    def test_fallback_without_history(self):
        est = qm.estimate([], [], d(0), 3, 30, 7)
        self.assertEqual(est.method, 'fallback')
        self.assertEqual(est.realistic_at, d(7))

    def test_empty_queue(self):
        est = qm.estimate(self.demand, self.deliv, d(20), 4, 30, 7)
        self.assertEqual(est.method, 'littles_law')
        self.assertAlmostEqual(est.lead_days, 4.0)

    def test_queue_ahead_adds_waiting_time(self):
        demand = self.demand + [qm.Order('C', d(20), 6)]
        est = qm.estimate(demand, self.deliv, d(20), 4, 30, 7)  # just after C was confirmed
        self.assertAlmostEqual(est.ahead_qty, 6.0)
        self.assertAlmostEqual(est.lead_days, 10.0)

    def test_work_in_progress_is_credited(self):
        # C (6 units) confirmed at day 20, evaluated at day 23: 3 units already processed
        demand = self.demand + [qm.Order('C', d(20), 6)]
        est = qm.estimate(demand, self.deliv, d(23), 4, 30, 7)
        self.assertAlmostEqual(est.ahead_qty, 3.0)
        self.assertAlmostEqual(est.lead_days, 7.0)


class TestBacktestAndLaw(unittest.TestCase):

    def _simulate(self, arrivals, capacity=1.0):
        """FIFO single-server plant: returns demand, deliveries, 7-day promises."""
        demand, deliv, promises = [], [], {}
        free = d(-1000)
        for ref, day, qty in arrivals:
            start = max(free, d(day))
            free = start + timedelta(days=qty / capacity)
            demand.append(qm.Order(ref, d(day), qty))
            deliv.append(qm.Delivery(ref, free, qty))
            promises[ref] = d(day + 7)
        return demand, deliv, promises

    def test_backtest_predicts_a_deterministic_queue(self):
        arrivals = [('A', 0, 4), ('B', 10, 5), ('C', 18, 6), ('D', 21, 5), ('E', 24, 4)]
        demand, deliv, promises = self._simulate(arrivals)
        rows, m = qm.backtest(demand, deliv, promises, 60, 7, 2)
        self.assertEqual(m['warmup'], 1)
        self.assertLess(m['mae_model'], 0.01)         # a perfect queue is predicted perfectly
        self.assertEqual(m['late'], 2)                 # D and E miss "7 days"
        self.assertEqual(m['caught'], 2)
        self.assertEqual(m['false_alarms'], 0)

    def test_littles_law_holds(self):
        arrivals = [('A', 0, 4), ('B', 2, 5), ('C', 9, 3), ('D', 11, 6), ('E', 20, 2)]
        demand, deliv, _ = self._simulate(arrivals)
        law = qm.littles_law_check(demand, deliv)
        self.assertAlmostEqual(law['L'], law['lambda_W'], places=6)

    def test_completion_handles_partial_shipments(self):
        demand = [qm.Order('A', d(0), 10)]
        deliv = [qm.Delivery('A', d(2), 4), qm.Delivery('A', d(5), 6)]
        self.assertEqual(qm.completion_dates(demand, deliv), {'A': d(5)})
        self.assertEqual(qm.completion_dates(demand, deliv[:1]), {})


if __name__ == '__main__':
    unittest.main()
