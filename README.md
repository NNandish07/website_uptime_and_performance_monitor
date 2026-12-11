# SitePulse: Website Availability and Performance Monitoring System

SitePulse is a Python Flask-based web application designed to monitor website availability, measure response time, track HTTP status codes and maintain monitoring history through a centralized dashboard.

The application supports registered users and guest users, providing a simple interface to check website availability and analyse performance.

## Features

- **15 Predefined Websites:** Monitor 15 commonly used websites through a registered account.
- **Custom URL Monitoring:** Add and monitor your own public website URLs.
- **User Authentication:** Secure registration and login functionality with password hashing.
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

## Technology Stack

| Category | Technology |
|---|---|
| Programming Language | Python |
| Backend Framework | Flask |
| Frontend | HTML |
| Styling | CSS |
| Client-side Scripting | JavaScript |
| Chart Library | Chart.js |
| HTTP Requests | Python Requests |
| Database | PostgreSQL |
| Database Driver | Psycopg |
| Password Security | Werkzeug |
| Database Hosting | Neon |
| Application Deployment | Render |

## System Architecture
<img width="1022" height="530" alt="image" src="https://github.com/user-attachments/assets/db1b6fc7-743b-47f7-81bb-38297d0ceb47" />


The application follows a client-server architecture.

1. Users access the application through a web browser.
2. The Flask backend handles authentication and monitoring requests.
3. The website monitoring module sends HTTP/HTTPS requests to external websites.
4. Response information is processed to determine website availability and response time.
5. Registered-user monitoring records are stored in Neon PostgreSQL.
6. Guest monitoring information is maintained temporarily in the session.
7. Monitoring results and analytics are displayed through the dashboard.

## Application Access

**Live Application:**

https://website-uptime-monitoring-nandish.onrender.com

**GitHub Repository:**

https://github.com/NNandish07/website_uptime_and_performance_monitor

## Run Locally

Follow these steps to run the application on your local machine.

### 1. Clone the Repository

```bash
git clone https://github.com/NNandish07/website_uptime_and_performance_monitor.git
```

### 2. Navigate to the Project Folder

```bash
cd website_uptime_and_performance_monitor
```

### 3. Create a Virtual Environment

```bash
python -m venv venv
```

### 4. Activate the Virtual Environment

**Windows:**

```bash
venv\Scripts\activate
```

**Linux / Ubuntu:**

```bash
source venv/bin/activate
```

### 5. Install Dependencies

```bash
pip install -r requirements.txt
```

### 6. Configure Environment Variables

Configure the following environment variables before starting the application:

| Variable | Description |
|---|---|
| `DATABASE_URL` | PostgreSQL database connection string |
| `SECRET_KEY` | Flask application secret key |

Use your own credentials. Never upload database passwords or secret keys to GitHub.

### 7. Run the Application

```bash
python app.py
```

### 8. Open in Browser

```text
http://127.0.0.1:5000
```

## Database

The application uses **PostgreSQL**, hosted through **Neon**.

The database maintains:

- Registered user information.
- User-specific predefined and custom website lists.
- Website monitoring history.
- HTTP status codes.
- Response-time measurements.
- Website availability status.
- Monitoring timestamps and error information.

Guest monitoring results are temporary and are not stored as permanent database records.

## Deployment

The application is deployed using **Render**, making it accessible through a public web browser.

**Deployment Configuration:**

- Application Hosting: Render
- Database Hosting: Neon PostgreSQL
- Backend: Python Flask
- Environment Variables: `DATABASE_URL` and `SECRET_KEY`

## Monitoring Metrics

The application collects and displays the following information:

| Metric | Description |
|---|---|
| Website URL | Address of the monitored website |
| HTTP Status Code | Response code received from the website |
| Response Time | Time taken to receive a response in milliseconds |
| Availability Status | UP or DOWN status |
| Uptime Percentage | Percentage of checks classified as UP |
| Error Details | Request or connection failure information |
| Timestamp | Date and time of each monitoring check |

## Limitations

- Monitoring depends on internet connectivity and external website availability.
- Response times may vary depending on network conditions.
- The application focuses on external website availability rather than internal server diagnostics.
- Guest monitoring information is temporary.
- Advanced alerting and notification features are not currently implemented.

## Future Enhancements

- Email and SMS notifications for website downtime.
- Customizable monitoring intervals.
- Advanced historical performance analysis.
- Additional monitoring metrics.
- Improved graphical reports and analytics.

## Project Information

**Project Name:** SitePulse

**Project Title:** Website Availability and Performance Monitoring System

**Project Type:** Web Application / Academic Microproject

**Programming Language:** Python

**Framework:** Flask

**Database:** PostgreSQL

**GitHub:** https://github.com/NNandish07

---

*Developed as an academic microproject to demonstrate website availability monitoring and performance measurement using web technologies.*
