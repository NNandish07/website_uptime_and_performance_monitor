import os
import re
import time
import socket
import ipaddress
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import io
from datetime import datetime
from urllib.parse import urlparse

import requests
import psycopg
from psycopg.rows import dict_row
from werkzeug.security import generate_password_hash, check_password_hash
from flask import Flask, Response, jsonify, redirect, render_template_string, request, url_for, flash, session

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
CHECK_INTERVAL = 60
TIMEOUT = 7
MAX_CHECK_WORKERS = 10
DEFAULT_SITES = [
    "https://www.google.com", "https://www.youtube.com", "https://www.wikipedia.org",
    "https://www.github.com", "https://www.microsoft.com", "https://www.amazon.in",
    "https://www.apple.com", "https://www.python.org", "https://www.reddit.com",
    "https://stackoverflow.com", "https://www.bing.com", "https://www.cloudflare.com",
    "https://www.linkedin.com", "https://www.instagram.com", "https://www.netflix.com"
]
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "replace-this-with-a-long-random-secret")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=__import__('datetime').timedelta(days=30))


def connect_db():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured in the hosting environment.")
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10)


def now_text():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def valid_public_url(raw_url):
    raw_url = (raw_url or "").strip()
    if not raw_url:
        return None, "Please enter a website URL."
    if not re.match(r"^https?://", raw_url, re.I):
        raw_url = "https://" + raw_url
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        return None, "Enter a valid public HTTP or HTTPS website URL."
    try:
        for item in socket.getaddrinfo(parsed.hostname, None):
            if not ipaddress.ip_address(item[4][0]).is_global:
                return None, "Only publicly accessible websites are allowed."
    except (socket.gaierror, ValueError):
        return None, "The website domain could not be resolved."
    return raw_url.rstrip("/"), None


def init_db():
    with connect_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY, username TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS account_sites (
            id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            url TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'custom', added_at TEXT NOT NULL,
            UNIQUE(user_id, url))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS checks (
            id BIGSERIAL PRIMARY KEY, url TEXT NOT NULL, checked_at TEXT NOT NULL,
            status_code INTEGER, response_time_ms DOUBLE PRECISION, is_up INTEGER NOT NULL,
            error TEXT, user_id BIGINT REFERENCES users(id) ON DELETE CASCADE)""")
        conn.execute("ALTER TABLE checks ADD COLUMN IF NOT EXISTS user_id BIGINT REFERENCES users(id) ON DELETE CASCADE")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_checks_user_url_time ON checks(user_id,url,checked_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_account_sites_user ON account_sites(user_id)")


def add_check(url, user_id=None):
    started=time.perf_counter(); status_code=None; error=None; is_up=0
    try:
        r=requests.get(url, timeout=TIMEOUT, allow_redirects=True, headers={"User-Agent":"Website-Uptime-Monitor/2.0"})
        status_code=r.status_code; is_up=1 if status_code < 500 else 0
        if status_code >= 400: error=f"HTTP {status_code}"
    except requests.RequestException as exc:
        error=str(exc)[:250]
    elapsed=round((time.perf_counter()-started)*1000,2); checked=now_text()
    if user_id is not None:
        with connect_db() as conn:
            conn.execute("INSERT INTO checks(url,checked_at,status_code,response_time_ms,is_up,error,user_id) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                         (url,checked,status_code,elapsed,is_up,error,user_id))
    return {"url":url,"checked_at":checked,"status_code":status_code,"response_time_ms":elapsed,"is_up":bool(is_up),"error":error}


def current_user():
    return session.get("user_id")


def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_user():
            flash("Please log in to access your personal dashboard.")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped


def get_sites(uid):
    with connect_db() as conn:
        rows=conn.execute("SELECT * FROM account_sites WHERE user_id=%s ORDER BY source,url",(uid,)).fetchall()
    return [dict(x) for x in rows]


def ensure_user_sites(uid, conn=None):
    """Ensure a user's default list exists using a single DB connection and batched inserts."""
    stamp = now_text()
    if conn is None:
        with connect_db() as db:
            _ensure_user_sites_with_connection(uid, db, stamp)
    else:
        _ensure_user_sites_with_connection(uid, conn, stamp)


def _ensure_user_sites_with_connection(uid, conn, stamp):
    # Preserve legacy custom URLs for the first account, if the old table exists.
    user_count = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    legacy_table = conn.execute("SELECT to_regclass('public.monitored_sites') AS table_name").fetchone()["table_name"]
    if user_count == 1 and legacy_table:
        conn.execute("""INSERT INTO account_sites(user_id,url,source,added_at)
            SELECT %s, url, 'custom', %s FROM monitored_sites WHERE source='custom'
            ON CONFLICT(user_id,url) DO NOTHING""", (uid, stamp))
    conn.execute("""INSERT INTO account_sites(user_id,url,source,added_at)
        SELECT %s, site, 'predefined', %s FROM unnest(%s::text[]) AS site
        ON CONFLICT(user_id,url) DO NOTHING""", (uid, stamp, DEFAULT_SITES))


def latest_for_user(uid):
    with connect_db() as conn:
        rows=conn.execute("""SELECT DISTINCT ON (url) url,checked_at,status_code,response_time_ms,is_up,error
            FROM checks WHERE user_id=%s ORDER BY url,id DESC""",(uid,)).fetchall()
    return [dict(x) for x in rows]


def dashboard_data(uid):
    """Load the personal dashboard using one PostgreSQL connection."""
    with connect_db() as conn:
        sites = conn.execute(
            "SELECT * FROM account_sites WHERE user_id=%s ORDER BY source,url", (uid,)
        ).fetchall()
        latest = conn.execute(
            """SELECT DISTINCT ON (url) url,checked_at,status_code,response_time_ms,is_up,error
               FROM checks WHERE user_id=%s ORDER BY url,id DESC""", (uid,)
        ).fetchall()
        totals = conn.execute(
            """SELECT COUNT(*) total, COALESCE(SUM(is_up),0) successful,
               COALESCE(SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END),0) failures,
               COALESCE(ROUND(AVG(response_time_ms)::numeric,2),0) avg_response
               FROM checks WHERE user_id=%s""", (uid,)
        ).fetchone()
        per = conn.execute(
            """SELECT url,COUNT(*) checks,ROUND(AVG(response_time_ms)::numeric,2) avg_ms,
               ROUND(100.0*SUM(is_up)/COUNT(*),2) uptime,
               SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures
               FROM checks WHERE user_id=%s GROUP BY url ORDER BY avg_ms DESC""", (uid,)
        ).fetchall()
        hours = conn.execute(
            """SELECT substr(checked_at,12,2) AS hour_label,COUNT(*) checks,
               SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures
               FROM checks WHERE user_id=%s GROUP BY substr(checked_at,12,2)
               ORDER BY hour_label""", (uid,)
        ).fetchall()
        daily = conn.execute(
            """SELECT substr(checked_at,1,10) AS day_label,COUNT(*) checks,
               SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END) failures,
               ROUND(AVG(response_time_ms)::numeric,2) avg_response,
               ROUND(100.0*SUM(is_up)/COUNT(*),2) uptime
               FROM checks WHERE user_id=%s
               AND checked_at::timestamptz >= NOW()-INTERVAL '7 days'
               GROUP BY substr(checked_at,1,10) ORDER BY day_label""", (uid,)
        ).fetchall()
        failures = conn.execute(
            """SELECT url,checked_at,status_code,response_time_ms,error
               FROM checks WHERE user_id=%s AND is_up=0 ORDER BY id DESC LIMIT 10""", (uid,)
        ).fetchall()
        week = conn.execute(
            """SELECT COUNT(*) total,COALESCE(SUM(is_up),0) successful,
               COALESCE(SUM(CASE WHEN is_up=0 THEN 1 ELSE 0 END),0) failures,
               COALESCE(ROUND(AVG(response_time_ms)::numeric,2),0) avg_response
               FROM checks WHERE user_id=%s
               AND checked_at::timestamptz >= NOW()-INTERVAL '7 days'""", (uid,)
        ).fetchone()

    sites = [dict(x) for x in sites]
    latest = [dict(x) for x in latest]
    latest_by_url = {x["url"]: x for x in latest}
    current_up = sum(1 for site in sites if site["url"] in latest_by_url and latest_by_url[site["url"]]["is_up"])
    current_down = sum(1 for site in sites if site["url"] in latest_by_url and not latest_by_url[site["url"]]["is_up"])
    total = totals["total"] or 0
    summary = {
        "total": total,
        "successful": totals["successful"] or 0,
        "failures": totals["failures"] or 0,
        "avg_response": totals["avg_response"] or 0,
        "overall_uptime": round(100 * (totals["successful"] or 0) / total, 2) if total else 0,
        "current_up": current_up,
        "current_down": current_down,
        "not_checked": max(0, len(sites) - current_up - current_down),
        "per_site": [dict(x) for x in per],
        "hourly": [dict(x) for x in hours],
        "daily": [dict(x) for x in daily],
        "recent_failures": [dict(x) for x in failures],
        "week_total": week["total"] or 0,
        "week_successful": week["successful"] or 0,
        "week_failures": week["failures"] or 0,
        "week_avg": week["avg_response"] or 0,
    }
    return sites, latest, summary


def summary_for_user(uid):
    # Keep the existing API summary interface, but share the optimized loader.
    return dashboard_data(uid)[2]


BASE_STYLE="""
*{box-sizing:border-box}body{margin:0;background:#f3f6fb;color:#172033;font-family:Arial,sans-serif}header{background:#142b4a;color:white;padding:24px 5%}header h1{margin:0 0 7px}header p{color:#cbd8e8;margin:0}main{max-width:1300px;margin:25px auto;padding:0 18px}.panel,.card{background:white;padding:20px;border-radius:13px;margin-bottom:16px;box-shadow:0 3px 14px #13294b0c}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:15px}.metric{font-size:27px;font-weight:bold;margin-top:8px}.muted,small{color:#68758a;font-size:13px}.up{color:#11834b;font-weight:bold}.down{color:#c0392b;font-weight:bold}.grid{display:grid;grid-template-columns:1.3fr 1fr;gap:16px}h2{font-size:19px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:11px 8px;text-align:left;border-bottom:1px solid #edf0f5;overflow-wrap:anywhere}th{color:#68758a}.table-wrap{overflow-x:auto}.actions,.formrow{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:15px}button,.btn{background:#1769aa;color:white;border:0;padding:12px 16px;border-radius:8px;text-decoration:none;cursor:pointer;font-weight:bold}button.secondary,.btn.secondary{background:#e8eef6;color:#17324f}input{padding:13px;border:1px solid #ccd5e2;border-radius:8px;width:min(100%,600px);font-size:15px}.flash{padding:12px;background:#fff2d8;border-radius:8px;margin-bottom:12px}.result{padding:14px;border-radius:9px;background:#f3f6fb;margin-top:14px}.auth{max-width:460px;margin:50px auto}.auth input{width:100%;margin:7px 0 14px}.auth button{width:100%}.choice{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:20px;margin-top:30px}.choice .panel{padding:28px}.choice h2{font-size:23px}@media(max-width:760px){.grid{grid-template-columns:1fr}}
"""

WELCOME=r"""<!doctype html><html><head><title>Website Uptime Monitor</title><meta name="viewport" content="width=device-width,initial-scale=1"><style>"""+BASE_STYLE+r"""</style></head><body><header><h1>Website Uptime &amp; Performance Monitor</h1><p>Check website availability, response time and performance.</p></header><main><h2>Choose how you want to use the monitor</h2><p class="muted">Use an account to save your monitoring data, or continue as a guest for temporary checks.</p><div class="choice"><section class="panel"><h2>Login / Register</h2><p>Personal dashboard with your own websites and saved monitoring history.</p><ul><li>15 predefined websites</li><li>Add your own websites</li><li>Continuous monitoring every 60 seconds</li><li>Saved history, analytics and CSV reports</li><li>Your custom URLs are private to your account</li></ul><a class="btn" href="/login">Login</a> <a class="btn secondary" href="/register">Create account</a></section><section class="panel"><h2>Continue as Guest</h2><p>Quickly test websites without creating an account.</p><ul><li>No registration or login</li><li>Check any public website URL</li><li>Temporarily monitor URLs while this page is open</li><li>No predefined website list</li><li>Guest data is not permanently saved</li></ul><a class="btn" href="/guest">Continue as Guest</a></section></div></main></body></html>"""

AUTH=r"""<!doctype html><html><head><title>{{title}} | Website Monitor</title><meta name="viewport" content="width=device-width,initial-scale=1"><style>"""+BASE_STYLE+r"""</style></head><body><header><h1>Website Uptime Monitor</h1><p>{{title}}</p></header><main class="auth"><section class="panel"><h2>{{title}}</h2>{% with messages=get_flashed_messages() %}{% for m in messages %}<div class="flash">{{m}}</div>{% endfor %}{% endwith %}<form method="post">{% if register %}<label>Username</label><input name="username" required minlength="2" maxlength="60" placeholder="Your name">{% endif %}<label>Email</label><input name="email" type="email" required maxlength="254" placeholder="you@example.com"><label>Password</label><input name="password" type="password" required minlength="8" placeholder="At least 8 characters"><button type="submit">{{title}}</button></form><p>{% if register %}Already have an account? <a href="/login">Login</a>{% else %}New here? <a href="/register">Create an account</a>{% endif %}</p><a href="/">Back to home</a></section></main></body></html>"""

DASH=r"""<!doctype html><html><head><title>My Monitoring Dashboard</title><meta name="viewport" content="width=device-width,initial-scale=1"><script src="https://cdn.jsdelivr.net/npm/chart.js"></script><style>"""+BASE_STYLE+r"""</style></head><body><header><h1>Website Uptime &amp; Performance Monitor</h1><p>Personal dashboard · Signed in as {{username}}</p></header><main>{% with messages=get_flashed_messages() %}{% for m in messages %}<div class="flash">{{m}}</div>{% endfor %}{% endwith %}<div class="actions"><form method="post" action="/run-checks"><button>Run all monitoring checks now</button></form><a class="btn" href="/report.csv">Download CSV report</a><a class="btn secondary" href="/api/summary">View JSON data</a><a class="btn secondary" href="/logout">Logout</a></div><section class="panel"><h2>Live Website Checker</h2><p class="muted">Enter a public website URL to check it immediately.</p><form method="post" action="/live-check" class="formrow"><input name="url" placeholder="https://www.example.com" required><button>Check website now</button></form>{% if live %}<div class="result"><b>{{live.url}}</b><p class="{{'up' if live.is_up else 'down'}}">{{'UP — Website responded' if live.is_up else 'DOWN — Website unavailable'}}</p>HTTP: {{live.status_code or 'No response'}} · Response: {{live.response_time_ms}} ms · {{live.error or 'No error'}}</div>{% endif %}</section><section class="panel"><h2>Add a website to continuous monitoring</h2><form method="post" action="/add-site" class="formrow"><input name="url" placeholder="https://www.example.com" required><button>Add website</button></form></section><div class="cards"><div class="card"><div class="muted">Total websites monitored</div><div class="metric">{{sites|length}}</div></div><div class="card"><div class="muted">Currently UP</div><div class="metric up">{{s.current_up}}</div></div><div class="card"><div class="muted">Currently DOWN</div><div class="metric down">{{s.current_down}}</div></div><div class="card"><div class="muted">Recorded uptime</div><div class="metric">{{s.overall_uptime}}%</div></div></div><div class="cards"><div class="card"><div class="muted">Predefined websites</div><div class="metric">{{predefined}}</div></div><div class="card"><div class="muted">Your custom websites</div><div class="metric">{{custom}}</div></div><div class="card"><div class="muted">Total checks</div><div class="metric">{{s.total}}</div></div><div class="card"><div class="muted">Average response</div><div class="metric">{{s.avg_response}} ms</div></div></div><div class="cards"><div class="card"><div class="muted">Successful checks</div><div class="metric up">{{s.successful}}</div></div><div class="card"><div class="muted">Failed checks</div><div class="metric down">{{s.failures}}</div></div><div class="card"><div class="muted">Checks in last 7 days</div><div class="metric">{{s.week_total}}</div></div><div class="card"><div class="muted">Not checked yet</div><div class="metric">{{s.not_checked}}</div></div></div><div class="grid"><section class="panel"><h2>Average response time by website</h2><canvas id="siteChart"></canvas></section><section class="panel"><h2>Failures by hour</h2><canvas id="hourChart"></canvas></section></div><section class="panel"><h2>Your continuous monitoring list</h2><div class="table-wrap"><table><tr><th>Website</th><th>Type</th><th>Latest status</th><th>Action</th></tr>{% for site in sites %}<tr><td>{{site.url}}</td><td>{{site.source|title}}</td><td>{% set st=lm.get(site.url) %}{% if st %}<span class="{{'up' if st.is_up else 'down'}}">{{'UP' if st.is_up else 'DOWN'}}</span>{% else %}Waiting for first check{% endif %}</td><td>{% if site.source=='custom' %}<form method="post" action="/remove-site"><input type="hidden" name="url" value="{{site.url}}"><button class="secondary">Remove</button></form>{% else %}Default{% endif %}</td></tr>{% endfor %}</table></div></section><section class="panel"><h2>Seven-day analytics</h2><p>Successful: {{s.week_successful}} · Failed: {{s.week_failures}} · Average response: {{s.week_avg}} ms</p><canvas id="dailyChart"></canvas><div class="table-wrap"><table><tr><th>Date</th><th>Checks</th><th>Failures</th><th>Avg response</th><th>Uptime</th></tr>{% for r in s.daily %}<tr><td>{{r.day_label}}</td><td>{{r.checks}}</td><td>{{r.failures}}</td><td>{{r.avg_response}} ms</td><td>{{r.uptime}}%</td></tr>{% else %}<tr><td colspan="5">No records yet.</td></tr>{% endfor %}</table></div></section><section class="panel"><h2>Latest website status</h2><div class="table-wrap"><table><tr><th>Website</th><th>Status</th><th>HTTP</th><th>Response</th><th>Last checked</th><th>Details</th></tr>{% for r in latest %}<tr><td>{{r.url}}</td><td class="{{'up' if r.is_up else 'down'}}">{{'UP' if r.is_up else 'DOWN'}}</td><td>{{r.status_code or '—'}}</td><td>{{r.response_time_ms}} ms</td><td>{{r.checked_at}}</td><td>{{r.error or '—'}}</td></tr>{% else %}<tr><td colspan="6">Run monitoring checks to collect initial data.</td></tr>{% endfor %}</table></div></section><section class="panel"><h2>Performance summary by website</h2><div class="table-wrap"><table><tr><th>Website</th><th>Checks</th><th>Average (ms)</th><th>Uptime</th><th>Failures</th></tr>{% for r in s.per_site %}<tr><td>{{r.url}}</td><td>{{r.checks}}</td><td>{{r.avg_ms}}</td><td>{{r.uptime}}%</td><td>{{r.failures}}</td></tr>{% else %}<tr><td colspan="5">No records yet.</td></tr>{% endfor %}</table></div></section><section class="panel"><h2>Recent failed checks</h2><div class="table-wrap"><table><tr><th>Website</th><th>Time</th><th>HTTP</th><th>Response</th><th>Error</th></tr>{% for r in s.recent_failures %}<tr><td>{{r.url}}</td><td>{{r.checked_at}}</td><td>{{r.status_code or '—'}}</td><td>{{r.response_time_ms}} ms</td><td>{{r.error or '—'}}</td></tr>{% else %}<tr><td colspan="5">No failed checks.</td></tr>{% endfor %}</table></div></section><p class="muted">Account data is stored separately in Neon PostgreSQL. Automatic monitoring interval: 60 seconds.</p></main><script>const sites={{s.per_site|tojson}},hours={{s.hourly|tojson}},daily={{s.daily|tojson}};new Chart(document.getElementById('siteChart'),{type:'bar',data:{labels:sites.map(x=>x.url.replace('https://','')),datasets:[{label:'Average response (ms)',data:sites.map(x=>x.avg_ms)}]},options:{indexAxis:'y',responsive:true}});new Chart(document.getElementById('hourChart'),{type:'bar',data:{labels:hours.map(x=>x.hour_label+':00'),datasets:[{label:'Failures',data:hours.map(x=>x.failures)}]},options:{responsive:true}});new Chart(document.getElementById('dailyChart'),{type:'line',data:{labels:daily.map(x=>x.day_label),datasets:[{label:'Average response (ms)',data:daily.map(x=>x.avg_response)},{label:'Failures',data:daily.map(x=>x.failures)}]},options:{responsive:true}});</script></body></html>"""

GUEST=r"""<!doctype html><html><head><title>Guest Website Checker</title><meta name="viewport" content="width=device-width,initial-scale=1"><style>"""+BASE_STYLE+r"""</style></head><body><header><h1>Guest Website Checker</h1><p>Temporary monitoring · No account required</p></header><main><div class="actions"><a class="btn secondary" href="/">Home</a><a class="btn secondary" href="/login">Login for saved monitoring</a></div><section class="panel"><h2>Check a website</h2><form method="post" action="/guest/check" class="formrow"><input name="url" placeholder="https://www.example.com" required><button>Check now</button></form>{% if result %}<div class="result"><b>{{result.url}}</b><p class="{{'up' if result.is_up else 'down'}}">{{'UP — Website responded' if result.is_up else 'DOWN — Website unavailable'}}</p>HTTP: {{result.status_code or 'No response'}} · Response: {{result.response_time_ms}} ms · {{result.error or 'No error'}}</div>{% endif %}</section><section class="panel"><h2>Temporary continuous monitoring</h2><p class="muted">Add websites below. They are checked every 60 seconds only while this guest page remains open. Closing the browser/session ends guest monitoring; results are not saved permanently.</p><form method="post" action="/guest/add" class="formrow"><input name="url" placeholder="https://www.example.com" required><button>Add to temporary list</button></form><div id="guestStatus" class="muted">Monitoring list refreshes every 60 seconds while this page is open.</div><div class="table-wrap"><table><tr><th>Website</th><th>Latest status</th><th>Response</th><th>Action</th></tr>{% for item in items %}<tr><td>{{item.url}}</td><td class="{{'up' if item.result and item.result.is_up else 'down' if item.result else ''}}">{% if item.result %}{{'UP' if item.result.is_up else 'DOWN'}}{% else %}Waiting for first check{% endif %}</td><td>{% if item.result %}{{item.result.response_time_ms}} ms{% else %}—{% endif %}</td><td><form method="post" action="/guest/remove"><input type="hidden" name="url" value="{{item.url}}"><button class="secondary">Remove</button></form></td></tr>{% else %}<tr><td colspan="4">No websites added yet.</td></tr>{% endfor %}</table></div></section><p class="muted">Guest checks are temporary and are not written to the permanent monitoring database.</p></main><script>setInterval(async()=>{try{const r=await fetch('/guest/cycle',{method:'POST'});if(r.ok){document.getElementById('guestStatus').textContent='Last temporary check: '+new Date().toLocaleTimeString();location.reload();}}catch(e){}},60000);</script></body></html>"""


@app.route('/')
def home():
    if current_user(): return redirect(url_for('dashboard'))
    return render_template_string(WELCOME)

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method=='POST':
        username=(request.form.get('username') or '').strip(); email=(request.form.get('email') or '').strip().lower(); password=request.form.get('password') or ''
        if len(username)<2 or len(password)<8 or not email:
            flash('Enter a username, valid email and password with at least 8 characters.')
        else:
            try:
                # Reuse one Neon connection for account creation and default-site setup.
                with connect_db() as conn:
                    row=conn.execute('INSERT INTO users(username,email,password_hash,created_at) VALUES (%s,%s,%s,%s) RETURNING id',(username,email,generate_password_hash(password),now_text())).fetchone()
                    ensure_user_sites(row['id'], conn)
                session.clear(); session['user_id']=row['id']; session['username']=username; session.permanent=True
                return redirect(url_for('dashboard'))
            except psycopg.errors.UniqueViolation:
                flash('An account with this email already exists. Please log in.')
    return render_template_string(AUTH,title='Create your account',register=True)

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method=='POST':
        email=(request.form.get('email') or '').strip().lower(); password=request.form.get('password') or ''
        with connect_db() as conn: user=conn.execute('SELECT id,username,password_hash FROM users WHERE email=%s',(email,)).fetchone()
        if user and check_password_hash(user['password_hash'],password):
            with connect_db() as conn:
                ensure_user_sites(user['id'], conn)
            session.clear(); session['user_id']=user['id']; session['username']=user['username']; session.permanent=True
            return redirect(url_for('dashboard'))
        flash('Incorrect email or password.')
    return render_template_string(AUTH,title='Login',register=False)

@app.route('/logout')
def logout():
    session.clear(); return redirect(url_for('home'))

@app.route('/dashboard')
@login_required
def dashboard():
    uid = current_user()
    sites, latest, s = dashboard_data(uid)
    lm = {x["url"]: x for x in latest}
    live = session.pop("account_live_result", None)
    return render_template_string(DASH,username=session.get('username','User'),sites=sites,latest=latest,lm=lm,s=s,
        predefined=sum(x['source']=='predefined' for x in sites),custom=sum(x['source']=='custom' for x in sites),live=live)

@app.route('/live-check',methods=['POST'])
@login_required
def live_check():
    url,error=valid_public_url(request.form.get('url'))
    if error: flash(error); return redirect(url_for('dashboard'))
    result=add_check(url,current_user()); session['account_live_result']=result; return redirect(url_for('dashboard'))

@app.route('/add-site',methods=['POST'])
@login_required
def add_site():
    url,error=valid_public_url(request.form.get('url'))
    if error: flash(error); return redirect(url_for('dashboard'))
    with connect_db() as conn:
        conn.execute("INSERT INTO account_sites(user_id,url,source,added_at) VALUES (%s,%s,'custom',%s) ON CONFLICT(user_id,url) DO NOTHING",(current_user(),url,now_text()))
    flash('Website added to your personal continuous monitoring list.'); return redirect(url_for('dashboard'))

@app.route('/remove-site',methods=['POST'])
@login_required
def remove_site():
    with connect_db() as conn: conn.execute("DELETE FROM account_sites WHERE user_id=%s AND url=%s AND source='custom'",(current_user(),request.form.get('url','')))
    flash('Your custom website was removed. Existing history is retained.'); return redirect(url_for('dashboard'))

@app.route('/run-checks',methods=['POST'])
@login_required
def run_checks():
    uid=current_user()
    sites=get_sites(uid)
    # Check up to 10 websites concurrently instead of waiting for each site serially.
    with ThreadPoolExecutor(max_workers=MAX_CHECK_WORKERS) as pool:
        futures=[pool.submit(add_check, site['url'], uid) for site in sites]
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                app.logger.exception('Website check failed: %s', exc)
    flash(f'Finished checking {len(sites)} websites.')
    return redirect(url_for('dashboard'))

@app.route('/api/summary')
@login_required
def api_summary():
    uid=current_user(); return jsonify({'summary':summary_for_user(uid),'latest_status':latest_for_user(uid),'monitored_sites':get_sites(uid)})

@app.route('/report.csv')
@login_required
def report_csv():
    output=io.StringIO(); writer=csv.writer(output); writer.writerow(['URL','Checked At','HTTP Status','Response Time (ms)','UP','Error'])
    with connect_db() as conn: rows=conn.execute('SELECT url,checked_at,status_code,response_time_ms,is_up,error FROM checks WHERE user_id=%s ORDER BY id DESC',(current_user(),)).fetchall()
    for r in rows: writer.writerow([r['url'],r['checked_at'],r['status_code'],r['response_time_ms'],'UP' if r['is_up'] else 'DOWN',r['error']])
    return Response(output.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=website_uptime_report.csv'})

@app.route('/guest')
def guest():
    session.setdefault('guest_urls',[]); session.setdefault('guest_results',{})
    urls=session['guest_urls']; results=session['guest_results']; items=[{'url':u,'result':results.get(u)} for u in urls]
    return render_template_string(GUEST,items=items,result=session.pop('guest_live_result',None))

@app.route('/guest/check',methods=['POST'])
def guest_check():
    url,error=valid_public_url(request.form.get('url'))
    if error: flash(error); return redirect(url_for('guest'))
    result=add_check(url,None); session['guest_live_result']=result
    return redirect(url_for('guest'))

@app.route('/guest/add',methods=['POST'])
def guest_add():
    url,error=valid_public_url(request.form.get('url'))
    if error: flash(error); return redirect(url_for('guest'))
    urls=session.setdefault('guest_urls',[])
    if url not in urls:
        urls.append(url)
        session['guest_urls']=urls
        # Run the first check immediately; guest checks are not written to Neon.
        results=session.setdefault('guest_results',{})
        results[url]=add_check(url,None)
        session['guest_results']=results
    return redirect(url_for('guest'))

@app.route('/guest/remove',methods=['POST'])
def guest_remove():
    url=request.form.get('url',''); urls=session.get('guest_urls',[])
    session['guest_urls']=[x for x in urls if x!=url]; results=session.get('guest_results',{}); results.pop(url,None); session['guest_results']=results
    return redirect(url_for('guest'))

@app.route('/guest/cycle',methods=['POST'])
def guest_cycle():
    urls=list(session.get('guest_urls',[]))
    results=session.get('guest_results',{})
    # Check guest URLs concurrently so one slow site does not delay the others.
    with ThreadPoolExecutor(max_workers=min(MAX_CHECK_WORKERS, max(1, len(urls)))) as pool:
        futures={pool.submit(add_check,url,None):url for url in urls}
        for future in as_completed(futures):
            url=futures[future]
            try:
                results[url]=future.result()
            except Exception as exc:
                results[url]={'url':url,'checked_at':now_text(),'status_code':None,'response_time_ms':0,'is_up':False,'error':str(exc)[:200]}
    session['guest_results']=results
    return jsonify({'checked':len(urls),'results':results})


def monitor_loop():
    while True:
        try:
            with connect_db() as conn:
                users=conn.execute('SELECT id FROM users').fetchall()
            jobs=[]
            for row in users:
                uid=row['id']
                jobs.extend((site['url'], uid) for site in get_sites(uid))
            # Run automatic checks concurrently so one slow website does not
            # block checks for every other website/account.
            with ThreadPoolExecutor(max_workers=MAX_CHECK_WORKERS) as pool:
                futures=[pool.submit(add_check, url, uid) for url, uid in jobs]
                for future in as_completed(futures):
                    try:
                        future.result()
                    except Exception as exc:
                        print('Monitoring check error:', exc)
        except Exception as exc:
            print('Monitoring cycle error:',exc)
        time.sleep(CHECK_INTERVAL)

init_db()
if os.environ.get('WERKZEUG_RUN_MAIN')=='true' or not app.debug:
    threading.Thread(target=monitor_loop,daemon=True).start()

if __name__=='__main__':
    app.run(host='0.0.0.0',port=int(os.environ.get('PORT',5000)),debug=False)
