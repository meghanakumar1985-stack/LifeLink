-- ============================================================================
-- LifeLink – Academic DBMS SQL Demonstration Queries
-- Demonstrates SELECT, WHERE, ORDER BY, GROUP BY, HAVING, INNER JOIN,
-- LEFT JOIN, Subqueries, Aggregate Functions (COUNT, SUM, AVG), and Views.
-- ============================================================================

USE lifelink_db;

-- 1. INNER JOIN + WHERE + ORDER BY: Search available, verified donors
SELECT
    d.donor_id,
    u.full_name,
    bg.group_name AS blood_group,
    u.city,
    d.age,
    d.last_donation_date
FROM donors d
INNER JOIN users u ON d.user_id = u.user_id
INNER JOIN blood_groups bg ON d.blood_group_id = bg.blood_group_id
WHERE u.is_active = 1
  AND d.is_available = 1
  AND d.is_verified = 1
ORDER BY bg.group_name ASC, u.city ASC;

-- 2. LEFT JOIN + GROUP BY + COUNT + SUM: Donor inventory summary by blood group
SELECT
    bg.group_name,
    COUNT(d.donor_id) AS total_donors,
    COALESCE(SUM(CASE WHEN d.is_available = 1 AND u.is_active = 1 THEN 1 ELSE 0 END), 0) AS available_donors
FROM blood_groups bg
LEFT JOIN donors d ON bg.blood_group_id = d.blood_group_id
LEFT JOIN users u ON d.user_id = u.user_id
GROUP BY bg.blood_group_id, bg.group_name
ORDER BY bg.blood_group_id;

-- 3. GROUP BY + HAVING + Aggregate SUM/COUNT: Blood groups with high pending demand
SELECT
    bg.group_name,
    COUNT(br.request_id) AS open_requests,
    SUM(br.units_required) AS total_units_requested,
    ROUND(AVG(br.units_required), 2) AS avg_units_per_request
FROM blood_requests br
INNER JOIN blood_groups bg ON br.blood_group_id = bg.blood_group_id
WHERE br.current_status IN ('Pending', 'Approved')
GROUP BY bg.blood_group_id, bg.group_name
HAVING SUM(br.units_required) >= 1
ORDER BY total_units_requested DESC;

-- 4. Subquery (Correlated / Scalar): Donors whose donation count exceeds the average
SELECT
    u.full_name,
    bg.group_name,
    (SELECT COUNT(*) FROM donations dn WHERE dn.donor_id = d.donor_id) AS donation_count
FROM donors d
INNER JOIN users u ON d.user_id = u.user_id
INNER JOIN blood_groups bg ON d.blood_group_id = bg.blood_group_id
WHERE (SELECT COUNT(*) FROM donations dn WHERE dn.donor_id = d.donor_id) >= (
    SELECT COALESCE(AVG(donor_cnt), 0)
    FROM (
        SELECT COUNT(*) AS donor_cnt
        FROM donations
        GROUP BY donor_id
    ) AS donor_totals
);

-- 5. LEFT JOIN + Audit History: Recipient requests with latest status timestamp
SELECT
    br.request_id,
    u.full_name AS recipient_name,
    bg.group_name,
    br.patient_name,
    br.current_status,
    COUNT(rs.status_id) AS status_updates_count,
    MAX(rs.changed_at) AS last_updated_at
FROM blood_requests br
INNER JOIN users u ON br.recipient_id = u.user_id
INNER JOIN blood_groups bg ON br.blood_group_id = bg.blood_group_id
LEFT JOIN request_status rs ON br.request_id = rs.request_id
GROUP BY br.request_id, u.full_name, bg.group_name, br.patient_name, br.current_status
ORDER BY br.created_at DESC;

-- 6. Querying the DBMS View
SELECT * FROM v_available_donors WHERE is_available = 1;
