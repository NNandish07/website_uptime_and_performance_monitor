
import os
import csv
import io
import time
import sqlite3
import threading
from datetime import datetime

import requests
from flask import Flask, Response, jsonify, render_template_string

# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "monitor.db")
SITES_PATH = os.path.join(BASE_DIR, "sites.txt")

CHECK_INTERVAL = 60
TIMEOUT = 12

DEFAULT_SITES = [
    "https://www.google.com",
    "https://www.youtube.com",
    "https://www.wikipedia.org",
    "https://www.github.com",
    "https://www.microsoft.com",
    "https://www.amazon.in",
    "https://www.apple.com",
    "https://www.python.org",
    "https://www.reddit.com",
    "https://www.stackoverflow.com",
    "https://www.bing.com",
    "https://www.cloudflare.com",
    "https://www.linkedin.com",
    "https://www.instagram.com",
    "https://www.netflix.com"
]

app = Flask(__name__)


# =====================================================
# DATABASE
# =====================================================

def connect_db():
    """Open the SQLite database and guarantee the required table exists."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row

    # Create the schema on every new connection. This is intentionally
    # idempotent and protects the deployed app if its database starts empty.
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
    conn.commit()
    return conn


def load_sites():
    if not os.path.exists(SITES_PATH):
        with open(SITES_PATH, "w", encoding="utf-8") as f:
            f.write("\n".join(DEFAULT_SITES))

    with open(SITES_PATH, "r", encoding="utf-8") as f:
        sites = [
            line.strip()
            for line in f
            if line.strip() and not line.strip().startswith("#")
        ]

    return list(dict.fromkeys(sites))


def init_db():
    """Initialize/repair the database before the application starts."""
    with connect_db() as conn:
        # Correct previously recorded HTTP 4xx responses.
        conn.execute("""
            UPDATE checks
            SET is_up = 1
            WHERE status_code >= 400
              AND status_code < 500
        """)

    print(f"Database ready: {DB_PATH}")


# =====================================================
# WEBSITE MONITORING
# =====================================================

def check_site(url):
    start = time.perf_counter()

    status_code = None
    error = None
    is_up = 0

    try:
        response = requests.get(
            url,
            timeout=TIMEOUT,
            allow_redirects=True,
            headers={
                "User-Agent": "Website-Uptime-Monitor/1.0"
            }
        )

        status_code = response.status_code

        # 2xx, 3xx and 4xx mean the server responded.
        # 5xx means server-side failure.

        is_up = 1 if status_code < 500 else 0

        if status_code >= 400:
            error = f"HTTP {status_code}"

    except requests.RequestException as exc:
        error = str(exc)[:250]
        is_up = 0

    response_time = round(
        (time.perf_counter() - start) * 1000, 2
    )

    checked_at = datetime.now().astimezone().isoformat(
        timespec="seconds"
    )

    with connect_db() as conn:
        conn.execute("""
            INSERT INTO checks
            (url, checked_at, status_code,
             response_time_ms, is_up, error)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            url,
            checked_at,
            status_code,
            response_time,
            is_up,
            error
        ))

    return {
        "url": url,
        "status_code": status_code,
        "response_time_ms": response_time,
        "is_up": bool(is_up),
        "error": error,
        "checked_at": checked_at
    }


def run_cycle():
    results = []

    for url in load_sites():
        results.append(check_site(url))

    return results


# =====================================================
# DATABASE ANALYTICS
# =====================================================

def get_latest_status():

    with connect_db() as conn:
        rows = conn.execute("""
            SELECT c.*
            FROM checks c
            JOIN (
                SELECT url, MAX(id) AS max_id
                FROM checks
                GROUP BY url
            ) latest
            ON c.id = latest.max_id
            ORDER BY c.url
        """).fetchall()

    return [dict(row) for row in rows]


def get_summary():

    with connect_db() as conn:

        # Overall statistics

        totals = conn.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN is_up = 1 THEN 1 ELSE 0 END)
                    AS successful,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END)
                    AS failures,
                ROUND(AVG(response_time_ms), 2)
                    AS avg_response
            FROM checks
        """).fetchone()

        # Average response time by website

        per_site = conn.execute("""
            SELECT
                url,
                COUNT(*) AS checks,
                ROUND(AVG(response_time_ms), 2) AS avg_ms,
                ROUND(100.0 * SUM(is_up) / COUNT(*), 2)
                    AS uptime,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END)
                    AS failures
            FROM checks
            GROUP BY url
            ORDER BY avg_ms DESC
        """).fetchall()

        # Five slowest websites

        slowest = conn.execute("""
            SELECT
                url,
                ROUND(AVG(response_time_ms), 2) AS avg_ms
            FROM checks
            GROUP BY url
            ORDER BY avg_ms DESC
            LIMIT 5
        """).fetchall()

        # Failures by hour of day

        hourly = conn.execute("""
            SELECT
                substr(checked_at, 12, 2) AS hour,
                COUNT(*) AS checks,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END)
                    AS failures
            FROM checks
            GROUP BY hour
            ORDER BY hour
        """).fetchall()

        # =============================================
        # SEVEN-DAY ANALYTICS
        # =============================================

        weekly = conn.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN is_up = 1 THEN 1 ELSE 0 END)
                    AS successful,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END)
                    AS failures,
                ROUND(AVG(response_time_ms), 2)
                    AS avg_response
            FROM checks
            WHERE datetime(checked_at) >=
                  datetime('now', '-7 days')
        """).fetchone()

        # Daily statistics for the last seven days

        daily = conn.execute("""
            SELECT
                substr(checked_at, 1, 10) AS day,
                COUNT(*) AS checks,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END)
                    AS failures,
                ROUND(AVG(response_time_ms), 2)
                    AS avg_response,
                ROUND(100.0 * SUM(is_up) / COUNT(*), 2)
                    AS uptime
            FROM checks
            WHERE datetime(checked_at) >=
                  datetime('now', '-7 days')
            GROUP BY substr(checked_at, 1, 10)
            ORDER BY day
        """).fetchall()

        # Website-wise weekly statistics

        weekly_sites = conn.execute("""
            SELECT
                url,
                COUNT(*) AS checks,
                ROUND(AVG(response_time_ms), 2)
                    AS avg_response,
                ROUND(100.0 * SUM(is_up) / COUNT(*), 2)
                    AS uptime,
                SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END)
                    AS failures
            FROM checks
            WHERE datetime(checked_at) >=
                  datetime('now', '-7 days')
            GROUP BY url
            ORDER BY avg_response DESC
        """).fetchall()

        # Recent failures

        recent_failures = conn.execute("""
            SELECT
                url, checked_at, status_code,
                response_time_ms, error
            FROM checks
            WHERE is_up = 0
            ORDER BY id DESC
            LIMIT 10
        """).fetchall()

    return {
        "total": totals["total"] or 0,
        "successful": totals["successful"] or 0,
        "failures": totals["failures"] or 0,
        "avg_response": totals["avg_response"] or 0,

        "per_site": [dict(r) for r in per_site],
        "slowest": [dict(r) for r in slowest],
        "hourly": [dict(r) for r in hourly],

        "week_total": weekly["total"] or 0,
        "week_successful": weekly["successful"] or 0,
        "week_failures": weekly["failures"] or 0,
        "week_avg": weekly["avg_response"] or 0,

        "daily": [dict(r) for r in daily],
        "weekly_sites": [dict(r) for r in weekly_sites],
        "recent_failures": [dict(r) for r in recent_failures]
    }


# =====================================================
# DASHBOARD
# =====================================================

HTML = """
<!DOCTYPE html>
<html>
<head>
<title>Website Uptime and Performance Monitor</title>

<meta name="viewport" content="width=device-width, initial-scale=1">

<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>

<style>

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    background: #f3f6fb;
    color: #172033;
    font-family: Arial, sans-serif;
}

header {
    background: #142b4a;
    color: white;
    padding: 25px 5%;
}

header h1 {
    margin: 0 0 8px;
}

header p {
    color: #cbd8e8;
}

main {
    max-width: 1250px;
    margin: 25px auto;
    padding: 0 18px;
}

.cards {
    display: grid;
    grid-template-columns: repeat(
        auto-fit, minmax(180px, 1fr)
    );
    gap: 15px;
}

.card, .panel {
    background: white;
    padding: 20px;
    border-radius: 13px;
    margin-bottom: 16px;
    box-shadow: 0 3px 14px #13294b0c;
}

.metric {
    font-size: 28px;
    font-weight: bold;
    margin-top: 8px;
}

.muted {
    color: #68758a;
    font-size: 13px;
}

.up {
    color: #11834b;
    font-weight: bold;
}

.down {
    color: #c0392b;
    font-weight: bold;
}

.grid {
    display: grid;
    grid-template-columns: 1.3fr 1fr;
    gap: 16px;
}

h2 {
    font-size: 19px;
}

table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
}

th, td {
    padding: 11px 8px;
    text-align: left;
    border-bottom: 1px solid #edf0f5;
    overflow-wrap: anywhere;
}

th {
    color: #68758a;
}

.table-wrap {
    overflow-x: auto;
}

.actions {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    margin-bottom: 20px;
}

button, .btn {
    background: #1769aa;
    color: white;
    border: none;
    padding: 12px 16px;
    border-radius: 8px;
    text-decoration: none;
    cursor: pointer;
    font-weight: bold;
}

button:disabled {
    opacity: 0.6;
}

@media(max-width: 760px) {
    .grid {
        grid-template-columns: 1fr;
    }
}

</style>
</head>

<body>

<header>
    <h1>Website Uptime & Performance Monitor</h1>
    <p>
        Live HTTP checks • Response time •
        Downtime analysis • SQLite database
    </p>
</header>

<main>

<div class="actions">
    <button id="runButton" onclick="runChecks()">
        Run checks now
    </button>

    <a class="btn" href="/report.csv">
        Download CSV report
    </a>

    <a class="btn" href="/api/summary">
        View JSON data
    </a>
</div>


<!-- OVERALL STATISTICS -->

<div class="cards">

    <div class="card">
        <div class="muted">Total checks recorded</div>
        <div class="metric">{{ s.total }}</div>
    </div>

    <div class="card">
        <div class="muted">Reachable checks</div>
        <div class="metric up">{{ s.successful }}</div>
    </div>

    <div class="card">
        <div class="muted">Failures / downtime</div>
        <div class="metric down">{{ s.failures }}</div>
    </div>

    <div class="card">
        <div class="muted">Average response time</div>
        <div class="metric">{{ s.avg_response }} ms</div>
    </div>

</div>


<!-- EXISTING PERFORMANCE CHARTS -->

<div class="grid">

    <div class="panel">
        <h2>Average response time by website (ms)</h2>
        <canvas id="siteChart"></canvas>
    </div>

    <div class="panel">
        <h2>Failures by hour of day</h2>
        <canvas id="hourChart"></canvas>
    </div>

</div>


<!-- SEVEN DAY STATISTICS -->

<h2>Seven-Day Monitoring Analytics</h2>

<div class="cards">

    <div class="card">
        <div class="muted">Checks in last 7 days</div>
        <div class="metric">{{ s.week_total }}</div>
    </div>

    <div class="card">
        <div class="muted">Reachable checks (7 days)</div>
        <div class="metric up">{{ s.week_successful }}</div>
    </div>

    <div class="card">
        <div class="muted">Failures (7 days)</div>
        <div class="metric down">{{ s.week_failures }}</div>
    </div>

    <div class="card">
        <div class="muted">Average response (7 days)</div>
        <div class="metric">{{ s.week_avg }} ms</div>
    </div>

</div>


<!-- DAILY PERFORMANCE -->

<div class="panel">

    <h2>Daily Performance – Last 7 Days</h2>

    <canvas id="dailyChart"></canvas>

    <div class="table-wrap">

        <table>

            <thead>
                <tr>
                    <th>Date</th>
                    <th>Checks</th>
                    <th>Failures</th>
                    <th>Average Response (ms)</th>
                    <th>Uptime</th>
                </tr>
            </thead>

            <tbody>

            {% for r in s.daily %}

                <tr>
                    <td>{{ r.day }}</td>
                    <td>{{ r.checks }}</td>
                    <td>{{ r.failures }}</td>
                    <td>{{ r.avg_response }}</td>
                    <td>{{ r.uptime }}%</td>
                </tr>

            {% else %}

                <tr>
                    <td colspan="5">
                        No monitoring records in the last seven days yet.
                    </td>
                </tr>

            {% endfor %}

            </tbody>

        </table>

    </div>

</div>


<!-- WEEKLY WEBSITE PERFORMANCE -->

<div class="panel">

    <h2>Website Performance – Last 7 Days</h2>

    <div class="table-wrap">

        <table>

            <thead>
                <tr>
                    <th>Website</th>
                    <th>Checks</th>
                    <th>Average (ms)</th>
                    <th>Uptime</th>
                    <th>Failures</th>
                </tr>
            </thead>

            <tbody>

            {% for r in s.weekly_sites %}

                <tr>
                    <td>{{ r.url }}</td>
                    <td>{{ r.checks }}</td>
                    <td>{{ r.avg_response }}</td>
                    <td>{{ r.uptime }}%</td>
                    <td>{{ r.failures }}</td>
                </tr>

            {% else %}

                <tr>
                    <td colspan="5">
                        No weekly records yet.
                    </td>
                </tr>

            {% endfor %}

            </tbody>

        </table>

    </div>

</div>


<!-- LATEST WEBSITE STATUS -->

<div class="panel">

    <h2>Latest Website Status</h2>

    <div class="table-wrap">

        <table>

            <thead>
                <tr>
                    <th>Website</th>
                    <th>Status</th>
                    <th>HTTP</th>
                    <th>Response</th>
                    <th>Last checked</th>
                    <th>Details</th>
                </tr>
            </thead>

            <tbody>

            {% for r in latest %}

                <tr>
                    <td>{{ r.url }}</td>

                    <td class="{{ 'up' if r.is_up else 'down' }}">
                        {{ 'UP' if r.is_up else 'DOWN' }}
                    </td>

                    <td>{{ r.status_code if r.status_code is not none else '—' }}</td>

                    <td>{{ r.response_time_ms }} ms</td>

                    <td>{{ r.checked_at }}</td>

                    <td>{{ r.error or '—' }}</td>
                </tr>

            {% endfor %}

            </tbody>

        </table>

    </div>

</div>


<!-- OVERALL WEBSITE PERFORMANCE -->

<div class="panel">

    <h2>Overall Performance Summary by Website</h2>

    <div class="table-wrap">

        <table>

            <thead>
                <tr>
                    <th>Website</th>
                    <th>Checks</th>
                    <th>Average (ms)</th>
                    <th>Uptime</th>
                    <th>Failures</th>
                </tr>
            </thead>

            <tbody>

            {% for r in s.per_site %}

                <tr>
                    <td>{{ r.url }}</td>
                    <td>{{ r.checks }}</td>
                    <td>{{ r.avg_ms }}</td>
                    <td>{{ r.uptime }}%</td>
                    <td>{{ r.failures }}</td>
                </tr>

            {% endfor %}

            </tbody>

        </table>

    </div>

</div>


<!-- RECENT FAILURES -->

<div class="panel">

    <h2>Recent Failed Checks</h2>

    <div class="table-wrap">

        <table>

            <thead>
                <tr>
                    <th>Website</th>
                    <th>Time</th>
                    <th>HTTP</th>
                    <th>Response</th>
                    <th>Error</th>
                </tr>
            </thead>

            <tbody>

            {% for r in s.recent_failures %}

                <tr>
                    <td>{{ r.url }}</td>
                    <td>{{ r.checked_at }}</td>
                    <td>{{ r.status_code if r.status_code is not none else '—' }}</td>
                    <td>{{ r.response_time_ms }} ms</td>
                    <td>{{ r.error or '—' }}</td>
                </tr>

            {% else %}

                <tr>
                    <td colspan="5">No failed checks recorded.</td>
                </tr>

            {% endfor %}

            </tbody>

        </table>

    </div>

</div>

<p class="muted">
    Automatic monitoring runs every {{ interval }} seconds.
    Data is stored in monitor.db.
    Weekly analytics use a rolling seven-day period.
</p>

</main>


<!-- CHARTS -->

<script>

const sites = {{ s.per_site | tojson }};
const hours = {{ s.hourly | tojson }};
const daily = {{ s.daily | tojson }};


// Website response time chart

new Chart(document.getElementById("siteChart"), {

    type: "bar",

    data: {
        labels: sites.map(x =>
            x.url.replace("https://", "")
        ),

        datasets: [{
            label: "Average response time (ms)",
            data: sites.map(x => x.avg_ms)
        }]
    },

    options: {
        indexAxis: "y",
        responsive: true,
        plugins: {
            legend: { display: false }
        }
    }

});


// Failures by hour chart

new Chart(document.getElementById("hourChart"), {

    type: "bar",

    data: {
        labels: hours.map(x => x.hour + ":00"),

        datasets: [{
            label: "Failures",
            data: hours.map(x => x.failures)
        }]
    },

    options: {
        responsive: true,
        scales: {
            y: {
                beginAtZero: true,
                ticks: { precision: 0 }
            }
        }
    }

});


// Seven-day daily performance chart

new Chart(document.getElementById("dailyChart"), {

    type: "line",

    data: {
        labels: daily.map(x => x.day),

        datasets: [

            {
                label: "Average response time (ms)",
                data: daily.map(x => x.avg_response),
                yAxisID: "y"
            },

            {
                label: "Failures",
                data: daily.map(x => x.failures),
                yAxisID: "y1"
            }

        ]
    },

    options: {

        responsive: true,

        scales: {

            y: {
                beginAtZero: true,
                title: {
                    display: true,
                    text: "Response time (ms)"
                }
            },

            y1: {
                beginAtZero: true,
                position: "right",
                grid: {
                    drawOnChartArea: false
                },
                title: {
                    display: true,
                    text: "Failures"
                }
            }

        }

    }

});


// Run checks button

async function runChecks() {

    const button = document.getElementById("runButton");

    button.disabled = true;
    button.textContent = "Checking websites...";

    try {

        const response = await fetch(
            "/run-checks",
            { method: "POST" }
        );

        if (!response.ok) {
            throw new Error("Monitoring failed");
        }

        location.reload();

    } catch (error) {

        alert("Monitoring failed. Check VS Code terminal.");

        button.disabled = false;
        button.textContent = "Run checks now";

    }

}

</script>

</body>
</html>
"""


# =====================================================
# FLASK ROUTES
# =====================================================

@app.route("/")
def dashboard():

    return render_template_string(
        HTML,
        s=get_summary(),
        latest=get_latest_status(),
        interval=CHECK_INTERVAL
    )


@app.route("/run-checks", methods=["POST"])
def trigger_checks():

    results = run_cycle()

    return jsonify({
        "message": "Checks completed",
        "count": len(results),
        "results": results
    })


@app.route("/api/summary")
def api_summary():

    return jsonify(get_summary())


# =====================================================
# CSV REPORT
# =====================================================

@app.route("/report.csv")
def download_report():

    data = get_summary()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Website",
        "Total Checks",
        "Average Response (ms)",
        "Uptime (%)",
        "Failures"
    ])

    for r in data["per_site"]:

        writer.writerow([
            r["url"],
            r["checks"],
            r["avg_ms"],
            r["uptime"],
            r["failures"]
        ])

    writer.writerow([])
    writer.writerow(["SEVEN DAY DAILY PERFORMANCE"])

    writer.writerow([
        "Date",
        "Checks",
        "Failures",
        "Average Response (ms)",
        "Uptime (%)"
    ])

    for r in data["daily"]:

        writer.writerow([
            r["day"],
            r["checks"],
            r["failures"],
            r["avg_response"],
            r["uptime"]
        ])

    writer.writerow([])
    writer.writerow(["SEVEN DAY WEBSITE PERFORMANCE"])

    writer.writerow([
        "Website",
        "Checks",
        "Average Response (ms)",
        "Uptime (%)",
        "Failures"
    ])

    for r in data["weekly_sites"]:

        writer.writerow([
            r["url"],
            r["checks"],
            r["avg_response"],
            r["uptime"],
            r["failures"]
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=website_monitor_weekly_report.csv"
        }
    )


# =====================================================
# AUTOMATIC MONITORING
# =====================================================

def monitor_loop():

    while True:

        try:

            results = run_cycle()

            print(
                f"[{datetime.now()}] "
                f"Monitoring completed: "
                f"{len(results)} websites checked."
            )

        except Exception as exc:

            print("Monitoring error:", exc)

        time.sleep(CHECK_INTERVAL)


# =====================================================
# MAIN
# =====================================================

# Initialize database when the module is imported (also happens under Gunicorn).
init_db()

if __name__ == "__main__":

    monitor_thread = threading.Thread(
        target=monitor_loop,
        daemon=True
    )

    monitor_thread.start()

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        use_reloader=False
    )
