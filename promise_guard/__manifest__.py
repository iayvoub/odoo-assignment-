# -*- coding: utf-8 -*-
{
    'name': 'Promise Guard - Delivery Promise Realism',
    'version': '1.0.0',
    'summary': "Flags delivery dates that the plant cannot meet, using queueing theory (Little's Law)",
    'description': """
Promise Guard
=============
Sales promise delivery dates; the plant ships at a finite rate. Promise Guard
measures the real backlog (confirmed, not yet shipped units) and the real
service rate (units shipped per busy day) from sale.order and stock.move, and
computes for every quotation / order the date it can realistically be
delivered:

    lead time = (backlog ahead of the order + order quantity) / service rate

Each order gets a status (Safe / Tight / Overpromise) and a suggested date.
A dashboard shows backlog, throughput, utilisation and a backtest that replays
history to validate the model against real deliveries.
""",
    'category': 'Sales',
    'author': 'MTIE ERP Lab',
    'license': 'LGPL-3',
    'depends': ['sale_management', 'sale_stock'],
    'data': [
        'security/ir.model.access.csv',
        'data/promise_guard_params.xml',
        'views/sale_order_views.xml',
        'views/promise_dashboard_views.xml',
    ],
    'installable': True,
    'application': False,
}
