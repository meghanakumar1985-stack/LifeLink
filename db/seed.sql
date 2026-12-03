-- ============================================================================
-- LifeLink – Seed Data
-- Inserts the 8 standard blood groups (idempotent via INSERT IGNORE).
-- Note: Demo user accounts with hashed passwords can be seeded via Python
--       (`python3 db/init_db.py --seed-demo`) so passwords use Werkzeug hashes.
-- ============================================================================

USE lifelink_db;

INSERT IGNORE INTO blood_groups (blood_group_id, group_name, can_donate_to, can_receive_from) VALUES
    (1, 'A+',  'A+, AB+',                 'A+, A-, O+, O-'),
    (2, 'A-',  'A+, A-, AB+, AB-',        'A-, O-'),
    (3, 'B+',  'B+, AB+',                 'B+, B-, O+, O-'),
    (4, 'B-',  'B+, B-, AB+, AB-',        'B-, O-'),
    (5, 'AB+', 'AB+',                     'All blood groups'),
    (6, 'AB-', 'AB+, AB-',                'A-, B-, AB-, O-'),
    (7, 'O+',  'A+, B+, AB+, O+',         'O+, O-'),
    (8, 'O-',  'All blood groups',        'O-');
