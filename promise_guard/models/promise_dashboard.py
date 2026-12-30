# -*- coding: utf-8 -*-
from markupsafe import Markup, escape

from odoo import _, api, fields, models

from ..lib import queue_math as qm
from .promise_engine import PARAM_DEFAULTS


def _fmt(value, digits=1, suffix=''):
    if value is None:
        return '-'
    return f"{value:,.{digits}f}{suffix}"


class PromiseGuardDashboard(models.TransientModel):
    _name = 'promise.guard.dashboard'
    _description = 'Promise Guard Dashboard'

    # --- parameters (editable; every KPI below recomputes live) ---------------
    window_days = fields.Integer(string='Measurement Window (days)', default=lambda s: s._default_param('window_days'))
    tight_margin_days = fields.Float(string='Tight Margin (days)', default=lambda s: s._default_param('tight_margin_days'))
    fallback_days = fields.Float(string='Fallback Lead Time (days)', default=lambda s: s._default_param('fallback_days'))

    # --- live queue KPIs -------------------------------------------------------
    wip = fields.Float(string='Backlog L (units confirmed, not shipped)', compute='_compute_dashboard', digits=(16, 1))
    throughput = fields.Float(string='Throughput λ (units/day)', compute='_compute_dashboard', digits=(16, 2))
    service_rate = fields.Float(string='Service Rate μ (units/busy day)', compute='_compute_dashboard', digits=(16, 2))
    utilization = fields.Float(string='Utilisation ρ = λ/μ (%)', compute='_compute_dashboard', digits=(16, 0))
    queue_days = fields.Float(string='Queue Length (days of work)', compute='_compute_dashboard', digits=(16, 1))
    at_risk_count = fields.Integer(string='Open Orders at Risk', compute='_compute_dashboard')

    # --- backtest ---------------------------------------------------------------
    bt_orders = fields.Integer(string='Delivered Orders Replayed', compute='_compute_dashboard')
    bt_mae_model = fields.Float(string='Mean Error - Queue Model (days)', compute='_compute_dashboard', digits=(16, 2))
    bt_mae_promise = fields.Float(string='Mean Error - Sales Promise (days)', compute='_compute_dashboard', digits=(16, 2))
    bt_late = fields.Integer(string='Orders Delivered Late', compute='_compute_dashboard')
    bt_caught = fields.Integer(string='Late Orders Flagged in Advance', compute='_compute_dashboard')
    bt_false_alarms = fields.Integer(string='False Alarms', compute='_compute_dashboard')

    risk_html = fields.Html(string='Open Orders', compute='_compute_dashboard', sanitize=False)
    backtest_html = fields.Html(string='Backtest', compute='_compute_dashboard', sanitize=False)
    law_html = fields.Html(string="Little's Law Check", compute='_compute_dashboard', sanitize=False)

    @api.model
    def _default_param(self, key):
        return self.env['promise.guard.engine']._get_params()[key]

    def _param_context(self):
        self.ensure_one()
        return {
            'pg_window_days': self.window_days or PARAM_DEFAULTS['window_days'],
            'pg_tight_margin_days': self.tight_margin_days,
            'pg_fallback_days': self.fallback_days or PARAM_DEFAULTS['fallback_days'],
        }

    def _open_orders(self):
        orders = self.env['sale.order'].with_context(**self._param_context()).search(
            [('state', 'in', ('draft', 'sent', 'sale')), ('company_id', '=', self.env.company.id)],
            order='date_order asc')
        return orders.filtered(lambda o: o.pg_status != 'done')

    @api.depends('window_days', 'tight_margin_days', 'fallback_days')
    def _compute_dashboard(self):
        engine = self.env['promise.guard.engine']
        for wiz in self:
            ctx = wiz._param_context()
            window, margin, fallback = ctx['pg_window_days'], ctx['pg_tight_margin_days'], ctx['pg_fallback_days']
            snap = engine._snapshot()
            demand, deliveries, orders = snap['demand'], snap['deliveries'], snap['orders']
            now = fields.Datetime.now()

            k = qm.kpis(demand, deliveries, now, window)
            wiz.wip = k['wip']
            wiz.throughput = k['lambda']
            wiz.service_rate = k['mu']
            wiz.utilization = (k['rho'] or 0.0) * 100.0
            wiz.queue_days = k['queue_days'] or 0.0

            open_orders = wiz._open_orders()
            wiz.at_risk_count = len(open_orders.filtered(lambda o: o.pg_status in ('over', 'tight')))
            wiz.risk_html = wiz._render_open_orders(open_orders)

            promises = {oid: o['commitment_date'] for oid, o in orders.items()}
            rows, m = qm.backtest(demand, deliveries, promises, window, fallback, margin)
            wiz.bt_orders = m['orders']
            wiz.bt_mae_model = m['mae_model'] or 0.0
            wiz.bt_mae_promise = m['mae_promise'] or 0.0
            wiz.bt_late = m['late']
            wiz.bt_caught = m['caught']
            wiz.bt_false_alarms = m['false_alarms']
            wiz.backtest_html = wiz._render_backtest(rows, orders)
            wiz.law_html = wiz._render_law(qm.littles_law_check(demand, deliveries))

    # --- rendering ----------------------------------------------------------------
    def _dt(self, value):
        if not value:
            return '-'
        return fields.Datetime.context_timestamp(self, value).strftime('%d/%m/%Y %H:%M')

    def _html_table(self, headers, body_rows):
        head = Markup('').join(Markup('<th>%s</th>') % h for h in headers)
        body = Markup('').join(
            Markup('<tr class="%s">%s</tr>') % (
                css, Markup('').join(Markup('<td>%s</td>') % c for c in cells))
            for css, cells in body_rows)
        return Markup('<table class="table table-sm table-hover o_list_table"><thead><tr>%s</tr></thead>'
                      '<tbody>%s</tbody></table>') % (head, body)

    def _badge(self, status):
        css = {'safe': 'text-bg-success', 'tight': 'text-bg-warning', 'over': 'text-bg-danger',
               'none': 'text-bg-secondary', 'done': 'text-bg-info'}.get(status, 'text-bg-secondary')
        label = dict(self.env['sale.order']._fields['pg_status']._description_selection(self.env)).get(status, status)
        return Markup('<span class="badge rounded-pill %s">%s</span>') % (css, label)

    def _render_open_orders(self, orders):
        if not orders:
            return Markup('<p class="text-muted">%s</p>') % _('No open quotation or order.')
        rows = []
        for o in orders:
            rows.append(('', [
                escape(o.name), escape(dict(o._fields['state']._description_selection(self.env)).get(o.state, o.state)),
                _fmt(o.pg_backlog_ahead), _fmt(o.pg_own_qty), self._dt(o.commitment_date),
                self._dt(o.pg_realistic_date), _fmt(o.pg_slack_days, 1, ' ' + _('d')) if o.commitment_date else '-',
                self._badge(o.pg_status),
            ]))
        return self._html_table([_('Order'), _('State'), _('Units ahead'), _('Own units'), _('Promised'),
                            _('Realistic'), _('Slack'), _('Check')], rows)

    def _render_backtest(self, rows, orders):
        if not rows:
            return Markup('<p class="text-muted">%s</p>') % _('No fully delivered order yet: nothing to replay.')
        body = []
        for r in rows:
            if r['method'] != 'littles_law':
                verdict = Markup('<span class="text-muted">%s</span>') % _('warm-up (no history yet)')
            elif r['late'] and r['flagged']:
                verdict = Markup('<b class="text-success">%s</b>') % _('late - flagged in advance')
            elif r['late']:
                verdict = Markup('<b class="text-danger">%s</b>') % _('late - missed')
            elif r['flagged']:
                verdict = Markup('<span class="text-warning">%s</span>') % _('on time - false alarm')
            else:
                verdict = _('on time')
            body.append(('', [
                escape(orders[r['order_id']]['name']), self._dt(r['confirmed_at']), _fmt(r['qty'], 0),
                _fmt(r['ahead_qty']), _fmt(r['rate'], 2), self._dt(r['promised_at']),
                self._dt(r['predicted_at']), self._dt(r['actual_at']),
                _fmt(r['model_error_days'], 1, ' ' + _('d')), verdict,
            ]))
        return self._html_table([_('Order'), _('Confirmed'), _('Units'), _('Units ahead'), _('μ at the time'),
                            _('Promised'), _('Predicted'), _('Actual'), _('Model error'), _('Verdict')], body)

    def _render_law(self, law):
        if not law:
            return Markup('<p class="text-muted">%s</p>') % _('Not enough completed orders.')
        gap = abs(law['L'] - law['lambda_W']) / law['L'] * 100 if law['L'] else 0.0
        intro = _("Over %(days)s days of history (%(units)s units, completed orders only):",
                  days=_fmt(law['period_days'], 0), units=_fmt(law['units'], 0))
        items = [
            _("Average backlog L = %(value)s units", value=_fmt(law['L'], 2)),
            _("Throughput λ = %(rate)s units/day, average time in system W = %(time)s days",
              rate=_fmt(law['lambda'], 3), time=_fmt(law['W'], 2)),
            _("λ × W = %(value)s units (gap with L: %(gap)s %%)",
              value=_fmt(law['lambda_W'], 2), gap=_fmt(gap, 2)),
        ]
        return Markup('<p>%s</p><ul>%s</ul>') % (
            intro, Markup('').join(Markup('<li><b>%s</b></li>') % item for item in items))

    # --- buttons ------------------------------------------------------------------
    def action_save_parameters(self):
        self.ensure_one()
        engine = self.env['promise.guard.engine']
        engine._icp_set('promise_guard.window_days', self.window_days)
        engine._icp_set('promise_guard.tight_margin_days', self.tight_margin_days)
        engine._icp_set('promise_guard.fallback_days', self.fallback_days)
        return self._reopen()

    def action_open_at_risk(self):
        self.ensure_one()
        risky = self._open_orders().filtered(lambda o: o.pg_status in ('over', 'tight'))
        action = self.env['ir.actions.act_window']._for_xml_id('sale.action_orders')
        action.update({
            'name': _('Orders at Risk'),
            'domain': [('id', 'in', risky.ids)],
            'context': {'create': False},
        })
        return action

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'name': _('Promise Guard'),
        }
