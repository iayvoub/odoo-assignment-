# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..lib import queue_math as qm

PG_STATUS = [
    ('safe', 'Safe'),
    ('tight', 'Tight'),
    ('over', 'Overpromise'),
    ('none', 'No promise'),
    ('done', 'Delivered'),
]


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    # Not stored on purpose: the realistic date of an order depends on every
    # other order in the queue and on today's date, so it is recomputed live.
    pg_realistic_date = fields.Datetime(
        string='Realistic Delivery', compute='_compute_promise_guard',
        help="Date at which the plant can realistically ship this order, given the "
             "units already ahead of it in the queue and the measured service rate.")
    pg_lead_days = fields.Float(string='Realistic Lead Time (days)', compute='_compute_promise_guard', digits=(16, 1))
    pg_backlog_ahead = fields.Float(string='Units Ahead in Queue', compute='_compute_promise_guard', digits=(16, 1))
    pg_own_qty = fields.Float(string='Units of this Order Left', compute='_compute_promise_guard', digits=(16, 1))
    pg_service_rate = fields.Float(string='Service Rate (units/busy day)', compute='_compute_promise_guard', digits=(16, 2))
    pg_slack_days = fields.Float(
        string='Slack (days)', compute='_compute_promise_guard', digits=(16, 1),
        help="Promised date minus realistic date. Negative = the promise cannot be met.")
    pg_status = fields.Selection(PG_STATUS, string='Promise Check', compute='_compute_promise_guard')
    pg_method = fields.Selection(
        [('littles_law', "Queue model (Little's Law)"), ('fallback', 'Fallback (no shipping history)')],
        string='Method', compute='_compute_promise_guard')

    @api.depends('state', 'commitment_date', 'date_order',
                 'order_line.product_uom_qty', 'order_line.product_id', 'order_line.qty_delivered')
    @api.depends_context('pg_window_days', 'pg_tight_margin_days', 'pg_fallback_days')
    def _compute_promise_guard(self):
        engine = self.env['promise.guard.engine']
        params = engine._get_params()
        now = fields.Datetime.now()
        snapshots = {}
        for order in self:
            company = order.company_id or self.env.company
            if company.id not in snapshots:
                snap = engine._snapshot(company)
                snap['completed'] = qm.completion_dates(snap['demand'], snap['deliveries'])
                snap['confirmed_ids'] = {o.order_id for o in snap['demand']}
                snapshots[company.id] = snap
            snap = snapshots[company.id]
            vals = order._pg_evaluate(snap, params, now)
            for name, value in vals.items():
                order[name] = value

    def _pg_evaluate(self, snap, params, now):
        self.ensure_one()
        empty = {
            'pg_realistic_date': False, 'pg_lead_days': 0.0, 'pg_backlog_ahead': 0.0,
            'pg_own_qty': 0.0, 'pg_service_rate': 0.0, 'pg_slack_days': 0.0,
            'pg_status': 'none', 'pg_method': False,
        }
        if self.state == 'cancel':
            return empty
        demand, deliveries = snap['demand'], snap['deliveries']
        order_id = self._origin.id or False
        confirmed = self.state in ('sale', 'done') and order_id in snap['confirmed_ids']

        if confirmed:
            completed = snap['completed']
            if order_id in completed:
                return dict(empty, pg_realistic_date=completed[order_id], pg_status='done')
            ordered = sum(o.qty for o in demand if o.order_id == order_id)
            shipped = qm.delivered_by(deliveries, now).get(order_id, 0.0)
            own = max(ordered - shipped, 0.0)
            est = qm.estimate(demand, deliveries, now, own, params['window_days'], params['fallback_days'],
                              confirmed_before=self.date_order, exclude=order_id)
        else:
            # Quotation: it would join the back of the queue right now.
            own = sum(line.product_uom_qty for line in self.order_line
                      if not line.display_type and line.product_id and line.product_id.type != 'service')
            est = qm.estimate(demand, deliveries, now, own, params['window_days'], params['fallback_days'])

        status = qm.classify(self.commitment_date, est.realistic_at, params['tight_margin_days'])
        slack = qm.days_between(est.realistic_at, self.commitment_date) if self.commitment_date else 0.0
        return {
            'pg_realistic_date': est.realistic_at,
            'pg_lead_days': est.lead_days,
            'pg_backlog_ahead': est.ahead_qty,
            'pg_own_qty': est.own_qty,
            'pg_service_rate': est.rate,
            'pg_slack_days': slack,
            'pg_status': status,
            'pg_method': est.method,
        }

    def action_pg_apply_realistic_date(self):
        """Promise a safe date: realistic date + safety margin, rounded up to the next full hour."""
        margin = self.env['promise.guard.engine']._get_params()['tight_margin_days']
        for order in self:
            if not order.pg_realistic_date or order.pg_status == 'done':
                raise UserError(_("There is no realistic date to apply on %s.", order.name))
            safe = order.pg_realistic_date + qm.timedelta(days=margin)
            if safe.minute or safe.second or safe.microsecond:
                safe = safe.replace(minute=0, second=0, microsecond=0) + qm.timedelta(hours=1)
            order.commitment_date = safe
        return True
