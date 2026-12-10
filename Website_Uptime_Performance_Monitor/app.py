import os
import csv
import io
import time
import sqlite3
import threading
import socket
import ipaddress
from datetime import datetime, timedelta
from urllib.parse import urlsplit, urlunsplit

import requests
from flask import (
    Flask, Response, jsonify, render_template_string,
    request, redirect, url_for, flash
)

# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "monitor.db")

DEFAULT_INTERVAL = max(30, int(os.getenv("CHECK_INTERVAL", "60")))
MIN_INTERVAL = 30
MAX_INTERVAL = 3600
TIMEOUT = 12
MAX_SITES = 100
POLL_SECONDS = 5

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "change-this-secret-key")

_db_lock = threading.RLock()
_monitor_thread = None
_monitor_lock = threading.Lock()


# ============================================================
# DATABASE
# ============================================================

def connect_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db():
    """Create tables and retain compatibility with the old checks table."""
    with _db_lock, connect_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS monitored_sites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                interval_seconds INTEGER NOT NULL DEFAULT 60,
                enabled INTEGER NOT NULL DEFAULT 1
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                checked_at TEXT NOT NULL,
                status_code INTEGER,
                response_time_ms REAL,
                is_up INTEGER NOT NULL,
                error TEXT
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_checks_url_time
            ON checks(url, checked_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_sites_enabled
            ON monitored_sites(enabled)
        """)


# ============================================================
# URL VALIDATION / PUBLIC TARGET PROTECTION
# ============================================================

def normalize_and_validate_url(raw_url):
    """
    Accept public HTTP/HTTPS websites only.
    Reject local/private IP targets to prevent the monitor being used
    to probe private services or internal network addresses.
    """
    value = (raw_url or "").strip()
    if not value:
        raise ValueError("Enter a website URL.")

    if "://" not in value:
        value = "https://" + value

    try:
        parts = urlsplit(value)
        scheme = parts.scheme.lower()
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        raise ValueError("The URL format is invalid.")

    if scheme not in ("http", "https"):
        raise ValueError("Only HTTP and HTTPS URLs are supported.")

    if not hostname:
        raise ValueError("Enter a valid domain name.")

    if parts.username or parts.password:
        raise ValueError("URLs containing usernames or passwords are not allowed.")

    if port and not (1 <= port <= 65535):
        raise ValueError("The port number is invalid.")

    host = hostname.lower().rstrip(".")
    if host in ("localhost",) or host.endswith(".localhost") or host.endswith(".local"):
        raise ValueError("Local network addresses cannot be monitored.")

    # Reject literal private, loopback, link-local, multicast and reserved IPs.
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise ValueError("Private or non-public IP addresses cannot be monitored.")
    except ValueError as exc:
        if "cannot be monitored" in str(exc):
            raise
        # It was a domain name, not a literal IP address.
        pass

    # Resolve the domain and reject domains pointing to non-public addresses.
    try:
        addresses = socket.getaddrinfo(host, port or (443 if scheme == "https" else 80))
    except socket.gaierror:
        raise ValueError("The domain could not be resolved. Check the URL.")

    for address in addresses:
        resolved_ip = ipaddress.ip_address(address[4][0])
        if not resolved_ip.is_global:
            raise ValueError("This domain resolves to a private or non-public address.")

    clean_path = parts.path or ""
    normalized = urlunsplit((scheme, parts.netloc, clean_path, parts.query, ""))
    return normalized


# ============================================================
# WEBSITE MANAGEMENT
# ============================================================

def get_sites():
    with connect_db() as conn:
        rows = conn.execute("""
            SELECT
                s.*,
                latest.checked_at AS last_checked,
                latest.status_code,
                latest.response_time_ms,
                latest.is_up,
                latest.error
            FROM monitored_sites s
            LEFT JOIN (
                SELECT c1.*
                FROM checks c1
                JOIN (
                    SELECT url, MAX(id) AS max_id
                    FROM checks
                    GROUP BY url
                ) x ON x.max_id = c1.id
            ) latest ON latest.url = s.url
            WHERE s.enabled = 1
            ORDER BY s.created_at DESC
        """).fetchall()
    return [dict(row) for row in rows]


def add_site(raw_url, interval_seconds):
    url = normalize_and_validate_url(raw_url)

    try:
        interval_seconds = int(interval_seconds)
    except (TypeError, ValueError):
        raise ValueError("Choose a valid monitoring interval.")

    if interval_seconds < MIN_INTERVAL or interval_seconds > MAX_INTERVAL:
        raise ValueError(
            f"Monitoring interval must be between {MIN_INTERVAL} and {MAX_INTERVAL} seconds."
        )

    with _db_lock, connect_db() as conn:
        count = conn.execute("""
            SELECT COUNT(*) FROM monitored_sites WHERE enabled = 1
        """).fetchone()[0]

        existing = conn.execute(
            "SELECT id FROM monitored_sites WHERE url = ?", (url,)
        ).fetchone()

        if existing:
            raise ValueError("This website is already in your monitoring list.")

        if count >= MAX_SITES:
            raise ValueError(f"You can monitor up to {MAX_SITES} websites.")

        conn.execute("""
            INSERT INTO monitored_sites
            (url, created_at, interval_seconds, enabled)
            VALUES (?, ?, ?, 1)
        """, (
            url,
            datetime.now().astimezone().isoformat(timespec="seconds"),
            interval_seconds
        ))

    return url


def remove_site(site_id):
    with _db_lock, connect_db() as conn:
        conn.execute(
            "DELETE FROM monitored_sites WHERE id = ?",
            (site_id,)
        )
    # Historical check rows are retained in the database.


# ============================================================
# MONITORING ENGINE
# ============================================================

def check_site(url):
    started = time.perf_counter()
    status_code = None
    error = None
    is_up = 0

    try:
        # Do not follow redirects automatically. A redirect response still
        # proves that the website's server responded.
        response = requests.get(
            url,
            timeout=TIMEOUT,
            allow_redirects=False,
            stream=True,
            headers={"User-Agent": "Website-Uptime-Performance-Monitor/2.0"}
        )
        status_code = response.status_code
        is_up = 1 if status_code < 500 else 0

        if status_code >= 400:
            error = f"HTTP {status_code}"
        elif 300 <= status_code < 400:
            error = f"Redirect HTTP {status_code}"

        response.close()

    except requests.RequestException as exc:
        error = str(exc)[:250]
        is_up = 0

    response_time = round((time.perf_counter() - started) * 1000, 2)
    checked_at = datetime.now().astimezone().isoformat(timespec="seconds")

    with _db_lock, connect_db() as conn:
        conn.execute("""
            INSERT INTO checks
            (url, checked_at, status_code, response_time_ms, is_up, error)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (url, checked_at, status_code, response_time, is_up, error))

    return {
        "url": url,
        "status_code": status_code,
        "response_time_ms": response_time,
        "is_up": bool(is_up),
        "error": error,
        "checked_at": checked_at
    }


def run_cycle():
    """Manually check every currently registered website once."""
    results = []
    for site in get_sites():
        results.append(check_site(site["url"]))
    return results


def run_due_checks():
    """Check only websites whose individual monitoring interval has elapsed."""
    now = datetime.now().astimezone()

    with connect_db() as conn:
        sites = conn.execute("""
            SELECT s.id, s.url, s.interval_seconds, MAX(c.checked_at) AS last_checked
            FROM monitored_sites s
            LEFT JOIN checks c ON c.url = s.url
            WHERE s.enabled = 1
            GROUP BY s.id, s.url, s.interval_seconds
        """).fetchall()

    for site in sites:
        due = True
        if site["last_checked"]:
            try:
                last = datetime.fromisoformat(site["last_checked"])
                due = (now - last).total_seconds() >= site["interval_seconds"]
            except ValueError:
                due = True

        if due:
            try:
                result = check_site(site["url"])
                print(
                    f"[monitor] {result['url']} | "
                    f"{'UP' if result['is_up'] else 'DOWN'} | "
                    f"{result['response_time_ms']} ms"
                )
            except Exception as exc:
                print(f"[monitor] Error checking {site['url']}: {exc}")


def monitor_loop():
    print("[monitor] Background monitoring started.")
    while True:
        try:
            run_due_checks()
        except Exception as exc:
            print("[monitor] Monitoring loop error:", exc)
        time.sleep(POLL_SECONDS)


def start_monitor_thread():
    """Start one scheduler thread in the web process."""
    global _monitor_thread
    with _monitor_lock:
        if _monitor_thread is None or not _monitor_thread.is_alive():
            _monitor_thread = threading.Thread(
                target=monitor_loop,
                name="website-monitor",
                daemon=True
            )
            _monitor_thread.start()


# ============================================================
# ANALYTICS
# ============================================================

def get_latest_status():
    with connect_db() as conn:
        rows = conn.execute("""
            SELECT
                s.id AS site_id,
                s.url,
                s.interval_seconds,
                c.checked_at,
                c.status_code,
                c.response_time_ms,
                c.is_up,
                c.error
            FROM monitored_sites s
            LEFT JOIN checks c
                ON c.id = (
                    SELECT MAX(c2.id)
                    FROM checks c2
                    WHERE c2.url = s.url
                )
            WHERE s.enabled = 1
            ORDER BY s.url
        """).fetchall()
    return [dict(row) for row in rows]


def get_summary():
    with connect_db() as conn:
        active_filter = """
            url IN (SELECT url FROM monitored_sites WHERE enabled = 1)
        """

        totals = conn.execute(f"""
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN is_up = 1 THEN 1 ELSE 0 END), 0) AS successful,
                COALESCE(SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END), 0) AS failures,
                COALESCE(ROUND(AVG(response_time_ms), 2), 0) AS avg_response
            FROM checks
            WHERE {active_filter}
        """).fetchone()

        per_site = conn.execute(f"""
            SELECT
                url,
                COUNT(*) AS checks,
                ROUND(AVG(response_time_ms), 2) AS avg_ms,
                ROUND(100.0 * SUM(is_up) / COUNT(*), 2) AS uptime,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END) AS failures
            FROM checks
            WHERE {active_filter}
            GROUP BY url
            ORDER BY avg_ms DESC
        """).fetchall()

        hourly = conn.execute(f"""
            SELECT
                substr(checked_at, 12, 2) AS hour,
                COUNT(*) AS checks,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END) AS failures
            FROM checks
            WHERE {active_filter}
            GROUP BY hour
            ORDER BY hour
        """).fetchall()

        daily = conn.execute(f"""
            SELECT
                substr(checked_at, 1, 10) AS day,
                COUNT(*) AS checks,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END) AS failures,
                ROUND(AVG(response_time_ms), 2) AS avg_response,
                ROUND(100.0 * SUM(is_up) / COUNT(*), 2) AS uptime
            FROM checks
            WHERE {active_filter}
              AND datetime(checked_at) >= datetime('now', '-7 days')
            GROUP BY substr(checked_at, 1, 10)
            ORDER BY day
        """).fetchall()

        weekly_sites = conn.execute(f"""
            SELECT
                url,
                COUNT(*) AS checks,
                ROUND(AVG(response_time_ms), 2) AS avg_response,
                ROUND(100.0 * SUM(is_up) / COUNT(*), 2) AS uptime,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END) AS failures
            FROM checks
            WHERE {active_filter}
              AND datetime(checked_at) >= datetime('now', '-7 days')
            GROUP BY url
            ORDER BY avg_response DESC
        """).fetchall()

        recent_failures = conn.execute(f"""
            SELECT url, checked_at, status_code, response_time_ms, error
            FROM checks
            WHERE {active_filter} AND is_up = 0
            ORDER BY id DESC
            LIMIT 10
        """).fetchall()

        week = conn.execute(f"""
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN is_up = 1 THEN 1 ELSE 0 END), 0) AS successful,
                COALESCE(SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END), 0) AS failures,
                COALESCE(ROUND(AVG(response_time_ms), 2), 0) AS avg_response
            FROM checks
            WHERE {active_filter}
              AND datetime(checked_at) >= datetime('now', '-7 days')
        """).fetchone()

        active_count = conn.execute("""
            SELECT COUNT(*) FROM monitored_sites WHERE enabled = 1
        """).fetchone()[0]

    return {
        "total": totals["total"] or 0,
        "successful": totals["successful"] or 0,
        "failures": totals["failures"] or 0,
        "avg_response": totals["avg_response"] or 0,
        "active_sites": active_count,
        "per_site": [dict(r) for r in per_site],
        "hourly": [dict(r) for r in hourly],
        "daily": [dict(r) for r in daily],
        "weekly_sites": [dict(r) for r in weekly_sites],
        "recent_failures": [dict(r) for r in recent_failures],
        "week_total": week["total"] or 0,
        "week_successful": week["successful"] or 0,
        "week_failures": week["failures"] or 0,
        "week_avg": week["avg_response"] or 0
    }


# ============================================================
# DASHBOARD UI
# ============================================================

HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Website Uptime & Performance Monitor</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f3f6fb;color:#172033;font-family:Arial,sans-serif}
header{background:#142b4a;color:white;padding:25px 5%}
header h1{margin:0 0 8px}
header p{color:#cbd8e8;margin-bottom:0}
main{max-width:1300px;margin:25px auto;padding:0 18px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:15px}
.card,.panel{background:white;padding:20px;border-radius:13px;margin-bottom:16px;box-shadow:0 3px 14px #13294b0c}
.metric{font-size:28px;font-weight:bold;margin-top:8px}
.muted{color:#68758a;font-size:13px}
.up{color:#11834b;font-weight:bold}
.down{color:#c0392b;font-weight:bold}
.grid{display:grid;grid-template-columns:1.3fr 1fr;gap:16px}
h2{font-size:19px;margin-top:0}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:11px 8px;text-align:left;border-bottom:1px solid #edf0f5;overflow-wrap:anywhere}
th{color:#68758a}
.table-wrap{overflow-x:auto}
.actions{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:20px}
button,.btn{background:#1769aa;color:white;border:0;padding:12px 16px;border-radius:8px;text-decoration:none;cursor:pointer;font-weight:bold;display:inline-block}
button:disabled{opacity:.6;cursor:wait}
input,select{padding:12px;border:1px solid #ccd5e1;border-radius:8px;font-size:14px;min-width:0}
.add-form{display:grid;grid-template-columns:minmax(200px,1fr) 180px auto;gap:10px}
.notice{padding:12px 15px;border-radius:8px;margin-bottom:15px;background:#e7f4ff;color:#174a72}
.notice.error{background:#fdecec;color:#9d2525}
.small-btn{padding:7px 10px;background:#c0392b;font-size:12px}
.status-pill{display:inline-block;padding:5px 9px;border-radius:20px;background:#e4f7ec;color:#11743e;font-weight:bold}
.status-pill.bad{background:#fdeaea;color:#b52c2c}
.status-pill.wait{background:#fff4d6;color:#8a6200}
.empty{text-align:center;color:#68758a;padding:25px}
@media(max-width:760px){.grid{grid-template-columns:1fr}.add-form{grid-template-columns:1fr}}
</style>
</head>
<body>
<header>
<h1>Website Uptime & Performance Monitor</h1>
<p>Monitor any public website • Automatic HTTP checks • Response time • Downtime analytics</p>
</header>
<main>
{% with messages = get_flashed_messages(with_categories=true) %}
{% for category, message in messages %}
<div class="notice {{ 'error' if category == 'error' else '' }}">{{ message }}</div>
{% endfor %}
{% endwith %}

<div class="panel">
<h2>Add a website to monitor</h2>
<form class="add-form" method="POST" action="/sites">
<input type="text" name="url" placeholder="https://example.com" required>
<select name="interval_seconds" aria-label="Monitoring interval">
<option value="30">Every 30 seconds</option>
<option value="60" selected>Every 1 minute</option>
<option value="300">Every 5 minutes</option>
<option value="600">Every 10 minutes</option>
<option value="1800">Every 30 minutes</option>
<option value="3600">Every 1 hour</option>
</select>
<button type="submit">+ Add website</button>
</form>
<p class="muted">Enter a public HTTP/HTTPS website. Up to 100 websites can be monitored.</p>
</div>

<div class="actions">
<button id="runButton" onclick="runChecks()">Run checks now</button>
<a class="btn" href="/report.csv">Download CSV report</a>
<a class="btn" href="/api/summary">View JSON data</a>
<a class="btn" href="/api/sites">View monitored sites JSON</a>
</div>

<div class="cards">
<div class="card"><div class="muted">Websites monitored</div><div class="metric">{{ s.active_sites }}</div></div>
<div class="card"><div class="muted">Total checks recorded</div><div class="metric">{{ s.total }}</div></div>
<div class="card"><div class="muted">Reachable checks</div><div class="metric up">{{ s.successful }}</div></div>
<div class="card"><div class="muted">Failures / downtime</div><div class="metric down">{{ s.failures }}</div></div>
<div class="card"><div class="muted">Average response time</div><div class="metric">{{ s.avg_response }} ms</div></div>
</div>

<div class="panel">
<h2>Your monitored websites</h2>
<div class="table-wrap">
<table>
<thead><tr><th>Website</th><th>Current status</th><th>HTTP</th><th>Response</th><th>Check interval</th><th>Last checked</th><th>Action</th></tr></thead>
<tbody>
{% for site in sites %}
<tr>
<td>{{ site.url }}</td>
<td>
{% if site.is_up is none %}<span class="status-pill wait">Pending first check</span>
{% elif site.is_up %}<span class="status-pill">ONLINE</span>
{% else %}<span class="status-pill bad">DOWN</span>{% endif %}
</td>
<td>{{ site.status_code if site.status_code is not none else '—' }}</td>
<td>{{ site.response_time_ms if site.response_time_ms is not none else '—' }}{% if site.response_time_ms is not none %} ms{% endif %}</td>
<td>{{ site.interval_seconds }} sec</td>
<td>{{ site.last_checked or 'Waiting for first check' }}</td>
<td>
<form method="POST" action="/sites/{{ site.id }}/delete" onsubmit="return confirm('Remove this website from monitoring? Historical records will be retained.');">
<button class="small-btn" type="submit">Remove</button>
</form>
</td>
</tr>
{% else %}
<tr><td colspan="7" class="empty">No websites added yet. Enter a URL above to start monitoring.</td></tr>
{% endfor %}
</tbody>
</table>
</div>
</div>

<div class="grid">
<div class="panel"><h2>Average response time by website (ms)</h2><canvas id="siteChart"></canvas></div>
<div class="panel"><h2>Failures by hour of day</h2><canvas id="hourChart"></canvas></div>
</div>

<h2>Seven-day monitoring analytics</h2>
<div class="cards">
<div class="card"><div class="muted">Checks in last 7 days</div><div class="metric">{{ s.week_total }}</div></div>
<div class="card"><div class="muted">Reachable checks (7 days)</div><div class="metric up">{{ s.week_successful }}</div></div>
<div class="card"><div class="muted">Failures (7 days)</div><div class="metric down">{{ s.week_failures }}</div></div>
<div class="card"><div class="muted">Average response (7 days)</div><div class="metric">{{ s.week_avg }} ms</div></div>
</div>

<div class="panel">
<h2>Daily performance – last 7 days</h2>
<canvas id="dailyChart"></canvas>
<div class="table-wrap"><table>
<thead><tr><th>Date</th><th>Checks</th><th>Failures</th><th>Average response (ms)</th><th>Uptime</th></tr></thead>
<tbody>
{% for r in s.daily %}
<tr><td>{{ r.day }}</td><td>{{ r.checks }}</td><td>{{ r.failures }}</td><td>{{ r.avg_response }}</td><td>{{ r.uptime }}%</td></tr>
{% else %}<tr><td colspan="5" class="empty">No monitoring records in the last seven days yet.</td></tr>{% endfor %}
</tbody></table></div>
</div>

<div class="panel">
<h2>Website performance – last 7 days</h2>
<div class="table-wrap"><table>
<thead><tr><th>Website</th><th>Checks</th><th>Average (ms)</th><th>Uptime</th><th>Failures</th></tr></thead>
<tbody>
{% for r in s.weekly_sites %}
<tr><td>{{ r.url }}</td><td>{{ r.checks }}</td><td>{{ r.avg_response }}</td><td>{{ r.uptime }}%</td><td>{{ r.failures }}</td></tr>
{% else %}<tr><td colspan="5" class="empty">No weekly records yet.</td></tr>{% endfor %}
</tbody></table></div>
</div>

<div class="panel">
<h2>Recent failed checks</h2>
<div class="table-wrap"><table>
<thead><tr><th>Website</th><th>Time</th><th>HTTP</th><th>Response</th><th>Error</th></tr></thead>
<tbody>
{% for r in s.recent_failures %}
<tr><td>{{ r.url }}</td><td>{{ r.checked_at }}</td><td>{{ r.status_code if r.status_code is not none else '—' }}</td><td>{{ r.response_time_ms }} ms</td><td>{{ r.error or '—' }}</td></tr>
{% else %}<tr><td colspan="5" class="empty">No failed checks recorded.</td></tr>{% endfor %}
</tbody></table></div>
</div>

<p class="muted">Automatic monitoring checks each website according to its selected interval. Historical check records are stored in SQLite.</p>
</main>

<script>
const sites = {{ s.per_site | tojson }};
const hours = {{ s.hourly | tojson }};
const daily = {{ s.daily | tojson }};

new Chart(document.getElementById("siteChart"), {
  type: "bar",
  data: {
    labels: sites.map(x => x.url.replace(/^https?:\/\//, "")),
    datasets: [{label:"Average response time (ms)",data:sites.map(x=>x.avg_ms)}]
  },
  options:{indexAxis:"y",responsive:true,plugins:{legend:{display:false}}}
});

new Chart(document.getElementById("hourChart"), {
  type:"bar",
  data:{labels:hours.map(x=>x.hour+":00"),datasets:[{label:"Failures",data:hours.map(x=>x.failures)}]},
  options:{responsive:true,scales:{y:{beginAtZero:true,ticks:{precision:0}}}}
});

new Chart(document.getElementById("dailyChart"), {
  type:"line",
  data:{
    labels:daily.map(x=>x.day),
    datasets:[
      {label:"Average response time (ms)",data:daily.map(x=>x.avg_response),yAxisID:"y"},
      {label:"Failures",data:daily.map(x=>x.failures),yAxisID:"y1"}
    ]
  },
  options:{responsive:true,scales:{
    y:{beginAtZero:true,title:{display:true,text:"Response time (ms)"}},
    y1:{beginAtZero:true,position:"right",grid:{drawOnChartArea:false},title:{display:true,text:"Failures"}}
  }}
});

async function runChecks(){
  const button=document.getElementById("runButton");
  button.disabled=true;
  button.textContent="Checking websites...";
  try{
    const response=await fetch("/run-checks",{method:"POST"});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || "Monitoring failed");
    location.reload();
  }catch(error){
    alert(error.message || "Monitoring failed. Check the server logs.");
    button.disabled=false;
    button.textContent="Run checks now";
  }
}
</script>
</body>
</html>
"""


# ============================================================
# FLASK ROUTES
# ============================================================

@app.route("/")
def dashboard():
    return render_template_string(
        HTML,
        s=get_summary(),
        latest=get_latest_status(),
        sites=get_sites()
    )


@app.route("/sites", methods=["POST"])
def create_site():
    try:
        url = add_site(
            request.form.get("url"),
            request.form.get("interval_seconds", DEFAULT_INTERVAL)
        )
        flash(f"Added {url}. Its first automatic check will run shortly.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    except sqlite3.IntegrityError:
        flash("This website is already registered.", "error")
    return redirect(url_for("dashboard"))


@app.route("/sites/<int:site_id>/delete", methods=["POST"])
def delete_site(site_id):
    remove_site(site_id)
    flash("Website removed from monitoring. Historical records were retained.", "success")
    return redirect(url_for("dashboard"))


@app.route("/run-checks", methods=["POST"])
def trigger_checks():
    try:
        results = run_cycle()
        return jsonify({
            "message": "Checks completed",
            "count": len(results),
            "results": results
        })
    except Exception as exc:
        app.logger.exception("Manual monitoring cycle failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/summary")
def api_summary():
    return jsonify(get_summary())


@app.route("/api/sites")
def api_sites():
    return jsonify(get_sites())


@app.route("/report.csv")
def download_report():
    data = get_summary()
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Website", "Total Checks", "Average Response (ms)",
        "Uptime (%)", "Failures"
    ])
    for row in data["per_site"]:
        writer.writerow([
            row["url"], row["checks"], row["avg_ms"],
            row["uptime"], row["failures"]
        ])

    writer.writerow([])
    writer.writerow(["SEVEN-DAY DAILY PERFORMANCE"])
    writer.writerow(["Date", "Checks", "Failures", "Average Response (ms)", "Uptime (%)"])
    for row in data["daily"]:
        writer.writerow([
            row["day"], row["checks"], row["failures"],
            row["avg_response"], row["uptime"]
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=website_monitor_report.csv"}
    )


@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "website-uptime-monitor"})


# ============================================================
# STARTUP
# ============================================================

init_db()

# Gunicorn imports app.py, so start the scheduler at module import.
# Configure Render with one Gunicorn worker to avoid duplicate schedulers.
start_monitor_thread()

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=False,
        use_reloader=False
    )
