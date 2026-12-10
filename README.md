# Website Uptime & Performance Monitor

A Flask-based website monitoring dashboard with predefined website monitoring, instant live URL checks, custom continuous monitoring, SQLite history, uptime statistics, charts, JSON API, and CSV export.

## Features
- Monitors 15 predefined public websites automatically.
- Checks any public HTTP/HTTPS URL on demand.
- Adds a live-checked website to continuous monitoring.
- Shows current UP/DOWN status, HTTP status, and response time.
- Stores check history in SQLite (`monitor.db`).
- Displays overall uptime, current status counts, response-time charts, and seven-day analytics.
- Exports check history as CSV and exposes a JSON summary endpoint.
- Migrates older monitoring databases without deleting check history.

## Run locally

```bash
python -m venv venv
```

Windows:
```bash
venv\Scripts\activate
```

Install dependencies and start:
```bash
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

## Notes
- `monitor.db` is created automatically beside `app.py` and should not be committed to GitHub.
- Automatic checks run every 60 seconds.
- The dashboard uses Chart.js from its public CDN, so charts need an internet connection.
- This project is intended for educational monitoring of public websites. Only add websites you are authorized to test.
