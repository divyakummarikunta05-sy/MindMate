#!/usr/bin/env python3
"""
MindMate v1.1 — Emotion-aware study companion (single-file)
- Python 3.8+ (tested on 3.14)
- Uses built-in SQLite, no external packages required

How to use:
1. Save this file as mindmate.py
2. Run: python mindmate.py
3. Use the menu options to log moods, create timetables, start sessions, view analytics.
"""

import sqlite3
import os
import csv
import time
import random
import textwrap
from datetime import datetime, timedelta, timezone

DB_FILE = "mindmate.db"
PRE_WARNING_SEC_DEFAULT = 30

# ----------------- Database helpers -----------------
def get_conn():
    return sqlite3.connect(DB_FILE)

def init_db():
    with get_conn() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS feelings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mood TEXT NOT NULL,
            intensity INTEGER,
            notes TEXT,
            created_at TEXT NOT NULL
        );
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS timetables (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            total_minutes INTEGER
        );
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS timetable_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timetable_id INTEGER NOT NULL,
            topic TEXT NOT NULL,
            minutes INTEGER NOT NULL,
            seq INTEGER NOT NULL,
            FOREIGN KEY(timetable_id) REFERENCES timetables(id)
        );
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timetable_id INTEGER,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            items_completed INTEGER DEFAULT 0
        );
        """)
        conn.commit()

# ----------------- Motivational quotes -----------------
QUOTES = [
    "Focus on progress, not perfection.",
    "Small steps every day lead to big results.",
    "Do something today that your future self will thank you for.",
    "One hour of focus beats ten hours of distraction.",
    "You don’t have to be great to start, but you have to start to be great."
]

def random_quote():
    return random.choice(QUOTES)

# ----------------- Suggestions -----------------
SIMPLE_SUGGESTIONS = {
    "sad": [
        "Take 5 minutes to breathe slowly. Then write one tiny positive thing that happened today.",
        "Listen to a gentle song you like and step outside for 5 minutes.",
        "If you're comfortable, share how you feel with one friend — asking for support helps."
    ],
    "anxious": [
        "Try the 4-4-4 breathing: inhale 4s, hold 4s, exhale 4s. Repeat 4 times.",
        "Break tasks into 10-minute chunks — start with one 10-minute step now.",
        "Make a short checklist; crossing off a tiny task reduces anxiety."
    ],
    "tired": [
        "Short nap (20 mins) can help. Or stretch and walk for 7–10 minutes.",
        "Lower bright screens for a while. Hydrate and eat a light snack.",
        "If possible, reduce heavy tasks and do a simple task for 15 minutes."
    ],
    "happy": [
        "Great! Celebrate small wins — reward yourself after a focused study session.",
        "Turn this energy into momentum: pick one hard topic and start now."
    ],
    "angry": [
        "Step away for a few minutes. Box breathing (inhale 4, hold 4, exhale 4, hold 4) helps.",
        "Write the reason for anger for 3 minutes, then make a short plan to address it."
    ],
    "neutral": [
        "Good time to set a small goal and try a 25-minute focused session (Pomodoro).",
        "Create a short plan for the next 2 hours and commit to the first 30 minutes."
    ]
}

def get_suggestions_for_mood(mood):
    mood_lower = mood.strip().lower()
    for key in SIMPLE_SUGGESTIONS:
        if key in mood_lower or mood_lower in key:
            return SIMPLE_SUGGESTIONS[key]
    return ["Take a deep breath. Break tasks into small steps. Try a 25-minute focused session."]

# ----------------- Feelings -----------------
def add_feeling(mood, intensity=None, notes=""):
    created_at = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO feelings (mood, intensity, notes, created_at) VALUES (?, ?, ?, ?)",
            (mood.strip(), intensity, notes.strip(), created_at)
        )
        conn.commit()
    print("Saved your entry. Thank you for sharing ❤️")

def list_feelings(limit=20):
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT id, mood, intensity, notes, created_at FROM feelings ORDER BY created_at DESC LIMIT ?",
            (limit,)
        )
        rows = cur.fetchall()
    if not rows:
        print("No feelings logged yet.")
        return
    for r in rows:
        ts = r[4]
        print(f"[{r[0]}] {r[1]} (intensity: {r[2] or '-'}) at {ts}")
        print(f"    {r[3] or '-'}")

# ----------------- Timetable -----------------
def create_timetable(name, topics, total_minutes=None):
    created_at = datetime.now(timezone.utc).isoformat()
    norm = []
    if not topics:
        print("No topics provided.")
        return None
    if isinstance(topics[0], str):
        for t in topics:
            norm.append((t.strip(), 1))
    else:
        for t in topics:
            name_t = t.get("topic") if isinstance(t, dict) else str(t)
            w = t.get("weight", 1) if isinstance(t, dict) else 1
            norm.append((name_t.strip(), max(1, int(w))))
    total_weight = sum(w for _, w in norm)
    if total_minutes is None:
        total_minutes = total_weight * 25
    alloc = []
    remaining = total_minutes
    for i, (topic, w) in enumerate(norm):
        if i == len(norm) - 1:
            m = remaining
        else:
            m = max(5, int(round(total_minutes * (w / total_weight))))
            remaining -= m
        alloc.append((topic, m))
    with get_conn() as conn:
        cur = conn.execute("INSERT INTO timetables (name, created_at, total_minutes) VALUES (?, ?, ?)",
                           (name.strip(), created_at, total_minutes))
        tid = cur.lastrowid
        for seq, (topic, minutes) in enumerate(alloc, start=1):
            conn.execute("INSERT INTO timetable_items (timetable_id, topic, minutes, seq) VALUES (?, ?, ?, ?)",
                         (tid, topic, minutes, seq))
        conn.commit()
    print(f"Created timetable '{name}' ({total_minutes} minutes total).")
    return tid

def show_timetable(tid):
    with get_conn() as conn:
        cur = conn.execute("SELECT name, created_at, total_minutes FROM timetables WHERE id = ?", (tid,))
        tt = cur.fetchone()
        if not tt:
            print("Timetable not found.")
            return
        print(f"Timetable: {tt[0]}  (created: {tt[1]}, total minutes: {tt[2]})")
        cur = conn.execute("SELECT seq, topic, minutes FROM timetable_items WHERE timetable_id = ? ORDER BY seq", (tid,))
        rows = cur.fetchall()
        for r in rows:
            print(f"  {r[0]}. {r[1]} — {r[2]} minutes")

def list_timetables(limit=10):
    with get_conn() as conn:
        cur = conn.execute("SELECT id, name, created_at, total_minutes FROM timetables ORDER BY created_at DESC LIMIT ?", (limit,))
        rows = cur.fetchall()
    if not rows:
        print("No timetables yet.")
        return
    for r in rows:
        print(f"[{r[0]}] {r[1]} — {r[3]} min (created {r[2]})")

def export_timetable_csv(tid, filename="timetable_export.csv"):
    with get_conn() as conn:
        cur = conn.execute("SELECT name, created_at, total_minutes FROM timetables WHERE id = ?", (tid,))
        tt = cur.fetchone()
        if not tt:
            print("Timetable not found.")
            return
        cur = conn.execute("SELECT seq, topic, minutes FROM timetable_items WHERE timetable_id = ? ORDER BY seq", (tid,))
        rows = cur.fetchall()
    with open(filename, "w", newline='', encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["timetable_name", "created_at", "total_minutes"])
        writer.writerow([tt[0], tt[1], tt[2]])
        writer.writerow([])
        writer.writerow(["seq", "topic", "minutes"])
        writer.writerows(rows)
    print(f"Exported timetable to {filename}")

# ----------------- Session logging & runner -----------------
def create_session_record(timetable_id=None):
    started_at = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        cur = conn.execute("INSERT INTO sessions (timetable_id, started_at, items_completed) VALUES (?, ?, ?)",
                           (timetable_id, started_at, 0))
        sid = cur.lastrowid
        conn.commit()
    return sid

def finalize_session_record(sid, items_completed=0):
    ended_at = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET ended_at = ?, items_completed = ? WHERE id = ?",
                     (ended_at, items_completed, sid))
        conn.commit()

def beep():
    print("\a", end='', flush=True)

def countdown(seconds, pre_warning_sec=PRE_WARNING_SEC_DEFAULT, label=None):
    end_time = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    warned = False
    try:
        while True:
            remaining = (end_time - datetime.now(timezone.utc)).total_seconds()
            if remaining <= 0:
                print("\r" + " " * 80, end="\r")
                print(f"{label or 'Timer'}: Time's up! ✅")
                beep()
                return True
            if not warned and remaining <= pre_warning_sec:
                print()
                print(f"--- Pre-warning: {int(remaining)}s left for {label or 'task'} (will finish soon) ---")
                beep()
                warned = True
            m, s = divmod(int(remaining), 60)
            timer_str = f"{m:02d}:{s:02d}"
            print(f"\r{label or 'Timer'} — Remaining: {timer_str}  ", end='', flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nSession paused by user.")
        return False

def start_study_session(tid, pre_warning_sec=PRE_WARNING_SEC_DEFAULT):
    # fetch timetable items
    with get_conn() as conn:
        cur = conn.execute("SELECT name FROM timetables WHERE id = ?", (tid,))
        tt = cur.fetchone()
        if not tt:
            print("Timetable not found.")
            return
        tt_name = tt[0]
        cur = conn.execute("SELECT seq, topic, minutes FROM timetable_items WHERE timetable_id = ? ORDER BY seq", (tid,))
        items = cur.fetchall()
    if not items:
        print("No items in timetable.")
        return
    print(f"\nStarting study session: {tt_name}")
    print("Press Ctrl+C to pause/stop at any time. You can press Enter to skip a topic when prompted.\n")
    session_log = []
    sid = create_session_record(tid)
    completed_count = 0
    for seq, topic, minutes in items:
        print(f"\n== Topic {seq}: {topic} — {minutes} minutes ==")
        print("Get ready... (press Enter to start immediately)")
        input()
        print(f"Started: {topic} — {minutes} minute(s). Focus!")
        secs = max(1, int(minutes) * 60)
        completed = countdown(secs, pre_warning_sec=pre_warning_sec, label=topic)
        status = "completed" if completed else "stopped"
        if completed:
            completed_count += 1
        session_log.append({
            "seq": seq,
            "topic": topic,
            "minutes": minutes,
            "status": status,
            "timestamp": datetime.now(timezone.utc).isoformat()
        })
        # short break prompt between topics
        if completed:
            print("Short break? (y/n) — default y")
            try:
                ans = input().strip().lower()
            except KeyboardInterrupt:
                ans = "n"
            if ans in ("", "y", "yes"):
                brk = 5
                print(f"Taking a short {brk}-minute break. Relax a bit.")
                countdown(brk * 60, pre_warning_sec=min(10, pre_warning_sec), label="Break")
    finalize_session_record(sid, items_completed=completed_count)
    # session summary
    print("\nStudy session finished. Summary:")
    for s in session_log:
        print(f" {s['seq']}. {s['topic']} — {s['minutes']} min — {s['status']}")
    return session_log

# ----------------- Analytics & Streaks -----------------
def show_weekly_analytics():
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    with get_conn() as conn:
        cur = conn.execute("SELECT AVG(intensity) FROM feelings WHERE created_at >= ?", (since.isoformat(),))
        avg_int = cur.fetchone()[0]
        cur = conn.execute("SELECT COUNT(*) FROM sessions WHERE started_at >= ?", (since.isoformat(),))
        sessions_count = cur.fetchone()[0]
    print("\n--- Weekly Analytics (last 7 days) ---")
    print(f"Average mood intensity (logged): {round(avg_int,2) if avg_int is not None else 'N/A'}")
    print(f"Study sessions completed: {sessions_count}")

def show_recent_calendar(days=14):
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    with get_conn() as conn:
        cur = conn.execute("SELECT mood, intensity, notes, created_at FROM feelings WHERE created_at >= ? ORDER BY created_at DESC", (since.isoformat(),))
        rows = cur.fetchall()
    if not rows:
        print("No entries in calendar range.")
        return
    bydate = {}
    for mood, intensity, notes, created_at in rows:
        date = created_at.split('T')[0]
        bydate.setdefault(date, []).append((mood, intensity, notes, created_at))
    print(f"\n--- Mood Calendar (last {days} days) ---")
    for d in sorted(bydate.keys(), reverse=True):
        print(f"{d}:")
        for m in bydate[d]:
            t = m[3].split('T')[1][:8]
            print(f"  - {t}  {m[0]} (intensity: {m[1] or '-'}) — {m[2] or '-'}")

def show_streaks():
    with get_conn() as conn:
        cur = conn.execute("SELECT created_at FROM feelings UNION SELECT started_at FROM sessions ORDER BY created_at DESC")
        rows = cur.fetchall()
    dates = set()
    for r in rows:
        ts = r[0]
        d = ts.split('T')[0]
        dates.add(d)
    today = datetime.now(timezone.utc).date()
    streak = 0
    check = today
    while True:
        if check.isoformat() in dates:
            streak += 1
            check = check - timedelta(days=1)
        else:
            break
    print(f"\nCurrent activity streak: {streak} day(s) (days with mood or session logged)")

# ----------------- CLI helpers -----------------
def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")

def prompt_topics_quick():
    print("Enter topics separated by comma. Optionally add weight with colon, e.g.:")
    print("Math:2, Physics:1, Chemistry")
    raw = input("Topics: ").strip()
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    parsed = []
    for p in parts:
        if ":" in p:
            name, w = p.split(":", 1)
            try:
                wv = int(w)
            except:
                wv = 1
            parsed.append({"topic": name.strip(), "weight": wv})
        else:
            parsed.append({"topic": p, "weight": 1})
    return parsed

def show_quote_prompt():
    q = random_quote()
    print(f"\nQuote: \"{q}\"\n")

# ----------------- Main menu -----------------
def main_menu():
    init_db()
    while True:
        print("\n=== MindMate — Menu ===")
        print("1) Log feeling / mood")
        print("2) View recent feelings")
        print("3) Create study timetable")
        print("4) List timetables")
        print("5) Show timetable details")
        print("6) Start study session from timetable")
        print("7) Export timetable to CSV")
        print("8) Weekly analytics")
        print("9) Mood calendar (recent)")
        print("10) Show activity streak")
        print("11) Show a motivational quote")
        print("0) Exit")
        choice = input("Choose: ").strip()
        if choice == "1":
            mood = input("How are you feeling? (e.g., anxious, happy, tired): ").strip()
            if not mood:
                print("Please enter a mood.")
                continue
            intensity = input("Intensity 1-10 (optional): ").strip()
            try:
                intensity = int(intensity) if intensity != "" else None
            except:
                intensity = None
            notes = input("Any notes you want to share? (optional): ").strip()
            add_feeling(mood, intensity, notes)
            show_quote_prompt()
            print("\nSuggestions from your MindMate:")
            for s in get_suggestions_for_mood(mood):
                for line in textwrap.wrap(s, width=80):
                    print("  -", line)
        elif choice == "2":
            list_feelings()
        elif choice == "3":
            name = input("Timetable name (e.g., 'Exam Day Plan'): ").strip()
            if not name:
                print("Name required.")
                continue
            topics = prompt_topics_quick()
            tm = input("Total minutes to study (leave blank to auto-assign): ").strip()
            try:
                total_minutes = int(tm) if tm != "" else None
            except:
                total_minutes = None
            tid = create_timetable(name, topics, total_minutes)
            if tid:
                show_timetable(tid)
        elif choice == "4":
            list_timetables()
        elif choice == "5":
            tid = input("Timetable ID: ").strip()
            if not tid.isdigit():
                print("Enter numeric ID.")
                continue
            show_timetable(int(tid))
        elif choice == "6":
            tid = input("Timetable ID to start session: ").strip()
            if not tid.isdigit():
                print("Enter numeric ID.")
                continue
            pre = input(f"Pre-warning seconds (default {PRE_WARNING_SEC_DEFAULT}): ").strip()
            try:
                pre_s = int(pre) if pre != "" else PRE_WARNING_SEC_DEFAULT
            except:
                pre_s = PRE_WARNING_SEC_DEFAULT
            show_quote_prompt()
            start_study_session(int(tid), pre_warning_sec=pre_s)
        elif choice == "7":
            tid = input("Timetable ID to export: ").strip()
            if not tid.isdigit():
                print("Enter numeric ID.")
                continue
            fn = input("Filename (default: timetable_export.csv): ").strip()
            if fn == "":
                fn = "timetable_export.csv"
            export_timetable_csv(int(tid), filename=fn)
        elif choice == "8":
            show_weekly_analytics()
        elif choice == "9":
            days = input("Days to show (default 14): ").strip()
            try:
                d = int(days) if days != "" else 14
            except:
                d = 14
            show_recent_calendar(d)
        elif choice == "10":
            show_streaks()
        elif choice == "11":
            show_quote_prompt()
        elif choice == "0":
            print("Take care — study well! 👋")
            break
        else:
            print("Invalid choice.")

if __name__ == "__main__":
    main_menu()
