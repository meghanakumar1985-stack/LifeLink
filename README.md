# LifeLink – Blood Donor Management System

**LifeLink** is a database-centric college DBMS mini project built with **MySQL**, **Python (Flask)**, and **HTML/CSS/JavaScript**. The project prioritizes relational database design, normalization, referential integrity, SQL operations, transactions, and secure Flask–MySQL connectivity.

## Core Objectives

- Demonstrate practical **Relational Database Management System (RDBMS)** concepts through a working web application.
- Enforce data integrity using primary keys, foreign keys, `UNIQUE`, `NOT NULL`, and `CHECK` constraints.
- Apply **1NF, 2NF, and 3NF** normalization across the `lifelink_db` schema.
- Showcase parameterized SQL CRUD operations, multi-table `JOIN`s, subqueries, `GROUP BY` / `HAVING`, aggregate functions, indexing, and ACID transactions.

## Technology Stack

- **Database:** MySQL (managed via MySQL Workbench / CLI)
- **Backend:** Python 3.11, Flask 3.1.3, `mysql-connector-python`
- **Frontend:** HTML, CSS, JavaScript

## User Roles

1. **Donor** — Register, manage availability, edit profile, and view donation history.
2. **Recipient** — Register, search eligible donors, submit blood requests, and track request status.
3. **Administrator** — Manage donors, recipients, and blood requests with full status audit history.

## Planned Database Schema (`lifelink_db`)

| Table | Purpose |
| :--- | :--- |
| `users` | Stores donor, recipient, and admin accounts (`role` differentiates accounts) |
| `blood_groups` | Reference table for the 8 standard blood groups |
| `donors` | Stores donor-specific profile and availability details |
| `blood_requests` | Stores blood requests submitted by recipients |
| `donations` | Stores completed donation records linked to donors |
| `request_status` | Maintains request status change history |

## Project Structure

```text
LifeLink/
├── db/              # Database connection helper, schema.sql, seed.sql, demo SQL queries
├── routes/          # Flask route modules / blueprints (auth, donor, recipient, admin, public)
├── templates/       # Jinja2 HTML templates
├── static/
│   ├── css/         # Stylesheets
│   └── js/          # Client-side JavaScript
├── tests/           # Database integrity, transaction, and route tests
├── docs/            # ER diagram, DFD Level 0 & 1, Use Case, Architecture, Normalization, Viva Q&A
├── .env.example     # Environment variable template (never commit .env)
├── .gitignore       # Python, virtualenv, secret, and OS exclusions
├── requirements.txt # Python package dependencies
└── README.md        # Project documentation
```

## Local Setup

1. Create and activate a virtual environment (or use your configured Python 3.11 environment):
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your local `SECRET_KEY` and MySQL credentials:
   ```bash
   cp .env.example .env
   ```
   *(Never commit `.env` or hardcode database passwords in source files.)*
3. Ensure MySQL Server is running locally on `127.0.0.1:3306`.

## Development Roadmap

- [x] Git & GitHub repository setup with initial project structure
- [ ] Phase 0: Start MySQL Server & verify/create `lifelink_db` schema
- [ ] Phase 1: Core Flask–MySQL connectivity, security baseline, and base UI templates
- [ ] Phase 2: Baseline registration, login, donor search, request submission, and admin tracking
- [ ] Phase 3: Incremental modules (availability, profile edit, donation history, admin donor/recipient management)
- [ ] Phase 4: Validation, testing, and academic documentation deliverables

## Deploying (Vercel + hosted MySQL)

Vercel runs the Flask app (it finds `app` in `app.py`); the MySQL database must be hosted elsewhere (e.g. Railway MySQL or Aiven MySQL), with public connections allowed.

1. Create the hosted MySQL database and copy its connection URL (`mysql://user:password@host:port/database`).
2. Create the tables once from your own computer: put `MYSQL_URL=...` (and `DB_SSL=true` if the host needs TLS) in `.env`, then run
   `pip install -r requirements.txt` and `python3 -m db.init_db`.
3. On [vercel.com](https://vercel.com): **Add New → Project → Import** the `LifeLink` repo (framework preset: Flask/Other, no build settings needed).
4. Under **Environment Variables** add `MYSQL_URL`, `SECRET_KEY` (long random string), `FLASK_ENV=production`, and `DB_SSL=true` if needed. Deploy.

Static files are in `public/static/` so Vercel serves them from its CDN.

## Deploying (Railway)

Alternatively, `railway.json` and `Procfile` let Railway run both the app and MySQL: deploy the repo, add a MySQL database, set `MYSQL_URL=${{MySQL.MYSQL_URL}}`, `SECRET_KEY`, `FLASK_ENV=production`, and generate a domain. `python -m db.init_db` runs before each deploy.
