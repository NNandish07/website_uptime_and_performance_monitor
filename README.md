# SitePulse – Website Availability and Performance Monitoring System

**Monitor. Measure. Analyze.**

## Project Overview

SitePulse is a Python Flask-based web application developed to monitor website availability, measure response time and maintain monitoring records through a centralized dashboard.

The application provides two access options: registered-user access and guest access. Registered users can monitor predefined websites, add their own URLs and maintain monitoring history. Guest users can check websites and perform temporary monitoring without creating an account.

The system checks website availability by sending HTTP/HTTPS requests and displays the response status, response time and other monitoring details through a dashboard.

## Live Project

**Live Application:** https://website-uptime-monitoring-nandish.onrender.com/

**GitHub Repository:** https://github.com/NNandish07/website_uptime_and_performance_monitor

## Project Screenshots

### 1. Welcome Page

The welcome page provides two options: registered-user login or guest access for temporary website monitoring.

![SitePulse Welcome Page](screenshots/welcome-page.png)

### 2. User Registration and Login

New users can create an account, while existing users can log in to access their personalized monitoring dashboard.

![SitePulse Registration Page](screenshots/registration-login.png)

### 3. Guest Monitoring Interface

Guest users can enter website URLs and check their availability without creating an account. Temporary monitoring is available while the guest session remains active.

![SitePulse Guest Monitoring](screenshots/guest-monitoring.png)

### 4. Registered User Dashboard

The dashboard allows registered users to check websites, add custom URLs, view monitoring statistics and access their monitoring records.

![SitePulse User Dashboard](screenshots/user-dashboard.png)

### 5. Website Monitoring Results

The dashboard displays website availability, response-time information, uptime statistics and performance charts.

![SitePulse Monitoring Results](screenshots/monitoring-results.png)

### 6. CSV Export

Users can download their monitoring records in CSV format for offline reference and analysis.

![SitePulse CSV Export](screenshots/csv-export.png)

## Features

- **15 Predefined Websites:** Monitor commonly used websites through a registered account.
- **Custom URL Monitoring:** Add and monitor your own public website URLs.
- **User Authentication:** Registration and login functionality with password hashing.
- **Guest Access:** Check websites without creating an account.
- **Website Availability:** Identify website status as UP or DOWN.
- **Response Time Measurement:** Measure website response time in milliseconds.
- **HTTP Status Codes:** Display HTTP response codes and request errors.
- **Automatic Monitoring:** Registered websites are checked automatically at 60-second intervals.
- **Manual Monitoring:** Run website checks whenever required.
- **Guest Monitoring:** Temporarily monitor custom URLs while the guest page remains open.
- **Dashboard Analytics:** View uptime statistics, average response time and monitoring history.
- **Data Visualization:** Display performance graphs using Chart.js.
- **CSV Export:** Download registered-user monitoring records.
- **JSON API:** Access monitoring summaries through a JSON endpoint.
- **Concurrent Monitoring:** Check multiple websites simultaneously using Python ThreadPoolExecutor.

## Technologies Used

| Technology | Purpose |
|---|---|
| Python | Backend development |
| Flask | Web application framework |
| HTML | Frontend structure |
| CSS | Interface styling |
| JavaScript | Frontend functionality |
| Chart.js | Data visualization |
| Python Requests | Sending HTTP/HTTPS requests |
| PostgreSQL | Database management |
| Psycopg | PostgreSQL connectivity |
| Werkzeug | Password hashing |
| Neon | Cloud database hosting |
| Render | Application deployment |

## How the Project Works

1. Users access SitePulse through a web browser.
2. Users choose registered-user access or guest access.
3. The Flask backend handles website monitoring requests.
4. The monitoring module sends HTTP/HTTPS requests to the selected websites.
5. The system records HTTP status codes, response times and availability status.
6. Registered-user monitoring records are stored in PostgreSQL hosted through Neon.
7. Guest monitoring results are maintained temporarily during the session.
8. The dashboard displays monitoring results, statistics and performance charts.
9. Registered users can download their monitoring records in CSV format.

## Project Modules

1. User Registration and Login
2. Guest Website Monitoring
3. Website Availability Checking
4. Response Time Measurement
5. Automatic and Manual Monitoring
6. Database Management
7. Dashboard and Performance Analytics
8. CSV Export and JSON API

## Project Objective

The main objective of SitePulse is to provide a simple and centralized platform for checking website availability and measuring response performance. It helps users monitor multiple websites, identify unavailable websites and view monitoring results through a single dashboard.

## Database

SitePulse uses **PostgreSQL**, hosted through **Neon**, to maintain registered-user information and monitoring records.

The database stores:

- Registered user information.
- Predefined and custom website details.
- Website monitoring history.
- HTTP status codes.
- Response-time measurements.
- Website availability status.
- Monitoring timestamps and error information.

Guest monitoring results are temporary and are not stored as permanent database records.

## Project Details

| Detail | Information |
|---|---|
| Project Name | SitePulse |
| Project Title | Website Availability and Performance Monitoring System |
| Project Type | Individual Micro Project |
| Programming Language | Python |
| Backend Framework | Flask |
| Database | PostgreSQL |
| Deployment Platform | Render |

## Future Enhancements

- Implement email and SMS notifications for website downtime.
- Provide customizable monitoring intervals.
- Add advanced historical performance analysis.
- Introduce additional website performance metrics.
- Improve graphical reports and analytics.

## Project Status

**Completed – Developed, deployed and tested.**

*Note: SitePulse is an academic micro-project developed to demonstrate website availability monitoring, response-time measurement and performance tracking using web technologies.*
