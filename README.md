# Website Uptime & Performance Monitor

A Python Flask-based web application for monitoring website availability, measuring response time, and maintaining monitoring history.

## Features

- Monitors 15 predefined public websites for registered users.
- Checks public HTTP/HTTPS URLs on demand.
- Supports custom website URL monitoring.
- Provides registered-user login and registration.
- Offers guest access without account registration.
- Displays website UP/DOWN status, HTTP status codes, and response time.
- Provides temporary monitoring for guest users.
- Stores registered-user monitoring records in PostgreSQL.
- Displays uptime statistics, response-time charts, and monitoring history.
- Supports CSV export and a JSON summary endpoint.
- Provides an online dashboard accessible through a web browser.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend programming |
| Flask | Web application framework |
| HTML and CSS | User interface |
| Requests | HTTP/HTTPS monitoring |
| PostgreSQL | Database |
| Neon | Hosted database |
| Render | Application deployment |

## Application Architecture

The application follows a client-server architecture. Users access the web interface through a browser. The Flask backend processes requests and performs website monitoring. Registered-user monitoring records are stored in Neon PostgreSQL, while guest monitoring data is maintained temporarily.

## Live Application

https://website-uptime-monitoring-nandish.onrender.com

## Run Locally

### 1. Clone the repository

```bash
git clone https://github.com/NNandish07/website_uptime_and_performance_monitor.git
cd website_uptime_and_performance_monitor
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

### 3. Activate the environment

Windows:

```bash
venv\Scripts\activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure environment variables

Configure the required `DATABASE_URL` and `SECRET_KEY` values before running the application.

### 6. Start the application

```bash
python app.py
```

Open the application at:

http://127.0.0.1:5000

## Repository Structure

```text
website_uptime_and_performance_monitor/
│
├── app.py
├── requirements.txt
├── README.md
└── .gitignore
```

## Deployment

The application is hosted on Render, with Neon PostgreSQL used for persistent registered-user data storage.
