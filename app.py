"""
app.py
------
Real-time web dashboard + POS for the Pharmacy Inventory and Billing
Management System.

It reuses the existing project modules (billing, inventory, analytics)
and adds:

  * a REST JSON API        -> /api/...
  * a live event stream    -> /api/stream   (Server-Sent Events)
  * the dashboard page     -> /

Real-time behaviour
-------------------
The /api/stream endpoint watches the database for changes (new bills,
stock movements) and pushes an "update" event to every open browser.
Because it watches the database itself, changes made from ANY source
(the web POS, the CLI in main.py, another script) appear instantly.

Run:
    pip install -r requirements.txt
    python app.py
Then open  http://127.0.0.1:5000
"""

import json
import os
import random
import sys
import time
from datetime import datetime, timedelta

from flask import Flask, Response, jsonify, render_template, request, stream_with_context

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(BASE_DIR)

from database.db_setup import DB_PATH, create_schema, get_connection, seed_data  # noqa: E402
from modules import analytics, billing, inventory  # noqa: E402

app = Flask(__name__, template_folder="templates", static_folder="static")
app.json.sort_keys = False

VALID_PAYMENT_MODES = {"CASH", "CARD", "UPI"}


# ---------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------

def ensure_db():
    """Create + seed the database on first run (same behaviour as main.py)."""
    first_run = not os.path.exists(DB_PATH)
    conn = get_connection()
    create_schema(conn)
    if first_run:
        seed_data(conn)
    conn.close()


def db():
    """Fresh connection per request (SQLite connections aren't thread-safe)."""
    conn = get_connection()
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def fingerprint(conn):
    """Cheap value that changes whenever bills or stock change."""
    b = conn.execute("SELECT COALESCE(MAX(bill_id),0), COUNT(*) FROM bills").fetchone()
    t = conn.execute(
        "SELECT COALESCE(MAX(transaction_id),0), COUNT(*) FROM stock_transactions"
    ).fetchone()
    return (b[0], b[1], t[0], t[1])


def clean(df):
    """DataFrame -> list of JSON-safe dicts (dates to str, NaN to 0)."""
    df = df.copy()
    for col in df.columns:
        if str(df[col].dtype).startswith("datetime") or df[col].dtype == object:
            df[col] = df[col].astype(str)
    df = df.fillna(0)
    return json.loads(df.to_json(orient="records", date_format="iso"))


# ---------------------------------------------------------------
# Dashboard data
# ---------------------------------------------------------------

def build_dashboard(conn):
    summary = analytics.sales_summary(conn)
    today = datetime.now().date().isoformat()
    yesterday = (datetime.now().date() - timedelta(days=1)).isoformat()

    def day_stats(day):
        r = conn.execute(
            """SELECT COALESCE(SUM(total_amount),0) AS revenue, COUNT(*) AS bills
               FROM bills WHERE DATE(bill_date) = ?""",
            (day,),
        ).fetchone()
        units = conn.execute(
            """SELECT COALESCE(SUM(bi.quantity),0) FROM bill_items bi
               JOIN bills b ON b.bill_id = bi.bill_id WHERE DATE(b.bill_date) = ?""",
            (day,),
        ).fetchone()[0]
        return {"revenue": round(r["revenue"], 2), "bills": r["bills"], "units": units}

    meds = inventory.get_all_medicines(conn)
    low = inventory.get_low_stock(conn)
    expiring = inventory.get_expiring_soon(conn, within_days=90)
    out_of_stock = [m for m in meds if m["stock_quantity"] <= 0]
    now = datetime.now().date().isoformat()
    for e in expiring:
        e["expired"] = e["expiry_date"] < now

    # Chart series: the 30 most recent days that had sales activity
    daily = analytics.daily_revenue(conn)
    daily = daily.tail(30)
    daily["revenue"] = daily["revenue"].round(2)
    daily["revenue_7day_avg"] = daily["revenue_7day_avg"].round(2)

    top = analytics.top_selling_medicines(conn, 8)
    top["revenue"] = top["revenue"].round(2)
    cats = analytics.category_breakdown(conn)
    cats["revenue"] = cats["revenue"].round(2)
    pay = analytics.payment_mode_breakdown(conn)
    pay["revenue"] = pay["revenue"].round(2)
    wk = analytics.weekday_pattern(conn)
    wk["revenue"] = wk["revenue"].round(2)

    # Stock health: lowest stock-to-reorder ratio first
    stock_levels = sorted(
        meds, key=lambda m: m["stock_quantity"] / max(m["reorder_level"], 1)
    )[:10]
    stock_levels = [
        {
            "name": m["name"],
            "stock": m["stock_quantity"],
            "reorder": m["reorder_level"],
        }
        for m in stock_levels
    ]

    recent = conn.execute(
        """SELECT b.bill_id, b.bill_date, b.total_amount, b.payment_mode,
                  COALESCE(c.name, 'Walk-in Customer') AS customer,
                  (SELECT COUNT(*) FROM bill_items WHERE bill_id = b.bill_id) AS items
           FROM bills b LEFT JOIN customers c ON c.customer_id = b.customer_id
           ORDER BY b.bill_id DESC LIMIT 12"""
    ).fetchall()

    t, y = day_stats(today), day_stats(yesterday)
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tax_rate": billing.TAX_RATE,
        "kpis": {
            **summary,
            "today": t,
            "yesterday": y,
            "low_stock_count": len(low),
            "out_of_stock_count": len(out_of_stock),
            "expiring_count": len(expiring),
            "medicine_count": len(meds),
        },
        "daily": clean(daily),
        "top_medicines": clean(top),
        "categories": clean(cats),
        "payments": clean(pay),
        "weekday": clean(wk),
        "stock_levels": stock_levels,
        "low_stock": low,
        "expiring": expiring,
        "recent_bills": [dict(r) for r in recent],
    }


# ---------------------------------------------------------------
# Routes: pages
# ---------------------------------------------------------------

@app.route("/")
def index():
    return render_template("live_dashboard.html")


# ---------------------------------------------------------------
# Routes: read API
# ---------------------------------------------------------------

@app.route("/api/dashboard")
def api_dashboard():
    conn = db()
    try:
        return jsonify(build_dashboard(conn))
    finally:
        conn.close()


@app.route("/api/medicines")
def api_medicines():
    conn = db()
    try:
        meds = inventory.get_all_medicines(conn)
        now = datetime.now().date().isoformat()
        for m in meds:
            m["expired"] = bool(m["expiry_date"]) and m["expiry_date"] < now
        return jsonify(meds)
    finally:
        conn.close()


@app.route("/api/customers")
def api_customers():
    conn = db()
    try:
        rows = conn.execute(
            "SELECT customer_id, name, phone FROM customers ORDER BY name"
        ).fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.route("/api/bills/<int:bill_id>")
def api_bill(bill_id):
    conn = db()
    try:
        receipt = billing.get_bill_receipt(conn, bill_id)
        receipt["receipt_text"] = billing.format_receipt_text(receipt)
        return jsonify(receipt)
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    finally:
        conn.close()


# ---------------------------------------------------------------
# Routes: write API
# ---------------------------------------------------------------

@app.route("/api/bills", methods=["POST"])
def api_create_bill():
    """
    JSON body:
      { "customer_id": 3 | null,
        "items": [{"medicine_id": 1, "quantity": 2}, ...],
        "discount_pct": 10,            # percent, 0-100
        "payment_mode": "UPI" }
    """
    data = request.get_json(silent=True) or {}
    items = data.get("items") or []
    if not items:
        return jsonify({"error": "Add at least one item to the bill."}), 400

    cart = {}
    try:
        for it in items:
            mid, qty = int(it["medicine_id"]), int(it["quantity"])
            if qty <= 0:
                raise ValueError("Quantities must be positive.")
            cart[mid] = cart.get(mid, 0) + qty
        discount_pct = float(data.get("discount_pct") or 0)
        if not 0 <= discount_pct <= 100:
            raise ValueError("Discount must be between 0 and 100.")
    except (KeyError, TypeError, ValueError) as e:
        return jsonify({"error": f"Invalid bill data: {e}"}), 400

    payment_mode = str(data.get("payment_mode") or "CASH").upper()
    if payment_mode not in VALID_PAYMENT_MODES:
        return jsonify({"error": "Payment mode must be CASH, CARD or UPI."}), 400

    customer_id = data.get("customer_id")
    customer_id = int(customer_id) if customer_id not in (None, "", 0) else None

    conn = db()
    try:
        # Safety: never sell expired medicine
        now = datetime.now().date().isoformat()
        for mid in cart:
            row = conn.execute(
                "SELECT name, expiry_date FROM medicines WHERE medicine_id = ?", (mid,)
            ).fetchone()
            if row and row["expiry_date"] and row["expiry_date"] < now:
                return jsonify({"error": f"'{row['name']}' is expired and cannot be sold."}), 400

        bill_id = billing.create_bill(conn, customer_id, cart, discount_pct / 100, payment_mode)
        receipt = billing.get_bill_receipt(conn, bill_id)
        receipt["receipt_text"] = billing.format_receipt_text(receipt)
        return jsonify(receipt), 201
    except billing.InsufficientStockError as e:
        return jsonify({"error": str(e)}), 409
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/restock", methods=["POST"])
def api_restock():
    data = request.get_json(silent=True) or {}
    try:
        mid, qty = int(data["medicine_id"]), int(data["quantity"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "medicine_id and quantity are required numbers."}), 400
    conn = db()
    try:
        inventory.restock_medicine(conn, mid, qty)
        row = conn.execute(
            "SELECT name, stock_quantity FROM medicines WHERE medicine_id = ?", (mid,)
        ).fetchone()
        return jsonify({"ok": True, "name": row["name"], "stock_quantity": row["stock_quantity"]})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/simulate", methods=["POST"])
def api_simulate():
    """Create one random, valid bill - used by the 'Simulate live sales' demo toggle."""
    conn = db()
    try:
        now = datetime.now().date().isoformat()
        available = conn.execute(
            """SELECT medicine_id, stock_quantity FROM medicines
               WHERE stock_quantity > 0 AND (expiry_date IS NULL OR expiry_date >= ?)""",
            (now,),
        ).fetchall()
        if not available:
            return jsonify({"error": "Nothing in stock to sell."}), 409
        picks = random.sample(available, k=min(len(available), random.randint(1, 3)))
        cart = {p["medicine_id"]: random.randint(1, min(5, p["stock_quantity"])) for p in picks}
        customers = [r[0] for r in conn.execute("SELECT customer_id FROM customers").fetchall()]
        bill_id = billing.create_bill(
            conn,
            random.choice(customers + [None]),
            cart,
            random.choice([0, 0, 0.05, 0.10]),
            random.choice(sorted(VALID_PAYMENT_MODES)),
        )
        return jsonify({"bill_id": bill_id}), 201
    except (billing.InsufficientStockError, ValueError) as e:
        return jsonify({"error": str(e)}), 409
    finally:
        conn.close()


# ---------------------------------------------------------------
# Real-time stream (Server-Sent Events)
# ---------------------------------------------------------------

@app.route("/api/stream")
def api_stream():
    """
    Pushes an 'update' event whenever bills or stock change in the
    database. The browser reacts by re-fetching /api/dashboard.
    """

    @stream_with_context
    def generate():
        conn = db()
        try:
            last = fingerprint(conn)
            yield "retry: 2000\n"
            yield f"event: hello\ndata: {json.dumps({'bill_id': last[0]})}\n\n"
            idle = 0.0
            while True:
                time.sleep(0.75)
                idle += 0.75
                current = fingerprint(conn)
                if current != last:
                    new_bill = current[0] if current[0] != last[0] else None
                    last, idle = current, 0.0
                    yield f"event: update\ndata: {json.dumps({'bill_id': new_bill})}\n\n"
                elif idle >= 15:  # keep-alive so proxies don't drop the connection
                    idle = 0.0
                    yield ": keep-alive\n\n"
        except GeneratorExit:
            pass
        finally:
            conn.close()

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    ensure_db()
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  Pharmacy live dashboard -> http://127.0.0.1:{port}\n")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
