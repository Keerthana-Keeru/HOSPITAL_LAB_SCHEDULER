from flask import Flask, render_template, request, jsonify, g
import sqlite3
from datetime import datetime, timedelta
import os

DB_PATH = 'samples.db'
app = Flask(__name__)

# -----------------------------
# Database helpers
# -----------------------------
def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db

def init_db():
    if not os.path.exists(DB_PATH):
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute('''
            CREATE TABLE samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sample_name TEXT NOT NULL,
                prep_time INTEGER NOT NULL,      -- minutes on M1
                analysis_time INTEGER NOT NULL,  -- minutes on M2
                status TEXT NOT NULL DEFAULT 'waiting', -- waiting | in_progress | completed
                created_at TEXT NOT NULL
            )
        ''')
        conn.commit()
        conn.close()

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

# -----------------------------
# Johnson's algorithm
# -----------------------------
def johnsons_sequence(jobs):
    # jobs: list of dicts with keys id, sample_name, prep_time(M1), analysis_time(M2), status
    left = []
    right = []
    work = jobs.copy()
    while work:
        # pick job with smallest min(prep, analysis)
        job = min(work, key=lambda j: min(j['prep_time'], j['analysis_time']))
        if job['prep_time'] <= job['analysis_time']:
            left.append(job)
        else:
            right.insert(0, job)
        work.remove(job)
    return left + right

# -----------------------------
# Schedule computation
# -----------------------------
def compute_schedule(sequence):
    """
    Compute predicted start/finish times in ISO format for M1 (prep) and M2 (analysis).
    Anchor schedule to current time (now). Times in minutes.
    """
    now = datetime.now()
    m1_time = 0  # minutes elapsed on M1
    m2_time = 0  # minutes elapsed on M2
    schedule = []
    for job in sequence:
        start_m1 = m1_time
        finish_m1 = start_m1 + job['prep_time']
        start_m2 = max(finish_m1, m2_time)
        finish_m2 = start_m2 + job['analysis_time']

        # convert to datetimes
        m1_start_dt = now + timedelta(minutes=start_m1)
        m1_finish_dt = now + timedelta(minutes=finish_m1)
        m2_start_dt = now + timedelta(minutes=start_m2)
        m2_finish_dt = now + timedelta(minutes=finish_m2)

        schedule.append({
            'id': job['id'],
            'sample_name': job['sample_name'],
            'prep_time': job['prep_time'],
            'analysis_time': job['analysis_time'],
            'm1_start': m1_start_dt.isoformat(),
            'm1_finish': m1_finish_dt.isoformat(),
            'm2_start': m2_start_dt.isoformat(),
            'm2_finish': m2_finish_dt.isoformat(),
            'status': job.get('status','waiting')
        })

        m1_time = finish_m1
        m2_time = finish_m2

    makespan = m2_time  # total minutes until last finish on M2
    total_prep = sum(j['prep_time'] for j in sequence)
    total_analysis = sum(j['analysis_time'] for j in sequence)
    idle_m1 = max(0, makespan - total_prep)
    idle_m2 = max(0, makespan - total_analysis)

    meta = {
        'makespan_minutes': makespan,
        'idle_m1_minutes': idle_m1,
        'idle_m2_minutes': idle_m2,
        'now_iso': now.isoformat()
    }

    return schedule, meta

# -----------------------------
# API / Views
# -----------------------------
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/samples', methods=['GET'])
def api_get_samples():
    db = get_db()
    cur = db.execute("SELECT * FROM samples ORDER BY id")
    rows = cur.fetchall()
    samples = [dict(row) for row in rows]
    return jsonify(samples)

@app.route('/api/add_sample', methods=['POST'])
def api_add_sample():
    data = request.json
    name = data.get('sample_name','').strip()
    prep = int(data.get('prep_time', 0))
    analysis = int(data.get('analysis_time', 0))
    if not name or prep < 0 or analysis < 0:
        return jsonify({'error':'invalid input'}), 400
    db = get_db()
    db.execute(
        "INSERT INTO samples (sample_name, prep_time, analysis_time, status, created_at) VALUES (?,?,?,?,?)",
        (name, prep, analysis, 'waiting', datetime.now().isoformat())
    )
    db.commit()
    return jsonify({'ok':True})

@app.route('/api/update_status', methods=['POST'])
def api_update_status():
    data = request.json
    sid = int(data.get('id'))
    status = data.get('status')
    if status not in ('waiting','in_progress','completed'):
        return jsonify({'error':'bad status'}), 400
    db = get_db()
    db.execute("UPDATE samples SET status=? WHERE id=?", (status, sid))
    db.commit()
    return jsonify({'ok':True})

@app.route('/api/clear_all', methods=['POST'])
def api_clear_all():
    db = get_db()
    db.execute("DELETE FROM samples")
    db.commit()
    return jsonify({'ok':True})

@app.route('/api/schedule', methods=['GET'])
def api_schedule():
    """
    Returns JSON with recommended sequence (Johnson), predicted start/finish times,
    and summary meta (makespan, idle times).
    """
    db = get_db()
    # pick only waiting + in_progress samples (completed excluded)
    cur = db.execute("SELECT * FROM samples WHERE status IN ('waiting','in_progress') ORDER BY id")
    rows = cur.fetchall()
    jobs = []
    for r in rows:
        jobs.append({
            'id': r['id'],
            'sample_name': r['sample_name'],
            'prep_time': int(r['prep_time']),
            'analysis_time': int(r['analysis_time']),
            'status': r['status']
        })
    sequence = johnsons_sequence(jobs)
    schedule, meta = compute_schedule(sequence)
    return jsonify({'sequence': sequence, 'schedule': schedule, 'meta': meta})

# -----------------------------
# Start
# -----------------------------
if __name__ == '__main__':
    init_db()
    app.run(debug=True)
