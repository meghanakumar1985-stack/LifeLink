# LifeLink – Blood Donor Management System

A database-centric college DBMS mini project built with **MySQL**, **Python (Flask)**, and **HTML/CSS/JavaScript**, designed to demonstrate relational database architecture, normalization, constraints, transactions, and SQL operations.

## Tech Stack

- **Database:** MySQL (managed via MySQL Workbench / CLI)
- **Backend:** Python 3.11, Flask 3.1.3, `mysql-connector-python`
- **Frontend:** HTML, CSS, JavaScript

## Planned Database Schema (`lifelink_db`)

1. `users` — Donor, recipient, and admin accounts (role-based access)
2. `blood_groups` — Reference table for the 8 blood groups
3. `donors` — Donor-specific profiles and availability
4. `blood_requests` — Blood requests submitted by recipients
5. `donations` — Recorded blood donations
6. `request_status` — Status change history for blood requests

## Project Status

- [x] Workspace and GitHub repository initialized
- [ ] Phase 0: Start MySQL Server & verify/create `lifelink_db` schema
- [ ] Phase 1: Core Flask + MySQL connection, security, and base templates
- [ ] Phase 2: Baseline registration, login, search, request & admin tracking
- [ ] Phase 3: Incremental modules (availability, profile edit, donation history, admin donor/recipient management)
- [ ] Phase 4: Validation, testing, and academic documentation (ER, DFD, Normalization, Viva Q&A)

## Local Setup (Preview)

1. Copy `.env.example` to `.env` and set your local MySQL credentials and `SECRET_KEY`.
2. Ensure MySQL Server is running on `127.0.0.1:3306`.
3. Application and schema setup instructions will be updated as each phase is completed.
