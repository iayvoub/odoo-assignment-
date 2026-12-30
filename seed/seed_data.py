# -*- coding: utf-8 -*-
"""Promise Guard - seed data for the demo database.

Run it through the Odoo shell (the `env` variable is provided by the shell),
AFTER installing the promise_guard module:

    Get-Content seed\\seed_data.py | & "<odoo>\\python\\python.exe" "<odoo>\\server\\odoo-bin" shell `
        -c C:\\odoo-custom-addons\\odoo.conf -d test --no-http

What it creates (dates are relative to the day you run it):
  * 3 storable products and 200 units of stock each
  * 2 customers
  * 16 historical sales orders, confirmed and delivered (real pickings, validated,
    then back-dated): the plant ships ~1 unit per busy day while demand grows
  * 2 confirmed orders still waiting in the queue (S17 safe, S18 overpromised)
  * 1 quotation promised at the usual "7 days" (it is not achievable)

Sales always promised "7 days": watch the last orders start to arrive late
as utilisation climbs. Running the script twice does nothing the second time.
"""
from datetime import timedelta

from odoo import fields

PRODUCTS = [
    # default_code, name, sale price, cost
    ('PG-PH200', 'Hydraulic Pump PH-200', 2450.0, 1520.0),
    ('PG-VB080', 'Butterfly Valve DN80', 680.0, 390.0),
    ('PG-EM055', 'Electric Motor 5.5 kW', 1290.0, 810.0),
]

CUSTOMERS = [
    {'name': 'Atlas Agro Irrigation', 'city': 'Meknes', 'is_company': True},
    {'name': 'Oasis Water Systems', 'city': 'Marrakech', 'is_company': True},
]

# ref, confirmed (day, hour), product, qty, customer, promised (day, hour), delivered (day, hour) or None
# Days are relative to today 00:00 (UTC). Produced by a FIFO plant simulation at ~1 unit/day.
ORDERS = [
    ('H01', (-120, 10.0), 0, 4, 0, (-113, 10.0), (-116, 10.0)),
    ('H02', (-108, 14.0), 1, 5, 1, (-101, 14.0), (-102, 2.0)),
    ('H03', (-97, 9.0), 2, 3, 0, (-90, 9.0), (-94, 1.8)),
    ('H04', (-86, 11.0), 0, 6, 1, (-79, 11.0), (-80, 11.0)),
    ('H05', (-76, 15.0), 1, 4, 0, (-69, 15.0), (-71, 0.6)),
    ('H06', (-67, 10.0), 2, 5, 1, (-60, 10.0), (-62, 4.0)),
    ('H07', (-58, 9.0), 0, 6, 0, (-51, 9.0), (-52, 16.2)),
    ('H08', (-51, 16.0), 1, 4, 1, (-44, 16.0), (-46, 1.6)),
    ('H09', (-45, 10.0), 2, 6, 0, (-38, 10.0), (-40, 19.6)),
    ('H10', (-40, 11.0), 0, 5, 1, (-33, 11.0), (-34, 13.6)),
    ('H11', (-35, 14.0), 1, 6, 0, (-28, 14.0), (-28, 13.6)),
    ('H12', (-31, 9.0), 2, 4, 1, (-24, 9.0), (-24, 18.4)),
    ('H13', (-27, 10.0), 0, 5, 0, (-20, 10.0), (-19, 12.4)),
    ('H14', (-24, 15.0), 1, 4, 1, (-17, 15.0), (-15, 12.4)),
    ('H15', (-19, 11.0), 2, 5, 0, (-12, 11.0), (-10, 18.4)),
    ('H16', (-14, 10.0), 0, 6, 1, (-7, 10.0), (-4, 11.2)),
    ('S17', (-8, 14.0), 1, 5, 0, (12, 14.0), None),
    ('S18', (-4, 10.0), 2, 6, 1, (3, 10.0), None),
]
QUOTATION = ('Q19', 0, 4, 1, (7, 17.0))  # ref, product, qty, customer, promised


def seed(env):
    if env['product.product'].search_count([('default_code', '=', PRODUCTS[0][0])]):
        print("Promise Guard seed: data already present, nothing to do.")
        return

    t0 = fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    def at(day_hour):
        day, hour = day_hour
        return t0 + timedelta(days=day, hours=hour)

    # --- products (Odoo 17: detailed_type='product'; Odoo 18+: is_storable) ---
    tmpl_fields = env['product.template']._fields
    warehouse = env['stock.warehouse'].search([('company_id', '=', env.company.id)], limit=1)
    products = []
    for code, name, price, cost in PRODUCTS:
        vals = {'name': name, 'default_code': code, 'list_price': price,
                'standard_price': cost, 'sale_ok': True}
        if 'is_storable' in tmpl_fields:
            vals.update(type='consu', is_storable=True)
        else:
            vals.update(detailed_type='product')
        product = env['product.product'].create(vals)
        env['stock.quant']._update_available_quantity(product, warehouse.lot_stock_id, 200)
        products.append(product)

    customers = [env['res.partner'].create(vals) for vals in CUSTOMERS]
    salesperson = env.ref('base.user_admin')  # so the default "My Quotations" filter shows them

    # --- historical and open orders ---
    for ref, confirmed, p_idx, qty, c_idx, promised, delivered in ORDERS:
        order = env['sale.order'].create({
            'partner_id': customers[c_idx].id,
            'client_order_ref': ref,
            'user_id': salesperson.id,
            'commitment_date': at(promised),
            'order_line': [(0, 0, {'product_id': products[p_idx].id, 'product_uom_qty': qty})],
        })
        order.action_confirm()
        order.write({'date_order': at(confirmed)})  # confirmation sets date_order = now
        # the quotation list shows the creation date: make history look like history
        env.cr.execute("UPDATE sale_order SET create_date = %s WHERE id = %s",
                       (at(confirmed) - timedelta(hours=2), order.id))

        if delivered:
            done_at = at(delivered)
            for picking in order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel')):
                picking.action_assign()
                for move in picking.move_ids:
                    move.quantity = move.product_uom_qty
                    move.picked = True
                picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
                # back-date the shipment to when it really happened
                picking.move_ids.write({'date': done_at})
                picking.move_ids.move_line_ids.write({'date': done_at})
                picking.write({'date_done': done_at})  # Odoo 17 forbids changing scheduled_date once done
        print(f"  {order.name} ({ref}) confirmed {at(confirmed)}, "
              f"{'delivered ' + str(at(delivered)) if delivered else 'waiting in queue'}")

    # --- the quotation Sales is about to send: "7 days, as usual" ---
    ref, p_idx, qty, c_idx, promised = QUOTATION
    quote = env['sale.order'].create({
        'partner_id': customers[c_idx].id,
        'client_order_ref': ref,
        'user_id': salesperson.id,
        'commitment_date': at(promised),
        'order_line': [(0, 0, {'product_id': products[p_idx].id, 'product_uom_qty': qty})],
    })
    print(f"  {quote.name} ({ref}) quotation, promised {at(promised)}")

    env.cr.commit()
    print("Promise Guard seed: done.")


seed(env)  # noqa: F821  (env is injected by `odoo-bin shell`)
