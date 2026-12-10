# Website Uptime & Performance Monitor

A student micro-project that checks 15 public websites, records HTTP status and response time, detects failures, stores results in SQLite, and displays a live dashboard and downloadable CSV report.

## Requirements
- Python 3.9 or newer
- Internet connection

## Run on Windows
1. Extract this ZIP.
2. Open the extracted folder in VS Code.
3. Open Terminal in that folder.
4. Run:

```bash
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
python app.py
```

5. Open **http://127.0.0.1:5000** in your browser.
6. Click **Run checks now** to collect a fresh sample immediately. Automatic checks continue every 60 seconds while the app is running.

## Run on Ubuntu / Linux / macOS

```bash
python3 -m venv venv
source venv/bin/activate
python3 -m pip install -r requirements.txt
python3 app.py
```

Open http://127.0.0.1:5000.

## Run a single monitoring cycle (without dashboard)

```bash
python app.py --once
```

## Configuration
Edit `sites.txt` to add/remove websites. Put one complete URL per line, including `https://`. Change the check interval by setting `CHECK_INTERVAL` in the environment (seconds); default is 60.

## Database
The program automatically creates `monitor.db` (SQLite) and a `checks` table containing:
- URL
- Check timestamp
- HTTP status code
- Response time in milliseconds
- Availability flag (UP/DOWN)
- Error details

## Dashboard and reports
- `/` — dashboard with latest status, summary, charts and per-site statistics
- `/run-checks` — triggered by the dashboard button
- `/api/summary` — JSON summary
- `/report.csv` — downloadable report with per-site averages and hourly failure summary

## Important notes
- This is a learning/demo monitor, not a production monitoring service.
- Results depend on your internet connection, DNS, firewall, and the monitored websites. A website may block automated requests or respond differently to browsers.
- HTTP 4xx/5xx responses are treated as unavailable; redirects ending in 2xx/3xx are treated as available.
- Leave the app running for a longer observation period to analyse time-of-day patterns. A short demo run cannot establish reliable weekly patterns.
