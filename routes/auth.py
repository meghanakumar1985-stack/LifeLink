"""Authentication routes: Donor registration, Recipient registration, Login, Logout."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error as MySQLError

from db.connection import fetch_all, fetch_one, transaction
from utils.security import get_csrf_token, hash_password, verify_password
from utils.validators import (
    ALLOWED_GENDERS,
    clean_str,
    parse_float,
    parse_int,
    validate_email,
    validate_phone,
)

auth_bp = Blueprint("auth", __name__)


def redirect_for_role(role: str):
    """Redirect authenticated user to their role-specific dashboard."""
    if role == "admin":
        return redirect(url_for("admin.dashboard"))
    if role == "donor":
        return redirect(url_for("donor.dashboard"))
    return redirect(url_for("recipient.dashboard"))


@auth_bp.route("/register/donor", methods=["GET", "POST"])
def register_donor():
    """Register a new Donor atomically across users and donors tables."""
    blood_groups = []
    try:
        blood_groups = fetch_all("SELECT blood_group_id, group_name FROM blood_groups ORDER BY blood_group_id")
    except MySQLError as exc:
        flash(f"Database unavailable: {exc}", "danger")

    if request.method == "POST":
        full_name = clean_str(request.form.get("full_name"))
        email = clean_str(request.form.get("email")).lower()
        phone = clean_str(request.form.get("phone"))
        city = clean_str(request.form.get("city"))
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        blood_group_id = parse_int(request.form.get("blood_group_id"), 1, 8)
        age = parse_int(request.form.get("age"), 18, 65)
        gender = clean_str(request.form.get("gender"))
        weight_kg = parse_float(request.form.get("weight_kg"), 50.0, 250.0)
        medical_notes = clean_str(request.form.get("medical_notes"))[:255] or None

        errors = []
        if len(full_name) < 2 or len(full_name) > 100:
            errors.append("Full name must be between 2 and 100 characters.")
        if not validate_email(email):
            errors.append("Please enter a valid email address.")
        if not validate_phone(phone):
            errors.append("Phone number must be 7-20 digits/characters.")
        if len(city) < 2 or len(city) > 80:
            errors.append("City must be between 2 and 80 characters.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match.")
        if blood_group_id is None:
            errors.append("Please select a valid blood group.")
        if age is None:
            errors.append("Donor age must be between 18 and 65 (enforced by CHECK constraint).")
        if gender not in ALLOWED_GENDERS:
            errors.append("Please select a valid gender.")
        if weight_kg is None:
            errors.append("Donor weight must be at least 50 kg (enforced by CHECK constraint).")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("auth/register_donor.html", blood_groups=blood_groups, form=request.form)

        pw_hash = hash_password(password)
        try:
            with transaction() as (_conn, cursor):
                cursor.execute(
                    """
                    INSERT INTO users (full_name, email, phone, password_hash, role, city)
                    VALUES (%s, %s, %s, %s, 'donor', %s)
                    """,
                    (full_name, email, phone, pw_hash, city),
                )
                user_id = cursor.lastrowid
                cursor.execute(
                    """
                    INSERT INTO donors (user_id, blood_group_id, age, gender, weight_kg, medical_notes)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (user_id, blood_group_id, age, gender, weight_kg, medical_notes),
                )
            flash("Donor account created successfully! Please log in.", "success")
            return redirect(url_for("auth.login"))
        except MySQLError as exc:
            if getattr(exc, "errno", None) == 1062:
                flash("An account with this email already exists.", "danger")
            else:
                flash(f"Registration failed (transaction rolled back): {exc}", "danger")
            return render_template("auth/register_donor.html", blood_groups=blood_groups, form=request.form)

    return render_template("auth/register_donor.html", blood_groups=blood_groups, form={})


@auth_bp.route("/register/recipient", methods=["GET", "POST"])
def register_recipient():
    """Register a Recipient user (stored in users with role='recipient')."""
    if request.method == "POST":
        full_name = clean_str(request.form.get("full_name"))
        email = clean_str(request.form.get("email")).lower()
        phone = clean_str(request.form.get("phone"))
        city = clean_str(request.form.get("city"))
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        errors = []
        if len(full_name) < 2 or len(full_name) > 100:
            errors.append("Full name must be between 2 and 100 characters.")
        if not validate_email(email):
            errors.append("Please enter a valid email address.")
        if not validate_phone(phone):
            errors.append("Phone number must be 7-20 digits/characters.")
        if len(city) < 2 or len(city) > 80:
            errors.append("City must be between 2 and 80 characters.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("auth/register_recipient.html", form=request.form)

        pw_hash = hash_password(password)
        try:
            with transaction() as (_conn, cursor):
                cursor.execute(
                    """
                    INSERT INTO users (full_name, email, phone, password_hash, role, city)
                    VALUES (%s, %s, %s, %s, 'recipient', %s)
                    """,
                    (full_name, email, phone, pw_hash, city),
                )
            flash("Recipient account created successfully! Please log in.", "success")
            return redirect(url_for("auth.login"))
        except MySQLError as exc:
            if getattr(exc, "errno", None) == 1062:
                flash("An account with this email already exists.", "danger")
            else:
                flash(f"Registration failed: {exc}", "danger")
            return render_template("auth/register_recipient.html", form=request.form)

    return render_template("auth/register_recipient.html", form={})


@auth_bp.route("/login", methods=["GET", "POST"])
@auth_bp.route("/admin/login", methods=["GET", "POST"])
def login():
    """Authenticate Donor, Recipient, or Admin accounts."""
    is_admin_portal = request.path == "/admin/login"

    if "user_id" in session:
        return redirect_for_role(session.get("role", "recipient"))

    if request.method == "POST":
        email = clean_str(request.form.get("email")).lower()
        password = request.form.get("password") or ""

        if not email or not password:
            flash("Email and password are required.", "danger")
            return render_template("auth/login.html", is_admin_portal=is_admin_portal)

        try:
            user = fetch_one(
                """
                SELECT user_id, full_name, email, password_hash, role, city, is_active
                FROM users
                WHERE email = %s
                """,
                (email,),
            )
        except MySQLError as exc:
            flash(f"Database error during login: {exc}", "danger")
            return render_template("auth/login.html", is_admin_portal=is_admin_portal)

        if not user or not verify_password(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", is_admin_portal=is_admin_portal)

        if not user["is_active"]:
            flash("This account has been deactivated by an administrator.", "danger")
            return render_template("auth/login.html", is_admin_portal=is_admin_portal)

        if is_admin_portal and user["role"] != "admin":
            flash("Admin credentials required for the Admin portal.", "danger")
            return render_template("auth/login.html", is_admin_portal=True)

        session.clear()
        session["user_id"] = user["user_id"]
        session["full_name"] = user["full_name"]
        session["role"] = user["role"]
        session["city"] = user["city"]
        get_csrf_token()

        flash(f"Welcome back, {user['full_name']}!", "success")
        return redirect_for_role(user["role"])

    return render_template("auth/login.html", is_admin_portal=is_admin_portal)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Clear user session safely."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("public.index"))
