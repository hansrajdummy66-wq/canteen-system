# School Canteen Pre-Ordering & Management System
import os
import random
import string
import sqlite3
from datetime import datetime, timedelta, timezone, time
from flask import Flask, render_template, request, redirect, url_for, abort

TESTING_OPEN_ALL_DAY = True    # Set to False for the exam to enforce the time-lock

app = Flask(__name__)

# Settings come from the server's environment, with safe defaults
STAFF_API_KEY = os.environ.get("STAFF_API_KEY", "canteen123")
DATABASE_URL = os.environ.get("DATABASE_URL")   # set only if using Postgres

# IST is 5 hours 30 minutes ahead of UTC (Render servers run on UTC)
IST = timezone(timedelta(hours=5, minutes=30))
CUTOFF = time(7, 45)

# Menu: two lists in the same order (name and price in rupees)
MENU_NAMES = ["Samosa", "Vada Pav", "Veg Sandwich", "Grilled Cheese Sandwich",
              "Veg Burger", "Veg Puff", "Masala Maggi", "Veg Noodles",
              "Poha", "Idli Sambar", "Masala Dosa", "Chole Kulche",
              "Lemonade", "Sweet Lassi", "Cold Coffee", "Buttermilk (Chaas)"]
MENU_PRICES = [15, 20, 30, 45, 40, 20, 30, 45, 25, 35, 50, 45, 15, 25, 35, 10]

MENU = []
for i in range(len(MENU_NAMES)):
    MENU.append({"id": i, "name": MENU_NAMES[i], "price": MENU_PRICES[i]})

# Build the dropdown values using nested loops
CLASS_OPTIONS = []
for number in range(5, 11):
    for section in ["A", "B", "C", "D"]:
        CLASS_OPTIONS.append(str(number) + "-" + section)
for number in range(11, 13):
    for stream in ["NonMed", "Med", "Commerce", "Humanities"]:
        CLASS_OPTIONS.append(str(number) + "-" + stream)


def run_query(sql, values=(), fetch=False):
    """Connect, run ONE SQL statement, save, and close (Python-SQL connectivity)."""
    if DATABASE_URL:
        import psycopg2                      # needed only for Postgres
        connection = psycopg2.connect(DATABASE_URL)
        sql = sql.replace("?", "%s")         # Postgres uses %s as placeholder
    else:
        folder = os.path.join(app.root_path, "instance")
        os.makedirs(folder, exist_ok=True)   # create the folder if missing
        connection = sqlite3.connect(os.path.join(folder, "canteen.db"))
    try:
        cursor = connection.cursor()
        cursor.execute(sql, values)          # placeholders stop SQL injection
        rows = []
        if fetch:
            rows = cursor.fetchall()
        connection.commit()
        return rows
    finally:
        connection.close()                   # runs even if an error occurs


def init_db():
    """Create the table only if it does not exist, so old data is never wiped."""
    if DATABASE_URL:
        id_column = "id SERIAL PRIMARY KEY"
    else:
        id_column = "id INTEGER PRIMARY KEY AUTOINCREMENT"
    # A new table name avoids clashing with the old app's table and columns
    run_query("CREATE TABLE IF NOT EXISTS canteen_orders (" + id_column + ", "
              "order_ref TEXT UNIQUE NOT NULL, pin TEXT NOT NULL, "
              "name TEXT NOT NULL, roll_no TEXT NOT NULL, "
              "class_section TEXT NOT NULL, items TEXT NOT NULL, "
              "total INTEGER NOT NULL, status TEXT NOT NULL, "
              "created_at TEXT NOT NULL)")


def is_ordering_open():
    """Pre-orders are accepted before 7:45 AM IST (or always while testing)."""
    if TESTING_OPEN_ALL_DAY:
        return True
    elif datetime.now(IST).time() < CUTOFF:
        return True
    else:
        return False


def random_digits(length):
    """Return a string of random digits, used for order ref and PIN."""
    result = ""
    for i in range(length):
        result = result + random.choice(string.digits)
    return result


def row_to_dict(row):
    """Turn a database tuple into a dictionary so templates are readable."""
    keys = ["id", "order_ref", "pin", "name", "roll_no",
            "class_section", "items", "total", "status"]
    order = {}
    for i in range(len(keys)):
        order[keys[i]] = row[i]
    return order


COLUMNS = "id, order_ref, pin, name, roll_no, class_section, items, total, status"


@app.route("/", methods=["GET", "POST"])
def index():
    # GET shows the form; POST saves the order
    if request.method == "POST":
        if not is_ordering_open():          # checked on the server, not just the page
            abort(400, "Ordering closed at 7:45 AM IST.")

        name = request.form.get("name", "").strip()
        roll_no = request.form.get("roll_no", "").strip()
        class_section = request.form.get("class_section", "")

        if name == "" or len(name) > 50:
            abort(400, "Enter your name (up to 50 characters).")
        if not roll_no.isdecimal() or len(roll_no) > 6:
            abort(400, "Roll number must be 1 to 6 digits.")
        if class_section not in CLASS_OPTIONS:
            abort(400, "Choose a class and section/stream.")

        chosen = request.form.getlist("item")   # ids of ticked checkboxes
        ordered = []
        total = 0
        for item in MENU:
            if str(item["id"]) in chosen:
                quantity = request.form.get("qty_" + str(item["id"]), "")
                if not quantity.isdecimal():
                    abort(400, "Quantity must be a whole number.")
                quantity = int(quantity)
                if quantity < 1 or quantity > 10:
                    abort(400, "Quantity must be between 1 and 10.")
                ordered.append(item["name"] + " x " + str(quantity))
                total = total + item["price"] * quantity

        if len(ordered) == 0:
            abort(400, "Select at least one item.")

        # Keep generating until the reference is not already used
        order_ref = random_digits(5)
        while run_query("SELECT id FROM canteen_orders WHERE order_ref = ?",
                        (order_ref,), fetch=True):
            order_ref = random_digits(5)

        run_query("INSERT INTO canteen_orders (order_ref, pin, name, roll_no, "
                  "class_section, items, total, status, created_at) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (order_ref, random_digits(4), name, roll_no, class_section,
                   ", ".join(ordered), total, "Pending",
                   datetime.now(IST).strftime("%d-%m-%Y %H:%M")))
        # Redirect so that refreshing the page does not repeat the order
        return redirect(url_for("success", order_ref=order_ref))

    return render_template("index.html", menu=MENU, classes=CLASS_OPTIONS,
                           is_open=is_ordering_open())


@app.route("/success/<order_ref>")
def success(order_ref):
    rows = run_query("SELECT " + COLUMNS + " FROM canteen_orders WHERE order_ref = ?",
                     (order_ref,), fetch=True)
    if len(rows) == 0:
        abort(404, "No order with that reference.")
    return render_template("success.html", order=row_to_dict(rows[0]))


def check_key():
    """Only staff who know the key may continue."""
    key = request.args.get("key", "")
    if key != STAFF_API_KEY:
        abort(403, "Wrong or missing staff key.")
    return key


@app.route("/staff")
def staff_dashboard():
    key = check_key()
    rows = run_query("SELECT " + COLUMNS + " FROM canteen_orders ORDER BY id DESC",
                     fetch=True)
    orders = []
    pending = 0
    completed = 0
    for row in rows:
        order = row_to_dict(row)
        orders.append(order)
        if order["status"] == "Pending":
            pending = pending + 1
        else:
            completed = completed + 1
    return render_template("staff_dashboard.html", orders=orders, key=key,
                           total_orders=len(orders), pending=pending,
                           completed=completed)


@app.route("/complete/<int:order_id>", methods=["POST"])
def complete(order_id):
    key = check_key()
    found = run_query("SELECT id FROM canteen_orders WHERE id = ?",
                      (order_id,), fetch=True)
    if len(found) == 0:
        abort(404, "Order not found.")
    run_query("UPDATE canteen_orders SET status = ? WHERE id = ?",
              ("Completed", order_id))
    return redirect(url_for("staff_dashboard", key=key))


# One handler gives a clean page for every expected error
@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(405)
def client_error(error):
    page = "<h1>Error {}</h1><p>{}</p><a href='/'>Back to menu</a>"
    return page.format(error.code, error.description), error.code


@app.errorhandler(500)
def server_error(error):
    return "<h1>Error 500</h1><p>Something went wrong. Please try again.</p>", 500


init_db()   # runs on startup, both under Gunicorn and "python app.py"

if __name__ == "__main__":
    app.run(debug=False)
