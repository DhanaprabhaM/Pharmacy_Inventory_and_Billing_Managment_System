"""
simulate_sales.py
-----------------
Generates a random, valid bill every few seconds using the real billing
engine. Run it in a second terminal while the dashboard is open to watch
the dashboard update live - the web app notices the database change
even though this is a completely separate process.

    python simulate_sales.py            # a bill every 3 seconds
    python simulate_sales.py 1.5        # a bill every 1.5 seconds
"""
import os
import random
import sys
import time
from datetime import datetime

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from database.db_setup import get_connection  # noqa: E402
from modules import billing  # noqa: E402


def one_bill(conn):
    today = datetime.now().date().isoformat()
    stock = conn.execute(
        """SELECT medicine_id, stock_quantity FROM medicines
           WHERE stock_quantity > 0 AND (expiry_date IS NULL OR expiry_date >= ?)""",
        (today,),
    ).fetchall()
    if not stock:
        return None
    picks = random.sample(stock, k=min(len(stock), random.randint(1, 3)))
    cart = {p["medicine_id"]: random.randint(1, min(5, p["stock_quantity"])) for p in picks}
    customers = [r[0] for r in conn.execute("SELECT customer_id FROM customers")]
    return billing.create_bill(
        conn, random.choice(customers + [None]), cart,
        random.choice([0, 0, 0.05, 0.10]), random.choice(["CASH", "CARD", "UPI"]),
    )


if __name__ == "__main__":
    delay = float(sys.argv[1]) if len(sys.argv) > 1 else 3.0
    conn = get_connection()
    print(f"Creating a bill every {delay}s - press Ctrl+C to stop.")
    try:
        while True:
            bill_id = one_bill(conn)
            if bill_id is None:
                print("Everything is out of stock - stopping.")
                break
            r = billing.get_bill_receipt(conn, bill_id)
            print(f"  bill #{bill_id}  Rs.{r['total_amount']:>8.2f}  {len(r['items'])} item(s)  {r['payment_mode']}")
            time.sleep(delay)
    except KeyboardInterrupt:
        print("\nStopped.")
