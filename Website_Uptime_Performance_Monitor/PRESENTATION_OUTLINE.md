# PPT Content — Website Uptime and Performance Monitor

## Slide 1 — Title
Website Uptime and Performance Monitor  
Student name, USN, department, guide name.

## Slide 2 — Introduction
- Websites must remain available and respond quickly.
- Manual checking is repetitive and does not preserve history.
- This project automates checks and records performance data.

## Slide 3 — Problem Statement
A simple low-cost system is needed to monitor multiple websites, detect downtime, record response time and HTTP status, and generate meaningful reports.

## Slide 4 — Objectives
- Monitor 15 public websites.
- Record response time and HTTP status.
- Detect failures.
- Store records in SQLite.
- Analyse averages, uptime, slowest websites and hourly failures.

## Slide 5 — Technology Stack
Python, Requests, Flask, SQLite, Chart.js, CSV.

## Slide 6 — System Architecture
Website list → Monitoring engine → HTTP requests → Public websites  
Monitoring engine → SQLite → Analytics → Dashboard / CSV report.

## Slide 7 — Implementation
- Configurable URL list in sites.txt.
- Automatic checks every 60 seconds.
- Manual Run Checks Now button.
- Database logging and dashboard.

## Slide 8 — Dashboard and Output
Insert screenshots of:
1. Dashboard overview.
2. Latest website status table.
3. Response-time and hourly-failure charts.
4. Downloaded CSV report.

## Slide 9 — Evaluation
Explain uptime percentage, average response time, failure count, slowest site and hourly failure patterns. Use actual values from your run.

## Slide 10 — Conclusion and Future Scope
Working local monitoring prototype; future work includes alerting, cloud deployment, weekly analytics and TLS expiry checks.
