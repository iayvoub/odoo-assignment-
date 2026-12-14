# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

A university ERP lab mini-project (5th year Industrial Engineering & Mechatronics). The task is to build and integrate a custom Python module into **Odoo 17 Community, on-premise on Windows**. The brief is `Odoo_17_MTIE_Assignment.pdf`; the French setup guide is `Manuel Complet Pas à Pas.pdf`. `odoo-custom-addons.zip` is the teacher's starter (`sales_prediction`, a toy wizard), and it is not used.

**Deliverables** (from the brief): a GitHub repo with the module source, a BPMN 2.0 `.bpmn` file and a README with setup steps, plus a 5–10 minute video demo (BPMN, configuration, code walkthrough, live demo including validation against historical data). No PDF report and no screenshots.

The chosen module is **Promise Guard** (`promise_guard/`). It flags sales delivery promises that the plant cannot meet, using queueing theory: lead time = (units ahead − work already done on the head order + own units) / μ, where μ is the service rate in units shipped per *busy* day. README.md explains the theory and shows the backtest results.

## Architecture

- `promise_guard/lib/queue_math.py`: **all the algorithm logic**, in pure Python with no Odoo import, working on namedtuples (`Order`, `Delivery`). It covers backlog, throughput λ, the busy-time sweep, service rate μ, estimate, classify, backtest and the Little's Law check. Put new math here and unit-test it, not in the models.
- `models/promise_engine.py` (AbstractModel `promise.guard.engine`): `_snapshot()` converts the database into tuples. Demand comes from confirmed `sale.order.line` (non-service), grouped per order, with `date_order` as the arrival time. Deliveries come from done `stock.move` linked by `sale_line_id`, going to a `customer` location. It also reads parameters from the context (`pg_window_days`, etc.), falling back to `ir.config_parameter` (`promise_guard.*`).
- `models/sale_order.py`: `pg_*` fields that are **computed and not stored, on purpose**. An order's realistic date depends on every other order and on the current time. They use `@api.depends_context` on the `pg_*` parameters so the dashboard can override them. Quotations join the back of the queue; confirmed orders only count the orders confirmed before them (FIFO).
- `models/promise_dashboard.py` (TransientModel): KPI fields and HTML tables, all computed from the editable parameter fields. Never name a method `_table`: it is a reserved ORM attribute that holds the SQL table name.
- `seed/seed_data.py`: run through `odoo-bin shell` (stdin). It creates real orders and validated pickings, then back-dates `date_order`, `stock.move.date`, `move_line.date` and `date_done`, all relative to today. The table in it came from a FIFO simulation at about 1 unit/day, so the backtest numbers in the README depend on it.
- `bpmn/promise_guard.bpmn` is **generated** by `bpmn/generate_bpmn.py`. Edit the script, never the XML.
- `i18n/fr.po` (with the `promise_guard.pot` template): the source strings are English, and every string has a French translation. When you add or change a label, view text or `_()` string, re-export with `odoo-bin i18n export -d <db> -o promise_guard.pot promise_guard` and update `fr.po`. Keep each translatable text in a view on **a single line**: line breaks and indentation become part of the translation key, so they would not match from one Odoo version to another.

## Commands

The Odoo paths are for the guide's install. Use the Odoo 17 folder that is actually installed.

```powershell
# unit tests (no Odoo needed; any Python 3, e.g. Odoo's bundled python.exe)
python -m unittest discover -s tests -v
python -m unittest tests.test_queue_math.TestEstimate.test_queue_ahead_adds_waiting_time

# install / upgrade the module
& "<odoo>\python\python.exe" "<odoo>\server\odoo-bin" -c C:\odoo-custom-addons\odoo.conf -d test -i promise_guard --stop-after-init
& "<odoo>\python\python.exe" "<odoo>\server\odoo-bin" -c C:\odoo-custom-addons\odoo.conf -d test -u promise_guard --stop-after-init

# seed demo data (module must be installed; idempotent)
Get-Content seed\seed_data.py | & "<odoo>\python\python.exe" "<odoo>\server\odoo-bin" shell -c C:\odoo-custom-addons\odoo.conf -d test --no-http

# regenerate the BPMN file
python bpmn/generate_bpmn.py
```

`odoo.conf` uses port 8070, the bundled PostgreSQL user `openpg`/`openpgpwd`, `data_dir`/`logfile` under `C:\odoo-data`, and `addons_path` including `C:\odoo-custom-addons`. The repo is meant to be cloned *as* that folder. When printing Greek letters from `odoo-bin shell` on Windows, set `PYTHONIOENCODING=utf-8`.

## Version caveats

The target is Odoo 17. This machine has **Odoo 20** installed (`C:\Program Files\Odoo 20.0.20261104`, running as a service with its own PostgreSQL). The module was verified end-to-end there, using a temporary copy because of these differences:
- Odoo 20 has no `ir.model.access`. Access rules go in `security/ir.access.csv` (`id,name,model_id,group_id/id,operation,domain`, operation such as `crud`). The repo keeps the Odoo 17 `ir.model.access.csv`.
- `ir.config_parameter`: 17 uses `get_param`/`set_param`; 19+ uses typed `get_float`/`set_float`. Go through `engine._icp_get`/`_icp_set`.
- Products: 17 uses `detailed_type='product'`; 18+ uses `type='consu', is_storable=True` (handled in the seed).
- Views avoid `<tree>`/`<list>` root tags and `attrs`. Inherit existing views by xpath and use `invisible="expr"` modifiers.
