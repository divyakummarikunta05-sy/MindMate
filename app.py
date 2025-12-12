# app.py - MindMate Flask app (single-file, cleaned)
from flask import Flask, render_template, request, redirect, url_for, flash, send_file
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import io, csv, os

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret")

DB_PATH = "data.db"

# -----------------------
# DB helper utilities
# -----------------------
@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db():
    """Create tables if they don't exist (safe to re-run)."""
    with get_conn() as conn:
        # mood table (generic)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS mood_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feeling TEXT,
                intensity INTEGER,
                notes TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        # timetables
        conn.execute("""
            CREATE TABLE IF NOT EXISTS timetables (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                total_minutes INTEGER DEFAULT 0
            )
        """)
        # timetable items (topics)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS timetable_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timetable_id INTEGER,
                seq INTEGER,
                topic TEXT,
                minutes INTEGER,
                FOREIGN KEY (timetable_id) REFERENCES timetables(id)
            )
        """)
        # activity log (simple study session log)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timetable_id INTEGER,
                topic TEXT,
                minutes INTEGER,
                timestamp TEXT DEFAULT (datetime('now'))
            )
        """)

# Ensure DB exists and tables created
init_db()

# -----------------------
# Routes - basic pages
# -----------------------
@app.route("/")
def index():
    return render_template("index.html")

# Mood logging
@app.route("/mood", methods=("GET", "POST"))
def mood():
    if request.method == "POST":
        feeling = request.form.get("feeling", "").strip()
        intensity = request.form.get("intensity") or None
        notes = request.form.get("notes", "").strip()
        if feeling == "":
            flash("Please enter a feeling.")
            return redirect(url_for("mood"))
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO mood_entries (feeling, intensity, notes, created_at) VALUES (?, ?, ?, ?)",
                (feeling, int(intensity) if intensity else None, notes, datetime.now(timezone.utc).isoformat())
            )
        flash("Saved your mood entry. Thank you!")
        return redirect(url_for("mood"))
    return render_template("mood.html")

# Create timetable
@app.route("/timetables/create", methods=("GET", "POST"))
def create_timetable():
    if request.method == "POST":
        name = request.form.get("name", "Untitled").strip()
        topics_raw = request.form.get("topics", "").strip()
        total_minutes = request.form.get("total_minutes") or None

        # parse topics: allow "Math:2, English:1" or "Math, English"
        topics = []
        for part in [p.strip() for p in topics_raw.split(",") if p.strip()]:
            if ":" in part:
                t, w = part.split(":", 1)
                try:
                    w = int(w)
                except Exception:
                    w = 1
                topics.append((t.strip(), max(1, w)))
            else:
                topics.append((part, 1))

        # compute minutes if not provided by weights: default 25 min slots weighted by weight
        if total_minutes:
            try:
                total_minutes = int(total_minutes)
            except Exception:
                total_minutes = None

        if not total_minutes:
            # default: 25 minutes times number of topics (weighted)
            total_minutes = sum(w * 25 for _, w in topics) if topics else 25

        with get_conn() as conn:
            cur = conn.execute("INSERT INTO timetables (name, created_at, total_minutes) VALUES (?, ?, ?)",
                               (name, datetime.now(timezone.utc).isoformat(), total_minutes))
            tt_id = cur.lastrowid
            # distribute minutes by weight proportionally if weights are provided
            total_weight = sum(w for _, w in topics) or 1
            seq = 1
            for topic_name, weight in topics:
                minutes = max(1, int(round(total_minutes * (weight / total_weight))))
                conn.execute("INSERT INTO timetable_items (timetable_id, seq, topic, minutes) VALUES (?, ?, ?, ?)",
                             (tt_id, seq, topic_name, minutes))
                seq += 1

        flash("Timetable created")
        return redirect(url_for("list_timetables"))

    return render_template("create_timetable.html")

# List timetables
@app.route("/timetables")
def list_timetables():
    with get_conn() as conn:
        rows = conn.execute("SELECT id, name, created_at, total_minutes FROM timetables ORDER BY id DESC").fetchall()
    return render_template("timetables.html", timetables=rows)

# Show timetable details
@app.route("/timetables/<int:tid>")
def timetable_detail(tid):
    with get_conn() as conn:
        tt = conn.execute("SELECT id, name, created_at, total_minutes FROM timetables WHERE id = ?", (tid,)).fetchone()
        items = conn.execute("SELECT seq, topic, minutes FROM timetable_items WHERE timetable_id = ? ORDER BY seq", (tid,)).fetchall()
    return render_template("timetable_detail.html", tt=tt, items=items)

# Start study session (render session page)
@app.route("/timetables/<int:tid>/start")
def start_timetable(tid):
    with get_conn() as conn:
        tt = conn.execute("SELECT id, name, created_at, total_minutes FROM timetables WHERE id = ?", (tid,)).fetchone()
        items = conn.execute("SELECT seq, topic, minutes FROM timetable_items WHERE timetable_id = ? ORDER BY seq", (tid,)).fetchall()
    # convert items to seconds for the template
    items_dicts = [{"seq": r["seq"], "topic": r["topic"], "minutes": r["minutes"], "seconds": r["minutes"] * 60} for r in items]
    return render_template("session.html", tt=tt, items=items_dicts)

# Export timetable to CSV
@app.route("/timetables/<int:tid>/export")
def export_timetable(tid):
    with get_conn() as conn:
        tt = conn.execute("SELECT id, name, created_at, total_minutes FROM timetables WHERE id = ?", (tid,)).fetchone()
        items = conn.execute("SELECT seq, topic, minutes FROM timetable_items WHERE timetable_id = ? ORDER BY seq", (tid,)).fetchall()
    # build CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Timetable", tt["name"]])
    writer.writerow([])
    writer.writerow(["Seq", "Topic", "Minutes"])
    for r in items:
        writer.writerow([r["seq"], r["topic"], r["minutes"]])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode("utf-8")), mimetype="text/csv",
                     as_attachment=True, download_name=f"{tt['name']}.csv")

# Simple activity logging endpoint (used by session if you want to record study done)
@app.route("/activity/log", methods=("POST",))
def activity_log():
    tid = request.form.get("timetable_id")
    topic = request.form.get("topic")
    minutes = int(request.form.get("minutes") or 0)
    with get_conn() as conn:
        conn.execute("INSERT INTO activity_log (timetable_id, topic, minutes, timestamp) VALUES (?, ?, ?, ?)",
                     (tid, topic, minutes, datetime.now(timezone.utc).isoformat()))
    return ("", 204)

# -----------------------
# Analytics route
# -----------------------
@app.route("/analytics")
def analytics():
    # robust analytics: detect mood table and timestamp column names
    with get_conn() as conn:
        tbls = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]

        # Guess a mood-like table name
        possible_tables = ["mood_entries", "moods", "feelings", "entries", "logs"]
        mood_table = next((t for t in possible_tables if t in tbls), None)
        if not mood_table:
            # attempt to find any table with a mood-related keyword
            for t in tbls:
                if any(k in t.lower() for k in ("mood", "feel", "entry", "log")):
                    mood_table = t
                    break

        if not mood_table:
            # no mood table — prepare empty mood analytics, but continue to study analytics
            mood_cols = []
        else:
            # Inspect columns of the chosen table
            mood_cols = [c[1] for c in conn.execute(f"PRAGMA table_info({mood_table})").fetchall()]

    # last 7 days (UTC) range
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=6)

    # compute mood labels & counts (per-day)
    labels = []
    counts = []
    if mood_table and mood_cols:
        # Try common timestamp column names
        candidates = ["timestamp", "created_at", "created", "time", "ts", "date"]
        ts_col = next((c for c in candidates if c in mood_cols), None)
        if not ts_col:
            ts_col = next((c for c in mood_cols if any(k in c for k in ("date", "time", "created"))), None)

        rows = []
        if ts_col:
            try:
                with get_conn() as conn:
                    q = f"""
                        SELECT DATE({ts_col}) AS day, COUNT(*) AS cnt
                        FROM {mood_table}
                        WHERE DATE({ts_col}) BETWEEN ? AND ?
                        GROUP BY DATE({ts_col})
                        ORDER BY DATE({ts_col})
                    """
                    rows = conn.execute(q, (start.isoformat(), today.isoformat())).fetchall()
            except sqlite3.OperationalError:
                # fallback: read all rows and try to parse timestamps in Python
                with get_conn() as conn:
                    all_rows = conn.execute(f"SELECT {', '.join(mood_cols)} FROM {mood_table}").fetchall()
                counts_by_day = {}
                if ts_col in mood_cols:
                    idx = mood_cols.index(ts_col)
                    for r in all_rows:
                        val = r[idx]
                        try:
                            if val is None:
                                continue
                            if isinstance(val, (int, float)):
                                d = datetime.utcfromtimestamp(int(val)).date()
                            else:
                                # try isoformat parsing
                                d = datetime.fromisoformat(str(val)).date()
                            dstr = d.isoformat()
                            if start.isoformat() <= dstr <= today.isoformat():
                                counts_by_day[dstr] = counts_by_day.get(dstr, 0) + 1
                        except Exception:
                            continue
                    rows = sorted([(day, cnt) for day, cnt in counts_by_day.items()])

        counts_by_day = {r[0]: r[1] for r in rows}
        for i in range(7):
            d = start + timedelta(days=i)
            dstr = d.isoformat()
            labels.append(dstr)
            counts.append(counts_by_day.get(dstr, 0))
    else:
        # no mood table or cols — show zeros
        for i in range(7):
            d = start + timedelta(days=i)
            labels.append(d.isoformat())
            counts.append(0)

    total_moods = sum(counts)
    if any(counts):
        max_idx = max(range(len(counts)), key=lambda i: counts[i])
        min_idx = min(range(len(counts)), key=lambda i: counts[i])
        best_day = f"{labels[max_idx]} ({counts[max_idx]})"
        worst_day = f"{labels[min_idx]} ({counts[min_idx]})"
    else:
        best_day = "No entries"
        worst_day = "No entries"

    # -----------------------
    # Study analytics (from activity_log)
    # -----------------------
    with get_conn() as conn:
        study_rows = conn.execute("""
            SELECT topic, SUM(minutes) as total_minutes
            FROM activity_log
            GROUP BY topic
            ORDER BY total_minutes DESC
        """).fetchall()

        daily_rows = conn.execute("""
            SELECT DATE(timestamp) as day, SUM(minutes) as mins
            FROM activity_log
            WHERE DATE(timestamp) BETWEEN ? AND ?
            GROUP BY DATE(timestamp)
            ORDER BY DATE(timestamp)
        """, (start.isoformat(), today.isoformat())).fetchall()

    study_labels = [r[0] for r in study_rows]
    study_minutes = [r[1] for r in study_rows]

    # map daily rows to dict for chart
    daily_map = {r[0]: r[1] for r in daily_rows}
    daily_study_labels = []
    daily_study_minutes = []
    for i in range(7):
        d = start + timedelta(days=i)
        dstr = d.isoformat()
        daily_study_labels.append(dstr)
        daily_study_minutes.append(daily_map.get(dstr, 0))

    if study_minutes:
        most_studied = f"{study_labels[0]} ({study_minutes[0]} mins)"
    else:
        most_studied = "No study logged"

    total_study_last7 = sum(daily_study_minutes)

    return render_template(
        "analytics.html",
        labels=labels, counts=counts,
        total_moods=total_moods,
        best_day=best_day, worst_day=worst_day,
        study_labels=study_labels, study_minutes=study_minutes,
        daily_study_labels=daily_study_labels, daily_study_minutes=daily_study_minutes,
        most_studied=most_studied, total_study_last7=total_study_last7
    )

# -----------------------
# small helper route: show DB info (dev only)
# -----------------------
@app.route("/_dbinfo")
def dbinfo():
    with get_conn() as conn:
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        info = {}
        for t in tables:
            tname = t[0]
            cols = conn.execute(f"PRAGMA table_info({tname})").fetchall()
            info[tname] = cols
    return {"tables": {k: [list(c) for c in v] for k, v in info.items()}}

# -----------------------
# run
# -----------------------
if __name__ == "__main__":
    # ensure DB exists
    if not os.path.exists(DB_PATH):
        init_db()
    app.run(debug=True, port=5000)
