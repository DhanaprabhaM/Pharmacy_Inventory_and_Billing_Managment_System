"""
main.py
-------
Command-line front-end for the Pharmacy Inventory and Billing
Management System. Ties together:

  - database/db_setup.py   (setup + sample data)
  - modules/inventory.py   (stock management)
  - modules/billing.py     (bill creation + receipts)
  - modules/analytics.py   (pandas/numpy/matplotlib analysis)
  - reports/*.py           (Excel + HTML report generation)

Run:
    python main.py
"""

import os
import sqlite3
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.db_setup import get_connection, create_schema, seed_data, DB_PATH
from modules import inventory, billing, analytics
from reports.generate_excel_report import generate_report
from reports.generate_html_dashboard import generate_dashboard


def ensure_db():
    first_run = not os.path.exists(DB_PATH)
    conn = get_connection()
    create_schema(conn)
    if first_run:
        seed_data(conn)
    return conn


def pause():
    input("\nPress Enter to continue...")


def menu_view_stock(conn):
    print("\n--- Current Stock ---")
    for m in inventory.get_all_medicines(conn):
        flag = " ⚠ LOW" if m["stock_quantity"] <= m["reorder_level"] else ""
        print(f"[{m['medicine_id']:>3}] {m['name']:<24} "
              f"stock={m['stock_quantity']:<5} price={m['unit_price']:<7.2f}{flag}")
    pause()


def menu_low_stock(conn):
    print("\n--- Low Stock Alerts ---")
    rows = inventory.get_low_stock(conn)
    if not rows:
        print("Nothing needs reordering right now.")
    for r in rows:
        print(f"{r['name']:<24} stock={r['stock_quantity']:<5} reorder@{r['reorder_level']}")
    pause()


def menu_expiring(conn):
    print("\n--- Expiring Within 90 Days ---")
    rows = inventory.get_expiring_soon(conn, within_days=90)
    if not rows:
        print("Nothing expiring soon.")
    for r in rows:
        print(f"{r['name']:<24} batch={r['batch_no']:<10} expires={r['expiry_date']} "
              f"qty={r['stock_quantity']}")
    pause()


def menu_restock(conn):
    print("\n--- Restock Medicine ---")
    term = input("Search medicine name: ").strip()
    matches = inventory.find_medicine(conn, term)
    if not matches:
        print("No matches found.")
        return pause()
    for m in matches:
        print(f"[{m['medicine_id']}] {m['name']} (stock={m['stock_quantity']})")
    try:
        med_id = int(input("Enter medicine ID to restock: "))
        qty = int(input("Quantity to add: "))
        inventory.restock_medicine(conn, med_id, qty)
        print("Stock updated.")
    except (ValueError, Exception) as e:
        print(f"Error: {e}")
    pause()


def menu_create_bill(conn):
    print("\n--- New Bill ---")
    print("Enter medicine ID and quantity. Leave medicine ID blank to finish.")
    cart = {}
    while True:
        med_input = input("Medicine ID: ").strip()
        if med_input == "":
            break
        try:
            med_id = int(med_input)
            qty = int(input("Quantity: ").strip())
            cart[med_id] = cart.get(med_id, 0) + qty
        except ValueError:
            print("Please enter numeric values.")
            continue

    if not cart:
        print("No items added. Cancelling bill.")
        return pause()

    try:
        customer_id_input = input("Customer ID (blank for walk-in): ").strip()
        customer_id = int(customer_id_input) if customer_id_input else None
        discount_input = input("Discount % (e.g. 10 for 10%, blank for 0): ").strip()
        discount_pct = float(discount_input) / 100 if discount_input else 0.0
        payment_mode = input("Payment mode (CASH/CARD/UPI) [CASH]: ").strip().upper() or "CASH"

        bill_id = billing.create_bill(conn, customer_id, cart, discount_pct, payment_mode)
        receipt = billing.get_bill_receipt(conn, bill_id)
        print("\n" + billing.format_receipt_text(receipt))
    except billing.InsufficientStockError as e:
        print(f"Billing failed: {e}")
    except ValueError as e:
        print(f"Error: {e}")
    pause()


def menu_reports(conn):
    print("\n--- Sales & Inventory Reports ---")
    summary = analytics.sales_summary(conn)
    print("Summary:")
    for k, v in summary.items():
        print(f"  {k}: {v}")

    print("\nTop 10 Medicines by Revenue:")
    print(analytics.top_selling_medicines(conn, 10).to_string(index=False))

    print("\nGenerating charts, Excel report, and HTML dashboard...")
    analytics.generate_all_charts(conn)
    excel_path = generate_report()
    html_path = generate_dashboard()
    print(f"\nExcel report : {excel_path}")
    print(f"HTML dashboard: {html_path}")
    pause()


MENU = """
====================================================
  PHARMACY INVENTORY AND BILLING MANAGEMENT SYSTEM
====================================================
 1. View current stock
 2. Low stock alerts
 3. Expiring medicines (90 days)
 4. Restock a medicine
 5. Create a new bill
 6. Sales & inventory reports (Excel + HTML + charts)
 0. Exit
----------------------------------------------------
"""


def main():
    conn = ensure_db()
    while True:
        print(MENU)
        choice = input("Choose an option: ").strip()
        if choice == "1":
            menu_view_stock(conn)
        elif choice == "2":
            menu_low_stock(conn)
        elif choice == "3":
            menu_expiring(conn)
        elif choice == "4":
            menu_restock(conn)
        elif choice == "5":
            menu_create_bill(conn)
        elif choice == "6":
            menu_reports(conn)
        elif choice == "0":
            print("Goodbye!")
            break
        else:
            print("Invalid option, try again.")
    conn.close()


if __name__ == "__main__":
    main()
