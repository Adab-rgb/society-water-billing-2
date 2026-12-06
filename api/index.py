import os
from datetime import date, datetime

import pymysql
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for

load_dotenv()

app = Flask(__name__, template_folder="../templates")
app.secret_key = os.getenv("SECRET_KEY", "viva-demo-key")

USERS = {
    "SUP-101": {"password": "company123", "role": "company", "label": "Water Supply Company"},
    "GOV-2026": {"password": "govt123", "role": "govt", "label": "Government Official"},
    "user": {"password": "user123", "role": "user", "label": "Resident User"},
}


@app.before_request
def require_login():
    if request.endpoint in ("login", "static"):
        return None
    if "user" not in session:
        return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        role = request.form.get("role", "user")
        password = request.form.get("password", "")

        if role == "company":
            identifier = request.form.get("company_id", "").strip().upper()
            extra = request.form.get("company_name", "").strip() or "Water Supply Co."
        elif role == "govt":
            identifier = request.form.get("govt_id", "").strip().upper()
            extra = request.form.get("department", "").strip() or "Water Resources"
        else:
            identifier = request.form.get("username", "").strip()
            extra = "Resident"

        account = USERS.get(identifier)
        if account and account["password"] == password and account["role"] == role:
            session["user"] = identifier
            session["role"] = account["role"]
            session["role_label"] = account["label"]
            session["role_detail"] = extra
            flash(f"Signed in as {account['label']} ({extra}).", "ok")
            return redirect(url_for("dashboard"))
        flash("Invalid credentials or role.", "err")
        return render_template("login.html", selected_role=role)
    return render_template("login.html", selected_role="user")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "ok")
    return redirect(url_for("login"))


def get_db():
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DB", "society_water_billing"),
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


def query(sql, args=None, fetch="all"):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args or ())
            if fetch == "one":
                row = cur.fetchone()
            elif fetch == "all":
                row = cur.fetchall()
            else:
                row = None
            while cur.nextset():
                pass
            return row
    finally:
        conn.close()


@app.route("/")
def dashboard():
    stats = query(
        """
        SELECT
            (SELECT COUNT(*) FROM society) AS societies,
            (SELECT COUNT(*) FROM household) AS households,
            (SELECT COUNT(*) FROM supplier WHERE is_active = 1) AS suppliers,
            (SELECT COUNT(*) FROM booking WHERE status = 'PENDING') AS pending_bookings,
            (SELECT COALESCE(SUM(amount), 0) FROM bill) AS billed,
            (SELECT COALESCE(SUM(amount), 0) FROM payment) AS collected,
            (SELECT COALESCE(SUM(amount - paid_total), 0) FROM bill) AS outstanding
        """,
        fetch="one",
    )
    recent = query(
        """
        SELECT booking_id, society_name, flat_no, resident_name,
               supplier_name, requested_litres, status, booking_date
        FROM v_booking_details
        ORDER BY booking_id DESC
        LIMIT 6
        """
    )
    dues = query(
        """
        SELECT society_name, flat_no, resident_name, billed, paid, outstanding
        FROM v_outstanding
        WHERE outstanding > 0
        ORDER BY outstanding DESC
        """
    )
    return render_template("dashboard.html", stats=stats, recent=recent, dues=dues, role=session.get("role"))


@app.route("/societies", methods=["GET", "POST"])
def societies():
    if request.method == "POST":
        query(
            """
            INSERT INTO society (name, address, city, contact_phone)
            VALUES (%s, %s, %s, %s)
            """,
            (
                request.form["name"].strip(),
                request.form["address"].strip(),
                request.form["city"].strip(),
                request.form.get("contact_phone") or None,
            ),
            fetch="none",
        )
        flash("Society added.", "ok")
        return redirect(url_for("societies"))
    rows = query("SELECT * FROM society ORDER BY society_id")
    return render_template("societies.html", rows=rows)


@app.route("/households", methods=["GET", "POST"])
def households():
    if request.method == "POST":
        try:
            query(
                """
                INSERT INTO household (society_id, flat_no, resident_name, phone)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    request.form["society_id"],
                    request.form["flat_no"].strip(),
                    request.form["resident_name"].strip(),
                    request.form.get("phone") or None,
                ),
                fetch="none",
            )
            flash("Household added.", "ok")
        except pymysql.err.IntegrityError:
            flash("That flat number already exists in this society (UNIQUE constraint).", "err")
        return redirect(url_for("households"))
    rows = query(
        """
        SELECT h.*, s.name AS society_name
        FROM household h
        JOIN society s ON s.society_id = h.society_id
        ORDER BY s.name, h.flat_no
        """
    )
    societies = query("SELECT society_id, name FROM society ORDER BY name")
    return render_template("households.html", rows=rows, societies=societies)


@app.route("/suppliers", methods=["GET", "POST"])
def suppliers():
    if request.method == "POST":
        try:
            query(
                """
                INSERT INTO supplier (name, phone, vehicle_no, capacity_litres, rate_per_kl)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    request.form["name"].strip(),
                    request.form["phone"].strip(),
                    request.form["vehicle_no"].strip().upper(),
                    int(request.form["capacity_litres"]),
                    request.form["rate_per_kl"],
                ),
                fetch="none",
            )
            flash("Supplier added.", "ok")
        except pymysql.err.IntegrityError:
            flash("Vehicle number must be unique, or CHECK constraint failed.", "err")
        return redirect(url_for("suppliers"))
    rows = query("SELECT * FROM supplier ORDER BY supplier_id")
    return render_template("suppliers.html", rows=rows)


@app.route("/bookings", methods=["GET", "POST"])
def bookings():
    if request.method == "POST":
        query(
            """
            INSERT INTO booking (household_id, supplier_id, booking_date, requested_litres, status, notes)
            VALUES (%s, %s, %s, %s, 'PENDING', %s)
            """,
            (
                request.form["household_id"],
                request.form["supplier_id"],
                request.form["booking_date"],
                int(request.form["requested_litres"]),
                request.form.get("notes") or None,
            ),
            fetch="none",
        )
        flash("Booking created.", "ok")
        return redirect(url_for("bookings"))
    rows = query("SELECT * FROM v_booking_details ORDER BY booking_id DESC")
    households = query(
        """
        SELECT h.household_id, CONCAT(s.name, ' / ', h.flat_no, ' — ', h.resident_name) AS label
        FROM household h
        JOIN society s ON s.society_id = h.society_id
        ORDER BY s.name, h.flat_no
        """
    )
    suppliers = query(
        "SELECT supplier_id, CONCAT(name, ' (', vehicle_no, ')') AS label FROM supplier WHERE is_active = 1"
    )
    return render_template(
        "bookings.html",
        rows=rows,
        households=households,
        suppliers=suppliers,
        today=date.today().isoformat(),
    )


@app.route("/bookings/<int:booking_id>/confirm", methods=["POST"])
def confirm_booking(booking_id):
    query(
        "UPDATE booking SET status = 'CONFIRMED' WHERE booking_id = %s AND status = 'PENDING'",
        (booking_id,),
        fetch="none",
    )
    flash("Booking confirmed.", "ok")
    return redirect(url_for("bookings"))


@app.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
def cancel_booking(booking_id):
    query(
        "UPDATE booking SET status = 'CANCELLED' WHERE booking_id = %s AND status IN ('PENDING','CONFIRMED')",
        (booking_id,),
        fetch="none",
    )
    flash("Booking cancelled.", "ok")
    return redirect(url_for("bookings"))


@app.route("/deliveries", methods=["GET", "POST"])
def deliveries():
    if request.method == "POST":
        try:
            query(
                "CALL sp_record_delivery(%s, %s, %s)",
                (
                    request.form["booking_id"],
                    int(request.form["delivered_litres"]),
                    request.form["delivery_date"].replace("T", " "),
                ),
                fetch="none",
            )
            flash("Delivery recorded and bill generated (stored procedure).", "ok")
        except pymysql.MySQLError as e:
            flash(str(e.args[1] if len(e.args) > 1 else e), "err")
        return redirect(url_for("deliveries"))
    open_bookings = query(
        """
        SELECT booking_id, society_name, flat_no, resident_name, requested_litres, status
        FROM v_booking_details
        WHERE status IN ('PENDING', 'CONFIRMED')
        ORDER BY booking_id
        """
    )
    rows = query(
        """
        SELECT d.delivery_id, d.booking_id, d.delivery_date, d.delivered_litres,
               v.society_name, v.flat_no, v.resident_name, v.supplier_name
        FROM delivery d
        JOIN v_booking_details v ON v.booking_id = d.booking_id
        ORDER BY d.delivery_id DESC
        """
    )
    now = datetime.now().strftime("%Y-%m-%dT%H:%M")
    return render_template("deliveries.html", rows=rows, open_bookings=open_bookings, now=now)


@app.route("/bills", methods=["GET", "POST"])
def bills():
    if request.method == "POST":
        bill_id = int(request.form["bill_id"])
        amount = float(request.form["amount"])
        bill = query(
            "SELECT amount, paid_total FROM bill WHERE bill_id = %s",
            (bill_id,),
            fetch="one",
        )
        remaining = float(bill["amount"]) - float(bill["paid_total"])
        if amount <= 0 or amount > remaining + 0.001:
            flash("Payment must be greater than 0 and not more than remaining due.", "err")
            return redirect(url_for("bills"))
        try:
            query(
                """
                INSERT INTO payment (bill_id, payment_date, amount, method, reference_no)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    bill_id,
                    request.form["payment_date"],
                    amount,
                    request.form["method"],
                    request.form.get("reference_no") or None,
                ),
                fetch="none",
            )
            flash("Payment saved. Trigger updated bill status.", "ok")
        except pymysql.MySQLError as e:
            flash(str(e.args[1] if len(e.args) > 1 else e), "err")
        return redirect(url_for("bills"))
    rows = query(
        """
        SELECT b.bill_id, b.bill_date, b.litres, b.rate_per_kl, b.amount,
               b.paid_total, (b.amount - b.paid_total) AS remaining, b.status,
               h.flat_no, h.resident_name, s.name AS society_name
        FROM bill b
        JOIN household h ON h.household_id = b.household_id
        JOIN society s ON s.society_id = h.society_id
        ORDER BY b.bill_id DESC
        """
    )
    payments = query(
        """
        SELECT p.payment_id, p.bill_id, p.payment_date, p.amount, p.method, p.reference_no
        FROM payment p
        ORDER BY p.payment_id DESC
        LIMIT 12
        """
    )
    return render_template("bills.html", rows=rows, payments=payments, today=date.today().isoformat())


@app.route("/reports/outstanding")
def report_outstanding():
    """
    Use Case 6 — Cursor
    Calls sp_print_outstanding_summary(), which uses a MySQL CURSOR to
    iterate row-by-row over every household with outstanding dues and
    returns the result set via a temporary table.
    """
    # The stored procedure must exist in the DB (see sql/schema.sql).
    # It returns exactly one result set, so we fetch it with fetchall().
    rows = query("CALL sp_print_outstanding_summary()")
    return render_template("report_outstanding.html", rows=rows)


@app.route("/schema")
def schema_page():
    return render_template("schema.html")


if __name__ == "__main__":
    app.run(debug=True, port=5050)
