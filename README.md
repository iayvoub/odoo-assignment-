# Promise Guard: delivery promises checked by queueing theory (Odoo 17)

**The problem.** Salespeople promise delivery dates by habit ("7 days, as usual"). The plant ships at a finite rate and already has orders waiting. When demand grows, the promises quietly stop being achievable, and nobody sees it until customers call about late orders.

**The idea.** Treat order fulfilment as a queue and measure it from data that Odoo already stores:

| Symbol | Meaning | Measured from |
|---|---|---|
| **L** | backlog: units confirmed but not shipped yet | `sale.order.line` minus done `stock.move` |
| **λ** | throughput: units shipped per calendar day | done outgoing `stock.move` |
| **μ** | service rate: units shipped per **busy** day (days with work waiting) | `stock.move` + backlog history |
| **ρ = λ/μ** | utilisation | |

For a quotation or order joining the queue (first in, first out):

```
realistic lead time = (units ahead − work already done on the head order + own units) / μ
```

Every quotation and order gets a realistic delivery date and a status: **Safe**, **Tight** (less slack than the safety margin) or **Overpromise**. A button sets the promise to *realistic date + margin*.

Why μ and not λ: λ also counts the days the plant was idle, so it underestimates how fast a queue drains. μ only counts busy time. That is the difference between an average and a usable forecast. Little's Law (L = λ·W) is checked on the data in the dashboard.

## Validation (backtest)

The dashboard replays every delivered order **on its confirmation day**, using only the data that existed then, and compares the prediction with the real shipment date. On the seed data:

| | Queue model | "7 days" promise |
|---|---|---|
| Mean absolute error | **0.52 days** | 1.75 days |
| Late orders flagged in advance | **5 / 5** | - |
| False alarms | **0** | - |

Little's Law on the completed history: L = 4.32 units, λ·W = 4.32 units.

## Repository

```
promise_guard/            Odoo module
  lib/queue_math.py       the queueing algorithm (pure Python, no Odoo import, unit-tested)
  models/promise_engine.py  reads demand/shipments from the database into plain tuples
  models/sale_order.py    live computed fields on sale.order + "Promise a Safe Date" button
  models/promise_dashboard.py  dashboard: KPIs, open orders, backtest, Little's Law check
  views/                  form/list inheritance, dashboard, menu Sales > Reporting > Promise Guard
bpmn/promise_guard.bpmn   BPMN 2.0 diagram (bpmn/generate_bpmn.py regenerates it)
seed/seed_data.py         demo data: 3 products, 2 customers, 16 delivered + 2 open orders, 1 quotation
tests/test_queue_math.py  unit tests for the algorithm
odoo.conf                 configuration used by the launch command below
report/Promise_Guard_Report.pdf  project report
video/promise_guard_main_demo.mp4       main video demonstration (8 min 39 s)
video/promise_guard_short_overview.mp4  short overview (2 min 58 s)
```

## Setup (Windows, Odoo 17 Community)

1. Install Odoo 17 Community for Windows (it bundles Python and PostgreSQL). Stop the *Odoo Server* Windows service (`services.msc`) so that it doesn't hold port 8069 or the database.
2. Clone this repository as `C:\odoo-custom-addons` and create `C:\odoo-data`:
   ```powershell
   git clone https://github.com/iayvoub/odoo-assignment-.git C:\odoo-custom-addons
   New-Item -ItemType Directory -Force C:\odoo-data
   ```
   If your Odoo folder is not `C:\Program Files\Odoo 17.0.20240920`, fix `addons_path` in `odoo.conf`.
3. Start Odoo (keep the console open):
   ```powershell
   & "C:\Program Files\Odoo 17.0.20240920\python\python.exe" "C:\Program Files\Odoo 17.0.20240920\server\odoo-bin" -c "C:\odoo-custom-addons\odoo.conf"
   ```
4. Open http://localhost:8070/web/database/manager and create the database `test` (master password `admin`, demo data **unchecked**). Log in as `admin`.
5. Apps › Update Apps List, then search for **Promise Guard** and click Activate. The Sales and Inventory apps are installed automatically, because the module depends on `sale_management` (the Sales app and its menus) and `sale_stock`. Make sure the admin user has Sales rights (Settings › Users).
6. Load the demo data. Stop the server first, then:
   ```powershell
   Get-Content C:\odoo-custom-addons\seed\seed_data.py | & "C:\Program Files\Odoo 17.0.20240920\python\python.exe" "C:\Program Files\Odoo 17.0.20240920\server\odoo-bin" shell -c C:\odoo-custom-addons\odoo.conf -d test --no-http
   ```
   The dates are relative to the day you run it, so the demo always looks current. Running it a second time does nothing.

After code changes, upgrade the module: `... odoo-bin -c C:\odoo-custom-addons\odoo.conf -d test -u promise_guard --stop-after-init`.

## Using it

- **Sales › Reporting › Promise Guard**: the dashboard shows the live queue (L, λ, μ, ρ, days of work queued), the open orders with their status, the backtest table, the Little's Law check and the parameters (measurement window, safety margin, fallback lead time). Editing a parameter recomputes everything immediately.
- **Quotation / order form**: a red banner appears when the promise cannot be met. The *Promise Guard* tab explains the calculation (units ahead, own units, μ, lead time). The values update while you edit quantities.
- **Quotation and order lists**: a *Promise* status column.

The interface is written in English and fully translated into French (`promise_guard/i18n/fr.po`). A database set to French shows the French labels automatically.

## Tests

```powershell
& "C:\Program Files\Odoo 17.0.20240920\python\python.exe" -m unittest discover -s tests -v
```

Run a single test with `-m unittest tests.test_queue_math.TestEstimate.test_queue_ahead_adds_waiting_time`.

## Modelling assumptions

- One shared fulfilment queue, first in, first out, with all stocked products measured in units. Quantities of different products are added together.
- The confirmation date (`date_order`) is the arrival time in the queue. A done delivery to a customer location is the departure.
- Service orders are ignored. Returns are not subtracted.

## Compatibility note

The module targets Odoo 17. It was tested end-to-end on **Odoo 17.0 Community**: install, French translation, seed data, every computed value, the dashboard, the backtest figures above and the screens. It was also run on Odoo 20. That needs one change: Odoo 20 replaced `ir.model.access` with `ir.access`, so `security/ir.model.access.csv` has to be rewritten as `security/ir.access.csv` (columns `id,name,model_id,group_id/id,operation,domain`, operation `crud`). The Python code already handles the other API differences (config parameters, product types).
