# Pharmacy Inventory and Billing Management System

A complete, runnable system for managing medicine stock, generating bills,
and analyzing sales/inventory data to support decision-making.

**Tech stack:** Python, Pandas, NumPy, SQL (SQLite engine, MySQL-portable DDL),
Matplotlib, Excel (openpyxl) as the Power BI-style analytics deliverable, and
a static HTML/CSS dashboard.

---

## Features

- **Inventory management** — add medicines, restock, low-stock alerts,
  expiring-stock report, full stock-transaction ledger, inventory valuation.
- **Billing** — cart-based bill creation with stock validation, discounts,
  a flat 5% tax, automatic stock deduction, and printable text receipts.
- **Analytics** — Pandas/NumPy powered KPIs: revenue trends, top-selling
  medicines, category breakdown, payment-mode split, weekday sales pattern.
- **Reporting**
  - `reports/generate_excel_report.py` → a 4-sheet Excel workbook
    (Dashboard, Sales Data, Inventory, Top Medicines) with **live formulas**
    (not hardcoded totals), conditional formatting for low stock, and
    embedded charts — the Power BI/Excel-style deliverable.
  - `reports/generate_html_dashboard.py` → a styled, browser-viewable
    `templates/dashboard.html` dashboard using `static/style.css`.
  - `modules/analytics.py` → generates all Matplotlib charts as PNGs
    under `charts/`.
- **CLI app** (`main.py`) that ties everything together in one menu.

---

## Project Structure

```
pharmacy_system/
├── database/
│   ├── schema.sql          # MySQL-portable DDL (tables + views)
│   └── db_setup.py         # creates pharmacy.db (SQLite) + seeds sample data
├── modules/
│   ├── inventory.py        # stock CRUD, low-stock & expiry alerts
│   ├── billing.py          # bill creation, stock deduction, receipts
│   └── analytics.py        # pandas/numpy KPIs + matplotlib charts
├── reports/
│   ├── generate_excel_report.py   # Excel workbook (openpyxl)
│   └── generate_html_dashboard.py # HTML dashboard generator
├── static/
│   └── style.css           # dashboard styling
├── templates/
│   └── dashboard.html       # generated HTML dashboard (output)
├── charts/                  # generated PNG charts (output)
├── exports/
│   └── Pharmacy_Sales_Inventory_Report.xlsx  # generated Excel report (output)
├── pharmacy.db               # SQLite database (created on first run)
├── main.py                   # CLI entry point
├── requirements.txt
└── README.md
```

---

## Setup

```bash
pip install -r requirements.txt
python main.py
```

On first run, `main.py` automatically creates `pharmacy.db` from
`database/schema.sql` and seeds it with:

- 4 suppliers
- 20 medicines across 10+ categories
- 7 customers
- ~30 days of realistic randomized sales history (100+ bills)

You can re-seed from scratch at any time:

```bash
rm pharmacy.db
python database/db_setup.py
```

## Using the CLI

```
1. View current stock
2. Low stock alerts
3. Expiring medicines (90 days)
4. Restock a medicine
5. Create a new bill
6. Sales & inventory reports (Excel + HTML + charts)
0. Exit
```

Option 5 walks you through building a cart (medicine ID + quantity),
applies an optional discount %, computes tax, deducts stock, and prints
a formatted receipt.

Option 6 regenerates every chart, the Excel report, and the HTML
dashboard from the latest data in one step.

## Running individual pieces

```bash
python modules/analytics.py                 # print KPIs, regenerate charts
python reports/generate_excel_report.py      # rebuild the Excel report
python reports/generate_html_dashboard.py    # rebuild the HTML dashboard
```

## Using a real MySQL server instead of SQLite

The project ships with SQLite so it runs anywhere with zero setup, but
`database/schema.sql` is portable ANSI SQL. To use real MySQL:

1. `mysql -u root -p -e "CREATE DATABASE pharmacy_db;"`
2. `mysql -u root -p pharmacy_db < database/schema.sql`
3. Swap the `sqlite3.connect(...)` calls in `database/db_setup.py` and
   `modules/*.py` for a MySQL driver (e.g. `mysql-connector-python` or
   `PyMySQL`) using the same SQL statements — the queries themselves
   don't need to change.

## Notes on the sample data

Sales history is randomly generated but stock-aware (it never oversells
below zero), so low-stock and out-of-stock alerts you see reflect a
believable ~30-day trading period, not synthetic edge cases.

---

## NEW: Real-time Live Dashboard (web app)

A Flask web app with a live operations dashboard and a built-in billing
screen. It reuses the existing `modules/` code and the same `pharmacy.db`.

```bash
pip install -r requirements.txt
python app.py            # or run_dashboard.sh (Mac/Linux) / run_dashboard.bat (Windows)
# open http://127.0.0.1:5000
```

**What you get**

- Live KPI cards (today's revenue, bills, totals, inventory value, alerts)
- Interactive charts: daily revenue + 7-day average, payment modes, top
  medicines, categories, weekday pattern, stock health
- Live bill feed - click any bill to open/print its receipt
- **+ New Bill** point-of-sale screen (stock validation, discount, 5% tax,
  Cash/Card/UPI) and **Restock** screen - both write to the real database
- Low-stock and expiring-stock alert tables with one-click restock
- Expired medicines cannot be sold

**How "real-time" works**

`/api/stream` is a Server-Sent Events endpoint that watches the database and
pushes an `update` event to every open browser the moment bills or stock
change. Because it watches the database itself, changes from any source
show up instantly - the web POS, the CLI (`main.py`), or another script.

**Try it live**

- Toggle **Simulate sales** in the dashboard header, or
- run `python simulate_sales.py` in a second terminal (a bill every 3 s)
  while the dashboard is open.

**API endpoints**

| Method | Path | Purpose |
|--------|------|---------|
| GET  | `/api/dashboard` | all KPIs, chart data, alerts, recent bills |
| GET  | `/api/medicines` | full stock list |
| GET  | `/api/customers` | customer list |
| GET  | `/api/bills/<id>` | bill + printable receipt |
| POST | `/api/bills` | create bill `{customer_id, items:[{medicine_id,quantity}], discount_pct, payment_mode}` |
| POST | `/api/restock` | `{medicine_id, quantity}` |
| POST | `/api/simulate` | create one random bill (demo) |
| GET  | `/api/stream` | SSE live-update stream |

Use another port with `PORT=8080 python app.py`.
