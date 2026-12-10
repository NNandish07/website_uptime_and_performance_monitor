# WEBSITE UPTIME AND PERFORMANCE MONITOR
## Mini Project Report

**Student Name:** ____________________  
**USN / Roll No.:** ____________________  
**Course / Department:** ____________________  
**Institution:** ____________________  
**Academic Year:** 2026–2027

## 1. Abstract
The Website Uptime and Performance Monitor is a Python-based application designed to observe the availability and response performance of public websites. It periodically sends HTTP requests to a configured list of websites and records the response time, HTTP status code, timestamp, and failure details. The collected data is stored in an SQLite database. A Flask dashboard presents the latest website status, average response time, failures, uptime percentage, slowest websites, and failure patterns by hour. The application also provides a downloadable CSV report. The project demonstrates practical concepts from computer networks, database management systems, and cloud/infrastructure monitoring.

## 2. Introduction
Websites are expected to remain accessible and respond quickly. Unavailability or slow response can affect users and business operations. Manual checking of websites is time-consuming and does not provide a historical record. This project automates website checks and maintains a history that can be analysed.

## 3. Problem Statement
There is a need for a simple, low-cost system that can continuously check multiple public websites, record availability and response performance, identify failures and slow websites, and present the findings in an understandable report.

## 4. Objectives
1. Monitor 10–20 public websites at a configurable interval.
2. Capture HTTP status codes and response times.
3. Detect request failures and unsuccessful HTTP responses.
4. Store monitoring history in a relational database.
5. Calculate average response time and uptime percentage.
6. Identify the slowest websites and analyse failures by hour.
7. Display results through a web dashboard and CSV report.

## 5. Scope
The prototype monitors 15 configurable public websites from a local computer. It records HTTP GET request results and analyses the observations collected while the application is running. It is intended for academic demonstration and can be extended with alerting, cloud hosting, authentication, and longer-term analytics.

## 6. Technologies Used
- Python: monitoring logic and data processing.
- Requests: HTTP GET requests and response measurement.
- SQLite: persistent storage of monitoring history.
- Flask: web dashboard and API endpoints.
- Chart.js: dashboard charts.
- CSV: export of summary data.

## 7. System Architecture
1. **Website list:** `sites.txt` stores the target URLs.
2. **Monitoring engine:** sends HTTP requests to each URL.
3. **Measurement:** records timestamp, status code, response duration, and error.
4. **Database:** stores each check in the SQLite `checks` table.
5. **Analytics:** calculates average response time, uptime percentage, failures, and hourly patterns.
6. **Presentation:** Flask dashboard displays tables and charts; CSV endpoint exports the report.

### Architecture flow
User / Scheduler → Monitoring Engine → Public Websites  
Monitoring Engine → SQLite Database → Analytics → Flask Dashboard / CSV Report

## 8. Implementation
The application checks each configured URL using an HTTP GET request with a timeout. Response duration is measured in milliseconds. HTTP 200–399 responses are classified as UP; HTTP 400 and above or request exceptions are classified as DOWN. Each result is inserted into SQLite. The dashboard reads aggregated results from the database. Automatic checks run every 60 seconds while the application is running, and the user can trigger an immediate check from the dashboard.

## 9. Database Design
**Table: checks**

| Field | Type | Description |
|---|---|---|
| id | INTEGER | Primary key |
| url | TEXT | Website URL |
| checked_at | TEXT | Date and time of check |
| status_code | INTEGER | HTTP response code |
| response_time_ms | REAL | Response time in milliseconds |
| is_up | INTEGER | 1 = UP, 0 = DOWN |
| error | TEXT | Error description, if any |

## 10. Evaluation Metrics
- **Availability / uptime percentage** = (Successful checks ÷ Total checks) × 100
- **Failure count** = Number of checks classified as DOWN
- **Average response time** = Sum of response times ÷ Number of checks
- **Slowest website** = Website with the highest average response time in the collected dataset
- **Hourly failure pattern** = Failure counts grouped by hour of day

## 11. Testing Plan
1. Run a monitoring cycle for all configured websites.
2. Verify that each check is inserted into SQLite.
3. Verify status codes and response times are displayed.
4. Trigger another check using the dashboard button.
5. Download the CSV report and inspect its rows.
6. Test a deliberately invalid URL in `sites.txt` and confirm that the failure is recorded.
7. Keep the application running over multiple hours/days to gather data for time-of-day analysis.

## 12. Results
Insert actual screenshots and measured values after running the application. Record:
- Number of websites tested: ______
- Total checks: ______
- Successful checks: ______
- Failures: ______
- Overall average response time: ______ ms
- Slowest website in the observed period: ______
- Hour with the most failures: ______

Do not fill these values with invented data; use the dashboard and CSV output.

## 13. Limitations
The measured response time includes network conditions between the monitoring computer and target website. Results may be affected by local connectivity, DNS, firewalls, rate limiting, and bot protection. A short run is insufficient to claim weekly trends. The prototype checks HTTP availability and does not measure full page rendering, browser performance, or backend health.

## 14. Future Enhancements
- Email/SMS alerts for repeated failures.
- Deploy the monitor to a cloud virtual machine.
- Add historical date-range filters and weekly reports.
- Add TLS certificate expiry checks.
- Add response-time threshold alerts and more detailed visualisations.
- Use multiple monitoring locations for more reliable availability measurements.

## 15. Conclusion
The project implements a working website monitoring prototype using Python, HTTP requests, SQLite, and Flask. It automates availability and response-time checks for multiple public websites, stores historical results, and presents useful performance summaries through a dashboard and CSV report. It demonstrates the practical application of networking, database, and infrastructure monitoring concepts.

## References
1. Python Documentation — https://docs.python.org/3/
2. Requests Documentation — https://requests.readthedocs.io/
3. Flask Documentation — https://flask.palletsprojects.com/
4. SQLite Documentation — https://www.sqlite.org/docs.html
5. MDN Web Docs, HTTP response status codes — https://developer.mozilla.org/en-US/docs/Web/HTTP/Status
