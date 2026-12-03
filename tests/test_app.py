"""Offline verification suite for LifeLink schema, security, validation, and routes.

Note: Live MySQL query/constraint/trigger execution requires a running MySQL Server
and configured .env credentials (tested separately via live integration checks).
"""

from contextlib import contextmanager
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from app import create_app
from db.init_db import split_sql_statements
from utils.security import hash_password, verify_password
from utils.validators import (
    parse_float,
    parse_int,
    parse_iso_date,
    validate_email,
    validate_phone,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class SchemaAndSeedTests(unittest.TestCase):
    def test_schema_contains_expected_six_tables_views_and_trigger(self):
        sql = (PROJECT_ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
        statements = split_sql_statements(sql)
        self.assertGreater(len(statements), 10)

        for table in [
            "CREATE TABLE IF NOT EXISTS blood_groups",
            "CREATE TABLE IF NOT EXISTS users",
            "CREATE TABLE IF NOT EXISTS donors",
            "CREATE TABLE IF NOT EXISTS blood_requests",
            "CREATE TABLE IF NOT EXISTS donations",
            "CREATE TABLE IF NOT EXISTS request_status",
        ]:
            self.assertIn(table, sql)

        self.assertNotIn("CREATE TABLE IF NOT EXISTS recipients", sql)
        self.assertIn("CREATE OR REPLACE VIEW v_available_donors", sql)
        self.assertIn("CREATE OR REPLACE VIEW v_request_summary", sql)
        self.assertIn("CREATE TRIGGER trg_donations_after_insert", sql)

    def test_seed_contains_eight_blood_groups(self):
        seed_sql = (PROJECT_ROOT / "db" / "seed.sql").read_text(encoding="utf-8")
        for bg in ["'A+'", "'A-'", "'B+'", "'B-'", "'AB+'", "'AB-'", "'O+'", "'O-'"]:
            self.assertIn(bg, seed_sql)


class SecurityAndValidationTests(unittest.TestCase):
    def test_password_hashing_and_verification(self):
        hashed = hash_password("StrongPass123")
        self.assertNotEqual(hashed, "StrongPass123")
        self.assertTrue(verify_password(hashed, "StrongPass123"))
        self.assertFalse(verify_password(hashed, "WrongPass"))

    def test_validators(self):
        self.assertTrue(validate_email("donor@example.com"))
        self.assertFalse(validate_email("invalid-email"))
        self.assertTrue(validate_phone("+91 98765-43210"))
        self.assertFalse(validate_phone("123"))
        self.assertEqual(parse_int("25", 18, 65), 25)
        self.assertIsNone(parse_int("17", 18, 65))
        self.assertEqual(parse_float("55.5", 50.0, 250.0), 55.5)
        self.assertIsNone(parse_float("49.9", 50.0, 250.0))
        self.assertIsNotNone(parse_iso_date("2026-12-10"))
        self.assertIsNone(parse_iso_date("10-12-2026"))


class FlaskRoutesAndSecurityTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-secret-key"})
        self.client = self.app.test_client()

    def _set_session(self, user_id: int, role: str, full_name: str = "Test User"):
        with self.client.session_transaction() as sess:
            sess["user_id"] = user_id
            sess["role"] = role
            sess["full_name"] = full_name
            sess["city"] = "Bengaluru"
            sess["_csrf_token"] = "valid-csrf-token"

    def test_home_and_public_pages_render_without_live_db(self):
        with patch("routes.public.check_db_health", return_value=(False, "MySQL stopped")):
            resp = self.client.get("/")
            self.assertEqual(resp.status_code, 200)
            self.assertIn(b"LifeLink", resp.data)
            self.assertIn(b"MySQL stopped", resp.data)

        for path in ["/login", "/admin/login", "/register/recipient"]:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)

    def test_search_masks_phone_for_anonymous_and_reveals_for_authenticated(self):
        mock_bg = [{"blood_group_id": 7, "group_name": "O+"}]
        mock_donors = [
            {
                "donor_id": 1,
                "full_name": "Aarav Sharma",
                "city": "Bengaluru",
                "phone": "9876543210",
                "blood_group": "O+",
                "age": 24,
                "gender": "Male",
                "is_available": 1,
                "last_donation_date": None,
                "total_donations": 2,
            }
        ]
        with patch("routes.public.fetch_all", side_effect=[mock_bg, mock_donors]):
            anon_resp = self.client.get("/search")
            self.assertEqual(anon_resp.status_code, 200)
            self.assertNotIn(b"9876543210", anon_resp.data)
            self.assertIn(b"3210", anon_resp.data)

        self._set_session(2, "recipient", "Kiran")
        with patch("routes.public.fetch_all", side_effect=[mock_bg, mock_donors]):
            auth_resp = self.client.get("/search")
            self.assertEqual(auth_resp.status_code, 200)
            self.assertIn(b"9876543210", auth_resp.data)

    def test_rbac_blocks_unauthorized_roles(self):
        for protected in ["/donor/dashboard", "/recipient/dashboard", "/admin/dashboard"]:
            resp = self.client.get(protected)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/login", resp.headers["Location"])

        self._set_session(1, "donor")
        resp = self.client.get("/admin/dashboard")
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers["Location"], "/")

        self._set_session(2, "recipient")
        resp = self.client.get("/donor/dashboard")
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers["Location"], "/")

    def test_csrf_blocks_post_without_token(self):
        self._set_session(1, "donor")
        resp = self.client.post("/donor/availability", data={"is_available": "0"})
        self.assertEqual(resp.status_code, 400)

    def test_transactional_donor_registration_and_request_submission(self):
        mock_cursor = MagicMock()
        mock_cursor.lastrowid = 10

        @contextmanager
        def fake_transaction():
            yield MagicMock(), mock_cursor

        with self.client.session_transaction() as sess:
            sess["_csrf_token"] = "valid-csrf-token"

        with patch("routes.auth.fetch_all", return_value=[{"blood_group_id": 7, "group_name": "O+"}]), patch(
            "routes.auth.transaction", side_effect=fake_transaction
        ):
            resp = self.client.post(
                "/register/donor",
                data={
                    "csrf_token": "valid-csrf-token",
                    "full_name": "Meera Nair",
                    "email": "meera@example.com",
                    "phone": "9876500000",
                    "city": "Bengaluru",
                    "blood_group_id": "7",
                    "age": "24",
                    "gender": "Female",
                    "weight_kg": "55",
                    "password": "Password123!",
                    "confirm_password": "Password123!",
                },
            )
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/login", resp.headers["Location"])
            self.assertEqual(mock_cursor.execute.call_count, 2)

        # Test recipient request submission transaction (2 inserts: blood_requests + request_status)
        mock_cursor.reset_mock()
        mock_cursor.lastrowid = 42
        self._set_session(5, "recipient", "Kiran")
        with patch("routes.recipient.fetch_all", return_value=[{"blood_group_id": 7, "group_name": "O+"}]), patch(
            "routes.recipient.transaction", side_effect=fake_transaction
        ):
            resp = self.client.post(
                "/recipient/request",
                data={
                    "csrf_token": "valid-csrf-token",
                    "patient_name": "Ramesh",
                    "blood_group_id": "7",
                    "units_required": "2",
                    "urgency": "Urgent",
                    "hospital_name": "City Hospital",
                    "city": "Bengaluru",
                    "contact_phone": "9876543210",
                    "needed_by_date": "2026-12-10",
                },
            )
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/recipient/requests/42", resp.headers["Location"])
            self.assertEqual(mock_cursor.execute.call_count, 2)

    def test_donor_dashboard_profile_and_donations_routes(self):
        self._set_session(1, "donor", "Aarav Sharma")
        mock_profile = {
            "donor_id": 10,
            "user_id": 1,
            "blood_group_id": 7,
            "blood_group": "O+",
            "age": 24,
            "gender": "Male",
            "weight_kg": 68.5,
            "is_available": 1,
            "is_verified": 1,
            "last_donation_date": None,
            "medical_notes": None,
            "full_name": "Aarav Sharma",
            "email": "aarav@lifelink.local",
            "phone": "9800000011",
            "city": "Bengaluru",
        }
        with patch("routes.donor.get_donor_profile", return_value=mock_profile), patch(
            "routes.donor.fetch_one",
            return_value={"total_donations": 1, "total_units": 1, "latest_donation_date": None},
        ), patch("routes.donor.fetch_all", return_value=[]):
            dash = self.client.get("/donor/dashboard")
            self.assertEqual(dash.status_code, 200)
            self.assertIn(b"Donor Dashboard", dash.data)

        with patch("routes.donor.get_donor_profile", return_value=mock_profile), patch(
            "routes.donor.fetch_all", return_value=[{"blood_group_id": 7, "group_name": "O+"}]
        ):
            prof = self.client.get("/donor/profile")
            self.assertEqual(prof.status_code, 200)
            self.assertIn(b"Edit Donor Profile", prof.data)

    def test_admin_dashboard_donors_and_recipients_routes(self):
        self._set_session(99, "admin", "LifeLink Admin")
        with patch(
            "routes.admin.fetch_one",
            return_value={
                "total_donors": 4,
                "available_donors": 3,
                "total_recipients": 1,
                "pending_requests": 1,
                "fulfilled_requests": 0,
                "total_units_donated": 2,
            },
        ), patch("routes.admin.fetch_all", return_value=[]):
            dash = self.client.get("/admin/dashboard")
            self.assertEqual(dash.status_code, 200)
            self.assertIn(b"Administrator Dashboard", dash.data)

        with patch("routes.admin.fetch_all", side_effect=[[{"blood_group_id": 7, "group_name": "O+"}], []]):
            donors_page = self.client.get("/admin/donors")
            self.assertEqual(donors_page.status_code, 200)
            self.assertIn(b"Donor Management", donors_page.data)

        with patch("routes.admin.fetch_all", return_value=[]):
            recipients_page = self.client.get("/admin/recipients")
            self.assertEqual(recipients_page.status_code, 200)
            self.assertIn(b"Recipient Management", recipients_page.data)

    def test_admin_status_update_executes_transaction(self):
        self._set_session(99, "admin", "LifeLink Admin")
        mock_cursor = MagicMock()
        mock_cursor.rowcount = 1

        @contextmanager
        def fake_transaction():
            yield MagicMock(), mock_cursor

        with patch("routes.admin.transaction", side_effect=fake_transaction):
            resp = self.client.post(
                "/admin/requests/5/status",
                data={
                    "csrf_token": "valid-csrf-token",
                    "status": "Approved",
                    "remarks": "Verified hospital slip",
                },
            )
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/admin/dashboard", resp.headers["Location"])
            self.assertEqual(mock_cursor.execute.call_count, 2)


if __name__ == "__main__":
    unittest.main()
