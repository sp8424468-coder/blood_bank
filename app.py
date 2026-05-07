from flask import Flask, render_template, request, jsonify, redirect, url_for
import sqlite3
import os
from datetime import datetime
 
app = Flask(__name__)
DB_PATH = "blood_bank.db"
 
# ── Database Setup ──────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn
 
def init_db():
    conn = get_db()
    cur = conn.cursor()
 
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS donors (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL,
            age         INTEGER NOT NULL,
            blood_group TEXT    NOT NULL,
            phone       TEXT    NOT NULL,
            email       TEXT,
            city        TEXT    NOT NULL,
            last_donated DATE,
            available   INTEGER DEFAULT 1,
            registered_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
 
        CREATE TABLE IF NOT EXISTS blood_stock (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            blood_group TEXT    NOT NULL UNIQUE,
            units       INTEGER DEFAULT 0,
            updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP
        );
 
        CREATE TABLE IF NOT EXISTS requests (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_name TEXT   NOT NULL,
            blood_group TEXT    NOT NULL,
            units_needed INTEGER NOT NULL,
            hospital    TEXT    NOT NULL,
            contact     TEXT    NOT NULL,
            urgency     TEXT    DEFAULT 'Normal',
            status      TEXT    DEFAULT 'Pending',
            requested_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
 
        CREATE TABLE IF NOT EXISTS donations (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            donor_id    INTEGER REFERENCES donors(id),
            blood_group TEXT    NOT NULL,
            units       INTEGER DEFAULT 1,
            donated_at  DATETIME DEFAULT CURRENT_TIMESTAMP
        );
    """)
 
    # Seed blood groups
    groups = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']
    for g in groups:
        cur.execute("INSERT OR IGNORE INTO blood_stock (blood_group, units) VALUES (?, ?)", (g, 0))
 
    conn.commit()
    conn.close()
 
# ── Routes ──────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    conn = get_db()
    stock = conn.execute("SELECT * FROM blood_stock ORDER BY blood_group").fetchall()
    recent_requests = conn.execute(
        "SELECT * FROM requests ORDER BY requested_at DESC LIMIT 5"
    ).fetchall()
    donor_count = conn.execute("SELECT COUNT(*) as c FROM donors WHERE available=1").fetchone()["c"]
    pending_requests = conn.execute("SELECT COUNT(*) as c FROM requests WHERE status='Pending'").fetchone()["c"]
    conn.close()
    return render_template("index.html", stock=stock, recent_requests=recent_requests,
                           donor_count=donor_count, pending_requests=pending_requests)
 
# ── Donors ──────────────────────────────────────────────────────────────────
@app.route("/donors")
def donors():
    bg = request.args.get("blood_group", "")
    city = request.args.get("city", "")
    conn = get_db()
    query = "SELECT * FROM donors WHERE 1=1"
    params = []
    if bg:
        query += " AND blood_group=?"
        params.append(bg)
    if city:
        query += " AND city LIKE ?"
        params.append(f"%{city}%")
    query += " ORDER BY registered_at DESC"
    donors_list = conn.execute(query, params).fetchall()
    conn.close()
    return render_template("donors.html", donors=donors_list, bg=bg, city=city)
 
@app.route("/donors/add", methods=["GET", "POST"])
def add_donor():
    if request.method == "POST":
        d = request.form
        conn = get_db()
        conn.execute("""
            INSERT INTO donors (name, age, blood_group, phone, email, city, last_donated)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (d["name"], d["age"], d["blood_group"], d["phone"],
              d.get("email"), d["city"], d.get("last_donated") or None))
        conn.commit()
        conn.close()
        return redirect(url_for("donors"))
    return render_template("add_donor.html")
 
@app.route("/donors/delete/<int:donor_id>", methods=["POST"])
def delete_donor(donor_id):
    conn = get_db()
    conn.execute("DELETE FROM donors WHERE id=?", (donor_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("donors"))
 
@app.route("/donors/toggle/<int:donor_id>", methods=["POST"])
def toggle_donor(donor_id):
    conn = get_db()
    conn.execute("UPDATE donors SET available = 1 - available WHERE id=?", (donor_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("donors"))
 
# ── Requests ─────────────────────────────────────────────────────────────────
@app.route("/requests")
def blood_requests():
    conn = get_db()
    reqs = conn.execute("SELECT * FROM requests ORDER BY requested_at DESC").fetchall()
    conn.close()
    return render_template("requests.html", requests=reqs)
 
@app.route("/requests/add", methods=["GET", "POST"])
def add_request():
    if request.method == "POST":
        d = request.form
        conn = get_db()
        conn.execute("""
            INSERT INTO requests (patient_name, blood_group, units_needed, hospital, contact, urgency)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (d["patient_name"], d["blood_group"], d["units_needed"],
              d["hospital"], d["contact"], d["urgency"]))
        conn.commit()
        conn.close()
        return redirect(url_for("blood_requests"))
    return render_template("add_request.html")
 
@app.route("/requests/update/<int:req_id>", methods=["POST"])
def update_request(req_id):
    status = request.form["status"]
    conn = get_db()
    conn.execute("UPDATE requests SET status=? WHERE id=?", (status, req_id))
    conn.commit()
    conn.close()
    return redirect(url_for("blood_requests"))
 
# ── Stock ─────────────────────────────────────────────────────────────────────
@app.route("/stock")
def stock():
    conn = get_db()
    s = conn.execute("SELECT * FROM blood_stock ORDER BY blood_group").fetchall()
    donations = conn.execute("""
        SELECT d.donated_at, dn.name, d.blood_group, d.units
        FROM donations d JOIN donors dn ON d.donor_id = dn.id
        ORDER BY d.donated_at DESC LIMIT 20
    """).fetchall()
    conn.close()
    return render_template("stock.html", stock=s, donations=donations)
 
@app.route("/stock/update", methods=["POST"])
def update_stock():
    bg = request.form["blood_group"]
    action = request.form["action"]
    units = int(request.form["units"])
    conn = get_db()
    if action == "add":
        conn.execute("UPDATE blood_stock SET units = units + ?, updated_at=CURRENT_TIMESTAMP WHERE blood_group=?", (units, bg))
    elif action == "use":
        conn.execute("UPDATE blood_stock SET units = MAX(0, units - ?), updated_at=CURRENT_TIMESTAMP WHERE blood_group=?", (units, bg))
    conn.commit()
    conn.close()
    return redirect(url_for("stock"))
 
@app.route("/donate/<int:donor_id>", methods=["POST"])
def record_donation(donor_id):
    conn = get_db()
    donor = conn.execute("SELECT * FROM donors WHERE id=?", (donor_id,)).fetchone()
    if donor:
        conn.execute("INSERT INTO donations (donor_id, blood_group, units) VALUES (?, ?, 1)",
                     (donor_id, donor["blood_group"]))
        conn.execute("UPDATE blood_stock SET units = units + 1, updated_at=CURRENT_TIMESTAMP WHERE blood_group=?",
                     (donor["blood_group"],))
        conn.execute("UPDATE donors SET last_donated=DATE('now') WHERE id=?", (donor_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("stock"))
 
# ── API ───────────────────────────────────────────────────────────────────────
@app.route("/api/stock")
def api_stock():
    conn = get_db()
    s = conn.execute("SELECT blood_group, units FROM blood_stock").fetchall()
    conn.close()
    return jsonify([dict(r) for r in s])
 
@app.route("/api/find-donors")
def api_find_donors():
    bg = request.args.get("blood_group", "")
    conn = get_db()
    donors_list = conn.execute(
        "SELECT name, phone, city, blood_group FROM donors WHERE blood_group=? AND available=1", (bg,)
    ).fetchall()
    conn.close()
    return jsonify([dict(d) for d in donors_list])
 
if __name__ == "__main__":
    init_db()
    app.run(debug=True)