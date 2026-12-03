-- ============================================================================
-- LifeLink – Blood Donor Management System
-- Normalized 3NF Relational Database Schema (MySQL 8+)
-- ============================================================================
-- Design highlights:
--   1. Six core tables: blood_groups, users, donors, blood_requests,
--      donations, request_status.
--   2. Recipients are identified via users.role = 'recipient' (no redundant table).
--   3. Donors have a 1:1 relationship with users (UNIQUE user_id FK).
--   4. Referential integrity uses ON DELETE RESTRICT on critical history tables
--      (blood_requests, donations) to prevent accidental loss of audit data.
--   5. CHECK, UNIQUE, NOT NULL constraints, composite indexes, views, and a
--      trigger enforce domain rules at the DBMS layer.
-- ============================================================================

CREATE DATABASE IF NOT EXISTS lifelink_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE lifelink_db;

-- ----------------------------------------------------------------------------
-- 1. blood_groups: Reference lookup for the 8 standard ABO/Rh blood groups
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS blood_groups (
    blood_group_id INT AUTO_INCREMENT PRIMARY KEY,
    group_name VARCHAR(5) NOT NULL,
    can_donate_to VARCHAR(50) NOT NULL,
    can_receive_from VARCHAR(50) NOT NULL,
    CONSTRAINT uq_blood_groups_name UNIQUE (group_name),
    CONSTRAINT chk_blood_groups_name CHECK (
        group_name IN ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-')
    )
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 2. users: Stores Donor, Recipient, and Administrator accounts
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(120) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('donor', 'recipient', 'admin') NOT NULL,
    city VARCHAR(80) NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT chk_users_active CHECK (is_active IN (0, 1))
) ENGINE=InnoDB;

CREATE INDEX idx_users_role ON users (role);
CREATE INDEX idx_users_city ON users (city);
CREATE INDEX idx_users_active ON users (is_active);

-- ----------------------------------------------------------------------------
-- 3. donors: Donor-specific profile (1:1 with users, M:1 with blood_groups)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS donors (
    donor_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    blood_group_id INT NOT NULL,
    age INT NOT NULL,
    gender ENUM('Male', 'Female', 'Other') NOT NULL,
    weight_kg DECIMAL(5, 2) NOT NULL,
    is_available TINYINT(1) NOT NULL DEFAULT 1,
    is_verified TINYINT(1) NOT NULL DEFAULT 1,
    last_donation_date DATE NULL,
    medical_notes VARCHAR(255) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_donors_user UNIQUE (user_id),
    CONSTRAINT chk_donors_age CHECK (age BETWEEN 18 AND 65),
    CONSTRAINT chk_donors_weight CHECK (weight_kg >= 50.00),
    CONSTRAINT chk_donors_available CHECK (is_available IN (0, 1)),
    CONSTRAINT chk_donors_verified CHECK (is_verified IN (0, 1)),
    CONSTRAINT fk_donors_user FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_donors_blood_group FOREIGN KEY (blood_group_id)
        REFERENCES blood_groups (blood_group_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE INDEX idx_donors_search ON donors (blood_group_id, is_available, is_verified);

-- ----------------------------------------------------------------------------
-- 4. blood_requests: Blood requests submitted by recipient users
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS blood_requests (
    request_id INT AUTO_INCREMENT PRIMARY KEY,
    recipient_id INT NOT NULL,
    blood_group_id INT NOT NULL,
    patient_name VARCHAR(100) NOT NULL,
    units_required INT NOT NULL,
    urgency ENUM('Normal', 'Urgent', 'Critical') NOT NULL DEFAULT 'Normal',
    hospital_name VARCHAR(150) NOT NULL,
    city VARCHAR(80) NOT NULL,
    contact_phone VARCHAR(20) NOT NULL,
    needed_by_date DATE NOT NULL,
    current_status ENUM('Pending', 'Approved', 'Fulfilled', 'Rejected', 'Cancelled')
        NOT NULL DEFAULT 'Pending',
    notes VARCHAR(255) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT chk_requests_units CHECK (units_required BETWEEN 1 AND 10),
    CONSTRAINT fk_requests_recipient FOREIGN KEY (recipient_id)
        REFERENCES users (user_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT fk_requests_blood_group FOREIGN KEY (blood_group_id)
        REFERENCES blood_groups (blood_group_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE INDEX idx_requests_recipient ON blood_requests (recipient_id);
CREATE INDEX idx_requests_status_urgency ON blood_requests (current_status, urgency);
CREATE INDEX idx_requests_bg_city ON blood_requests (blood_group_id, city);

-- ----------------------------------------------------------------------------
-- 5. donations: Recorded blood donations (M:1 with donors, optional M:1 request)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS donations (
    donation_id INT AUTO_INCREMENT PRIMARY KEY,
    donor_id INT NOT NULL,
    request_id INT NULL,
    donation_date DATE NOT NULL,
    units_donated INT NOT NULL DEFAULT 1,
    donation_center VARCHAR(150) NOT NULL,
    remarks VARCHAR(255) NULL,
    recorded_by INT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_donations_units CHECK (units_donated BETWEEN 1 AND 2),
    CONSTRAINT fk_donations_donor FOREIGN KEY (donor_id)
        REFERENCES donors (donor_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT fk_donations_request FOREIGN KEY (request_id)
        REFERENCES blood_requests (request_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT fk_donations_recorded_by FOREIGN KEY (recorded_by)
        REFERENCES users (user_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE INDEX idx_donations_donor_date ON donations (donor_id, donation_date);
CREATE INDEX idx_donations_date ON donations (donation_date);

-- ----------------------------------------------------------------------------
-- 6. request_status: Audit log / history of status transitions per request
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS request_status (
    status_id INT AUTO_INCREMENT PRIMARY KEY,
    request_id INT NOT NULL,
    status ENUM('Pending', 'Approved', 'Fulfilled', 'Rejected', 'Cancelled') NOT NULL,
    changed_by INT NULL,
    remarks VARCHAR(255) NULL,
    changed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_status_request FOREIGN KEY (request_id)
        REFERENCES blood_requests (request_id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_status_changed_by FOREIGN KEY (changed_by)
        REFERENCES users (user_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE INDEX idx_request_status_req_time ON request_status (request_id, changed_at);

-- ----------------------------------------------------------------------------
-- Views: Reusable normalized projections for donor search and request summary
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_available_donors AS
SELECT
    d.donor_id,
    u.user_id,
    u.full_name,
    u.city,
    u.phone,
    bg.blood_group_id,
    bg.group_name AS blood_group,
    d.age,
    d.gender,
    d.weight_kg,
    d.is_available,
    d.is_verified,
    d.last_donation_date,
    COUNT(dn.donation_id) AS total_donations
FROM donors d
INNER JOIN users u ON d.user_id = u.user_id
INNER JOIN blood_groups bg ON d.blood_group_id = bg.blood_group_id
LEFT JOIN donations dn ON d.donor_id = dn.donor_id
WHERE u.is_active = 1
  AND u.role = 'donor'
GROUP BY
    d.donor_id, u.user_id, u.full_name, u.city, u.phone,
    bg.blood_group_id, bg.group_name, d.age, d.gender,
    d.weight_kg, d.is_available, d.is_verified, d.last_donation_date;

CREATE OR REPLACE VIEW v_request_summary AS
SELECT
    br.request_id,
    br.patient_name,
    bg.blood_group_id,
    bg.group_name AS blood_group,
    br.units_required,
    br.urgency,
    br.hospital_name,
    br.city,
    br.contact_phone,
    br.needed_by_date,
    br.current_status,
    br.created_at,
    u.user_id AS recipient_id,
    u.full_name AS recipient_name,
    u.email AS recipient_email
FROM blood_requests br
INNER JOIN users u ON br.recipient_id = u.user_id
INNER JOIN blood_groups bg ON br.blood_group_id = bg.blood_group_id;

-- ----------------------------------------------------------------------------
-- Trigger: Keep donors.last_donation_date synchronized on new donations
-- ----------------------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_donations_after_insert;
DELIMITER $$
CREATE TRIGGER trg_donations_after_insert
AFTER INSERT ON donations
FOR EACH ROW
BEGIN
    UPDATE donors
    SET last_donation_date = GREATEST(
        COALESCE(last_donation_date, NEW.donation_date),
        NEW.donation_date
    )
    WHERE donor_id = NEW.donor_id;
END$$
DELIMITER ;
