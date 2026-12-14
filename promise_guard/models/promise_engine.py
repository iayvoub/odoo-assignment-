# -*- coding: utf-8 -*-
"""Bridge between the Odoo database and the pure queueing math in lib/queue_math.py.

Reads a snapshot of confirmed demand (sale.order.line) and real shipments
(done stock.move to a customer location) and turns them into plain tuples.
"""
from odoo import api, fields, models

from ..lib import queue_math as qm

PARAM_DEFAULTS = {
    'window_days': 45.0,      # sliding window used to measure the service rate
    'tight_margin_days': 2.0,  # slack below which a promise is "tight"
    'fallback_days': 7.0,     # lead time used when there is no shipping history
}


class PromiseGuardEngine(models.AbstractModel):
    _name = 'promise.guard.engine'
    _description = 'Promise Guard queueing engine'

    @api.model
    def _icp_get(self, key, default):
        icp = self.env['ir.config_parameter'].sudo()
        if hasattr(icp, 'get_param'):           # Odoo 17
            return icp.get_param(key, default)
        return icp.get_float(key, default)      # Odoo 19+ typed API

    @api.model
    def _icp_set(self, key, value):
        icp = self.env['ir.config_parameter'].sudo()
        if hasattr(icp, 'set_param'):
            icp.set_param(key, value)
        else:
            icp.set_float(key, float(value))

    @api.model
    def _get_params(self):
        """Parameters from the context (live dashboard edits) or system parameters."""
        params = {}
        for key, default in PARAM_DEFAULTS.items():
            value = self.env.context.get('pg_' + key)
            if value is None:
                value = self._icp_get('promise_guard.' + key, default)
            try:
                params[key] = float(value)
            except (TypeError, ValueError):
                params[key] = default
        return params

    @api.model
    def _snapshot(self, company=None):
        """Demand and shipments of one company as plain tuples.

        Returns dict with:
            demand     : [qm.Order]     one per confirmed order (non-service units)
            deliveries : [qm.Delivery]  one per done outgoing move
            orders     : {order_id: {'name', 'commitment_date', 'date_order'}}
        """
        company = company or self.env.company
        SaleLine = self.env['sale.order.line'].sudo()
        lines = SaleLine.search_read(
            [
                ('order_id.state', 'in', ('sale', 'done')),
                ('order_id.company_id', '=', company.id),
                ('display_type', '=', False),
                ('product_id.type', '!=', 'service'),
            ],
            ['order_id', 'product_uom_qty'],
        )
        qty_by_order, order_of_line = {}, {}
        for line in lines:
            order_id = line['order_id'][0]
            order_of_line[line['id']] = order_id
            qty_by_order[order_id] = qty_by_order.get(order_id, 0.0) + line['product_uom_qty']

        orders = {}
        for order in self.env['sale.order'].sudo().search_read(
                [('id', 'in', list(qty_by_order))], ['name', 'date_order', 'commitment_date']):
            orders[order['id']] = order
        demand = [qm.Order(oid, orders[oid]['date_order'], qty)
                  for oid, qty in qty_by_order.items() if oid in orders]

        moves = self.env['stock.move'].sudo().search_read(
            [
                ('sale_line_id', 'in', list(order_of_line)),
                ('state', '=', 'done'),
                ('location_dest_id.usage', '=', 'customer'),
            ],
            ['sale_line_id', 'date', 'quantity'],
        )
        deliveries = [qm.Delivery(order_of_line[m['sale_line_id'][0]], m['date'], m['quantity'])
                      for m in moves if m['quantity']]
        return {'demand': demand, 'deliveries': deliveries, 'orders': orders}
