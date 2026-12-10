import os
import re
import time
import socket
import ipaddress
import sqlite3
import threading
from datetime import datetime
from urllib.parse import urlparse

import requests
from flask import Flask, Response, jsonify, redirect, render_template_string, request, url_for, flash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "monitor.db")
CHECK_INTERVAL = 60
TIMEOUT = 12

DEFAULT_SITES = [
    "https://www.google.com", "https://www.youtube.com",
    "https://www.wikipedia.org", "https://www.github.com",
    "https://www.microsoft.com", "https://www.amazon.in",
    "https://www.apple.com", "https://www.python.org",
    "https://www.reddit.com", "https://stackoverflow.com",
    "https://www.bing.com", "https://www.cloudflare.com",
    "https://www.linkedin.com", "https://www.instagram.com",
    "https://www.netflix.com"
]

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "demo-secret-change-before-deployment")


def connect_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def valid_public_url(raw_url):
    raw_url = (raw_url or "").strip()
    if not raw_url:
        return None, "Please enter a website URL."
    if not re.match(r"^https?://", raw_url, re.I):
        raw_url = "https://" + raw_url
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None, "Enter a valid http or https URL."
    if parsed.username or parsed.password:
        return None, "URLs containing credentials are not allowed."
    try:
        addresses = socket.getaddrinfo(parsed.hostname, None)
        for item in addresses:
            ip = ipaddress.ip_address(item[4][0])
            if not ip.is_global:
                return None, "Only publicly accessible websites are allowed."
    except (socket.gaierror, ValueError):
        return None, "The website domain could not be resolved."
    return raw_url, None


def init_db():
    with connect_db() as conn:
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
            CREATE TABLE IF NOT EXISTS monitored_sites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL DEFAULT 'custom',
                added_at TEXT NOT NULL
            )
        """)

        # Migrate an older monitored_sites table without deleting its data.
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(monitored_sites)").fetchall()
        }
        if "source" not in columns:
            conn.execute(
                "ALTER TABLE monitored_sites ADD COLUMN source TEXT NOT NULL DEFAULT 'custom'"
            )
        if "added_at" not in columns:
            conn.execute(
                "ALTER TABLE monitored_sites ADD COLUMN added_at TEXT NOT NULL DEFAULT ''"
            )

        now = datetime.now().astimezone().isoformat(timespec="seconds")
        # Some older project databases have a required created_at column.
        # Detect legacy columns and populate them instead of deleting the database.
        columns_info = conn.execute("PRAGMA table_info(monitored_sites)").fetchall()
        column_names = {row["name"] for row in columns_info}

        conn.execute(
            "UPDATE monitored_sites SET added_at = ? WHERE added_at IS NULL OR added_at = ''",
            (now,)
        )
        if "created_at" in column_names:
            conn.execute(
                "UPDATE monitored_sites SET created_at = ? WHERE created_at IS NULL OR created_at = ''",
                (now,)
            )

        # Seed defaults while satisfying every known legacy timestamp column.
        # Existing monitoring history and custom URLs are preserved.
        for site in DEFAULT_SITES:
            existing = conn.execute(
                "SELECT id FROM monitored_sites WHERE url = ? LIMIT 1", (site,)
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE monitored_sites SET source = 'predefined' WHERE url = ?", (site,)
                )
                continue

            insert_columns = ["url", "source", "added_at"]
            insert_values = [site, "predefined", now]
            if "created_at" in column_names:
                insert_columns.append("created_at")
                insert_values.append(now)

            placeholders = ", ".join(["?"] * len(insert_columns))
            column_sql = ", ".join(insert_columns)
            conn.execute(
                f"INSERT INTO monitored_sites ({column_sql}) VALUES ({placeholders})",
                insert_values
            )


def check_site(url):
    started = time.perf_counter()
    status_code, error, is_up = None, None, 0
    try:
        response = requests.get(
            url, timeout=TIMEOUT, allow_redirects=True,
            headers={"User-Agent": "Website-Uptime-Monitor/1.0"}
        )
        status_code = response.status_code
        is_up = 1 if status_code < 500 else 0
        if status_code >= 400:
            error = f"HTTP {status_code}"
    except requests.RequestException as exc:
        error = str(exc)[:250]
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    checked_at = datetime.now().astimezone().isoformat(timespec="seconds")
    with connect_db() as conn:
        conn.execute("""
            INSERT INTO checks(url, checked_at, status_code, response_time_ms, is_up, error)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (url, checked_at, status_code, elapsed, is_up, error))
    return {
        "url": url, "status_code": status_code,
        "response_time_ms": elapsed, "is_up": bool(is_up),
        "error": error, "checked_at": checked_at
    }


def get_monitored_sites():
    with connect_db() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM monitored_sites ORDER BY source, url"
        ).fetchall()]


def run_cycle():
    results = []
    for site in get_monitored_sites():
        results.append(check_site(site["url"]))
    return results


def get_latest_status():
    with connect_db() as conn:
        rows = conn.execute("""
            SELECT c.* FROM checks c
            JOIN (SELECT url, MAX(id) AS max_id FROM checks GROUP BY url) x
            ON c.id = x.max_id ORDER BY c.url
        """).fetchall()
    return [dict(r) for r in rows]


def get_latest_for_url(url):
    with connect_db() as conn:
        row = conn.execute(
            "SELECT * FROM checks WHERE url = ? ORDER BY id DESC LIMIT 1", (url,)
        ).fetchone()
    return dict(row) if row else None


def get_summary():
    with connect_db() as conn:
        totals = conn.execute("""
            SELECT COUNT(*) total,
            SUM(CASE WHEN is_up=1 THEN 1 ELSE 0 END) successful,
            SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures,
            ROUND(AVG(response_time_ms),2) avg_response FROM checks
        """).fetchone()
        per_site = conn.execute("""
            SELECT url, COUNT(*) checks, ROUND(AVG(response_time_ms),2) avg_ms,
            ROUND(100.0*SUM(is_up)/COUNT(*),2) uptime,
            SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures
            FROM checks GROUP BY url ORDER BY avg_ms DESC
        """).fetchall()
        hourly = conn.execute("""
            SELECT substr(checked_at,12,2) hour, COUNT(*) checks,
            SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures
            FROM checks GROUP BY hour ORDER BY hour
        """).fetchall()
        weekly = conn.execute("""
            SELECT COUNT(*) total,
            SUM(CASE WHEN is_up=1 THEN 1 ELSE 0 END) successful,
            SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures,
            ROUND(AVG(response_time_ms),2) avg_response
            FROM checks WHERE datetime(checked_at)>=datetime('now','-7 days')
        """).fetchone()
        daily = conn.execute("""
            SELECT substr(checked_at,1,10) day, COUNT(*) checks,
            SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures,
            ROUND(AVG(response_time_ms),2) avg_response,
            ROUND(100.0*SUM(is_up)/COUNT(*),2) uptime
            FROM checks WHERE datetime(checked_at)>=datetime('now','-7 days')
            GROUP BY substr(checked_at,1,10) ORDER BY day
        """).fetchall()
        weekly_sites = conn.execute("""
            SELECT url, COUNT(*) checks, ROUND(AVG(response_time_ms),2) avg_response,
            ROUND(100.0*SUM(is_up)/COUNT(*),2) uptime,
            SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures
            FROM checks WHERE datetime(checked_at)>=datetime('now','-7 days')
            GROUP BY url ORDER BY avg_response DESC
        """).fetchall()
        recent_failures = conn.execute("""
            SELECT url,checked_at,status_code,response_time_ms,error
            FROM checks WHERE is_up=0 ORDER BY id DESC LIMIT 10
        """).fetchall()
    latest = get_latest_status()
    monitored = get_monitored_sites()
    latest_by_url = {row["url"]: row for row in latest}
    monitored_latest = [latest_by_url[row["url"]] for row in monitored if row["url"] in latest_by_url]
    current_up = sum(1 for row in monitored_latest if row["is_up"])
    current_down = sum(1 for row in monitored_latest if not row["is_up"])
    overall_uptime = round(100.0 * (totals["successful"] or 0) / totals["total"], 2) if totals["total"] else 0
    return {
        "total": totals["total"] or 0, "successful": totals["successful"] or 0,
        "failures": totals["failures"] or 0, "avg_response": totals["avg_response"] or 0,
        "overall_uptime": overall_uptime, "current_up": current_up,
        "current_down": current_down, "not_checked": max(0, len(monitored) - len(monitored_latest)),
        "per_site": [dict(x) for x in per_site], "hourly": [dict(x) for x in hourly],
        "week_total": weekly["total"] or 0, "week_successful": weekly["successful"] or 0,
        "week_failures": weekly["failures"] or 0, "week_avg": weekly["avg_response"] or 0,
        "daily": [dict(x) for x in daily], "weekly_sites": [dict(x) for x in weekly_sites],
        "recent_failures": [dict(x) for x in recent_failures]
    }


HTML = r"""
<!doctype html><html><head><title>Website Uptime Monitoring | Nandish</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fb;color:#172033;font-family:Arial,sans-serif}
header{background:#142b4a;color:white;padding:25px 5%}header h1{margin:0 0 8px}
header p{color:#cbd8e8;margin:0}main{max-width:1300px;margin:25px auto;padding:0 18px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:15px}
.card,.panel{background:white;padding:20px;border-radius:13px;margin-bottom:16px;box-shadow:0 3px 14px #13294b0c}
.metric{font-size:27px;font-weight:bold;margin-top:8px}.muted{color:#68758a;font-size:13px}
.up{color:#11834b;font-weight:bold}.down{color:#c0392b;font-weight:bold}
.grid{display:grid;grid-template-columns:1.3fr 1fr;gap:16px}h2{font-size:19px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:11px 8px;text-align:left;border-bottom:1px solid #edf0f5;overflow-wrap:anywhere}
th{color:#68758a}.table-wrap{overflow-x:auto}.actions{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}
button,.btn{background:#1769aa;color:white;border:0;padding:12px 16px;border-radius:8px;text-decoration:none;cursor:pointer;font-weight:bold}
input{padding:13px;border:1px solid #ccd5e2;border-radius:8px;width:min(100%,600px);font-size:15px}
.formrow{display:flex;gap:10px;flex-wrap:wrap}.result{padding:14px;border-radius:9px;background:#f3f6fb;margin-top:14px}
.flash{padding:12px;background:#fff2d8;border-radius:8px;margin-bottom:12px}
small{color:#68758a}@media(max-width:760px){.grid{grid-template-columns:1fr}}
</style></head><body>
<header><h1>Website Uptime &amp; Performance Monitor</h1>
<p>Developed by Nandish · Predefined monitoring · Live URL check · Performance analytics</p></header>
<main>
{% with messages = get_flashed_messages() %}{% for message in messages %}<div class="flash">{{message}}</div>{% endfor %}{% endwith %}
<div class="actions"><button id="runButton" onclick="runChecks()">Run all monitoring checks now</button>
<a class="btn" href="/report.csv">Download CSV report</a><a class="btn" href="/api/summary">View JSON data</a></div>
<section class="panel"><h2>Live Website Checker</h2>
<p class="muted">Enter a website URL to test it immediately. Example: https://example.com</p>
<form method="post" action="/live-check" class="formrow"><input name="url" type="text" placeholder="https://www.example.com" required value="{{last_url or ''}}">
<button type="submit">Check website now</button></form>
{% if live_result %}<div class="result"><b>{{live_result.url}}</b><p class="{{'up' if live_result.is_up else 'down'}}">{{'UP — Website responded' if live_result.is_up else 'DOWN — Website unavailable'}}</p>
HTTP status: <b>{{live_result.status_code if live_result.status_code is not none else 'No response'}}</b> &nbsp;|&nbsp;
Response time: <b>{{live_result.response_time_ms}} ms</b><br><small>Checked: {{live_result.checked_at}} · {{live_result.error or 'No error reported'}}</small>
<form method="post" action="/add-site" style="margin-top:12px"><input type="hidden" name="url" value="{{live_result.url}}"><button type="submit">Add to continuous monitoring</button></form></div>{% endif %}
</section>
<div class="cards">
<div class="card"><div class="muted">Total websites monitored</div><div class="metric">{{sites|length}}</div></div>
<div class="card"><div class="muted">Currently UP</div><div class="metric up">{{s.current_up}}</div></div>
<div class="card"><div class="muted">Currently DOWN</div><div class="metric down">{{s.current_down}}</div></div>
<div class="card"><div class="muted">Overall recorded uptime</div><div class="metric">{{s.overall_uptime}}%</div></div>
</div>
<div class="cards">
<div class="card"><div class="muted">Predefined websites</div><div class="metric">{{predefined_count}}</div></div>
<div class="card"><div class="muted">Custom websites</div><div class="metric">{{custom_count}}</div></div>
<div class="card"><div class="muted">Total checks recorded</div><div class="metric">{{s.total}}</div></div>
<div class="card"><div class="muted">Average response time</div><div class="metric">{{s.avg_response}} ms</div></div>
</div>
<div class="cards">
<div class="card"><div class="muted">Successful checks</div><div class="metric up">{{s.successful}}</div></div>
<div class="card"><div class="muted">Failed checks</div><div class="metric down">{{s.failures}}</div></div>
<div class="card"><div class="muted">Checks in last 7 days</div><div class="metric">{{s.week_total}}</div></div>
<div class="card"><div class="muted">Not checked yet</div><div class="metric">{{s.not_checked}}</div></div>
</div>
<div class="grid"><div class="panel"><h2>Average response time by website (ms)</h2><canvas id="siteChart"></canvas></div>
<div class="panel"><h2>Failures by hour</h2><canvas id="hourChart"></canvas></div></div>
<div class="panel"><h2>Websites in continuous monitoring</h2><div class="table-wrap"><table><thead><tr><th>Website</th><th>Type</th><th>Latest status</th><th>Action</th></tr></thead><tbody>
{% for site in sites %}<tr><td>{{site.url}}</td><td>{{site.source|title}}</td><td>{% set st = latest_map.get(site.url) %}{% if st %}<span class="{{'up' if st.is_up else 'down'}}">{{'UP' if st.is_up else 'DOWN'}}</span>{% else %}Waiting for first check{% endif %}</td>
<td>{% if site.source == 'custom' %}<form method="post" action="/remove-site"><input type="hidden" name="url" value="{{site.url}}"><button type="submit">Remove</button></form>{% else %}Default{% endif %}</td></tr>{% endfor %}
</tbody></table></div></div>
<div class="panel"><h2>Seven-Day Monitoring Analytics</h2>
<div class="cards"><div class="card"><div class="muted">Reachable checks</div><div class="metric up">{{s.week_successful}}</div></div><div class="card"><div class="muted">Failures</div><div class="metric down">{{s.week_failures}}</div></div><div class="card"><div class="muted">Average response</div><div class="metric">{{s.week_avg}} ms</div></div></div>
<h3>Daily performance – last 7 days</h3><canvas id="dailyChart"></canvas>
<div class="table-wrap"><table><tr><th>Date</th><th>Checks</th><th>Failures</th><th>Avg response</th><th>Uptime</th></tr>
{% for r in s.daily %}<tr><td>{{r.day}}</td><td>{{r.checks}}</td><td>{{r.failures}}</td><td>{{r.avg_response}} ms</td><td>{{r.uptime}}%</td></tr>{% else %}<tr><td colspan="5">No weekly records yet.</td></tr>{% endfor %}</table></div></div>
<div class="panel"><h2>Latest Website Status</h2><div class="table-wrap"><table><tr><th>Website</th><th>Status</th><th>HTTP</th><th>Response</th><th>Last checked</th><th>Details</th></tr>
{% for r in latest %}<tr><td>{{r.url}}</td><td class="{{'up' if r.is_up else 'down'}}">{{'UP' if r.is_up else 'DOWN'}}</td><td>{{r.status_code if r.status_code is not none else '—'}}</td><td>{{r.response_time_ms}} ms</td><td>{{r.checked_at}}</td><td>{{r.error or '—'}}</td></tr>{% else %}<tr><td colspan="6">Click Run all monitoring checks now to collect initial data.</td></tr>{% endfor %}</table></div></div>
<div class="panel"><h2>Overall Performance Summary by Website</h2><div class="table-wrap"><table><tr><th>Website</th><th>Checks</th><th>Average (ms)</th><th>Uptime</th><th>Failures</th></tr>
{% for r in s.per_site %}<tr><td>{{r.url}}</td><td>{{r.checks}}</td><td>{{r.avg_ms}}</td><td>{{r.uptime}}%</td><td>{{r.failures}}</td></tr>{% else %}<tr><td colspan="5">No records yet.</td></tr>{% endfor %}</table></div></div>
<div class="panel"><h2>Recent Failed Checks</h2><div class="table-wrap"><table><tr><th>Website</th><th>Time</th><th>HTTP</th><th>Response</th><th>Error</th></tr>
{% for r in s.recent_failures %}<tr><td>{{r.url}}</td><td>{{r.checked_at}}</td><td>{{r.status_code if r.status_code is not none else '—'}}</td><td>{{r.response_time_ms}} ms</td><td>{{r.error or '—'}}</td></tr>{% else %}<tr><td colspan="5">No failed checks recorded.</td></tr>{% endfor %}</table></div></div>
<p class="muted">Automatic monitoring interval: {{interval}} seconds. Data is stored in SQLite (monitor.db). Live checks are recorded in the same history.</p>
</main>
<script>
const sites={{s.per_site|tojson}}, hours={{s.hourly|tojson}}, daily={{s.daily|tojson}};
new Chart(document.getElementById("siteChart"),{type:"bar",data:{labels:sites.map(x=>x.url.replace("https://","")),datasets:[{label:"Average response time (ms)",data:sites.map(x=>x.avg_ms)}]},options:{indexAxis:"y",responsive:true,plugins:{legend:{display:false}}}});
new Chart(document.getElementById("hourChart"),{type:"bar",data:{labels:hours.map(x=>x.hour+":00"),datasets:[{label:"Failures",data:hours.map(x=>x.failures)}]},options:{responsive:true,scales:{y:{beginAtZero:true,ticks:{precision:0}}}}});
new Chart(document.getElementById("dailyChart"),{type:"line",data:{labels:daily.map(x=>x.day),datasets:[{label:"Average response (ms)",data:daily.map(x=>x.avg_response)},{label:"Failures",data:daily.map(x=>x.failures)}]},options:{responsive:true}});
async function runChecks(){const b=document.getElementById("runButton");b.disabled=true;b.textContent="Checking websites...";try{const r=await fetch("/run-checks",{method:"POST"});if(!r.ok)throw new Error();location.reload()}catch(e){alert("Check failed. See terminal.");b.disabled=false;b.textContent="Run all monitoring checks now"}}
</script></body></html>
"""


@app.route("/")
def dashboard():
    sites = get_monitored_sites()
    monitored_urls = {site["url"] for site in sites}
    latest = [row for row in get_latest_status() if row["url"] in monitored_urls]
    latest_map = {r["url"]: r for r in latest}
    last_url = request.args.get("url", "")
    # Read the result from SQLite so it survives redirects and server reloads.
    live_result = get_latest_for_url(last_url) if last_url else None
    if live_result:
        live_result["is_up"] = bool(live_result["is_up"])
    return render_template_string(
        HTML, s=get_summary(), latest=latest, sites=sites, latest_map=latest_map,
        interval=CHECK_INTERVAL, predefined_count=sum(x["source"] == "predefined" for x in sites),
        custom_count=sum(x["source"] == "custom" for x in sites),
        live_result=live_result, last_url=last_url
    )


@app.route("/live-check", methods=["POST"])
def live_check():
    url, error = valid_public_url(request.form.get("url"))
    if error:
        flash(error)
        return redirect(url_for("dashboard"))
    result = check_site(url)
    return redirect(url_for("dashboard", url=url))


@app.route("/add-site", methods=["POST"])
def add_site():
    url, error = valid_public_url(request.form.get("url"))
    if error:
        flash(error)
        return redirect(url_for("dashboard"))
    with connect_db() as conn:
        existing = conn.execute(
            "SELECT id FROM monitored_sites WHERE url = ? LIMIT 1", (url,)
        ).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO monitored_sites(url,source,added_at) VALUES (?, 'custom', ?)",
                (url, datetime.now().astimezone().isoformat(timespec="seconds"))
            )
            flash("Website added to continuous monitoring.")
        else:
            flash("This website is already in your monitoring list.")
    return redirect(url_for("dashboard"))


@app.route("/remove-site", methods=["POST"])
def remove_site():
    url = request.form.get("url", "")
    with connect_db() as conn:
        conn.execute("DELETE FROM monitored_sites WHERE url=? AND source='custom'", (url,))
    flash("Custom website removed from continuous monitoring. Existing history is retained.")
    return redirect(url_for("dashboard"))


@app.route("/run-checks", methods=["POST"])
def run_checks():
    results = run_cycle()
    return jsonify({"checked": len(results), "results": results})


@app.route("/api/summary")
def api_summary():
    return jsonify({"summary": get_summary(), "latest_status": get_latest_status(),
                    "monitored_sites": get_monitored_sites()})


@app.route("/report.csv")
def report_csv():
    import csv
    import io
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["URL", "Checked At", "HTTP Status", "Response Time (ms)", "UP", "Error"])
    with connect_db() as conn:
        rows = conn.execute("SELECT url,checked_at,status_code,response_time_ms,is_up,error FROM checks ORDER BY id DESC").fetchall()
    for row in rows:
        writer.writerow([row["url"], row["checked_at"], row["status_code"],
                         row["response_time_ms"], "UP" if row["is_up"] else "DOWN", row["error"]])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=website_uptime_report.csv"})


def monitor_loop():
    while True:
        try:
            run_cycle()
        except Exception as exc:
            print("Monitoring cycle error:", exc)
        time.sleep(CHECK_INTERVAL)


init_db()
if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
    threading.Thread(target=monitor_loop, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
