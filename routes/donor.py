"""Donor routes: dashboard, availability toggle, profile editing, and donation history."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error as MySQLError

from db.connection import fetch_all, fetch_one, transaction
from utils.security import role_required
from utils.validators import (
    ALLOWED_GENDERS,
    clean_str,
    parse_float,
    parse_int,
    parse_iso_date,
    validate_phone,
)

donor_bp = Blueprint("donor", __name__, url_prefix="/donor")


def get_donor_profile(user_id: int):
    """Fetch joined user + donor + blood_group profile."""
    return fetch_one(
        """
        SELECT
            d.donor_id,
            d.user_id,
            d.blood_group_id,
            bg.group_name AS blood_group,
            d.age,
            d.gender,
            d.weight_kg,
            d.is_available,
            d.is_verified,
            d.last_donation_date,
            d.medical_notes,
            u.full_name,
            u.email,
            u.phone,
            u.city
        FROM donors d
        INNER JOIN users u ON d.user_id = u.user_id
        INNER JOIN blood_groups bg ON d.blood_group_id = bg.blood_group_id
        WHERE u.user_id = %s
        """,
        (user_id,),
    )


@donor_bp.route("/dashboard")
@role_required("donor")
def dashboard():
    """Donor dashboard with profile, aggregate donation stats, and matching open requests."""
    user_id = session["user_id"]
    profile = get_donor_profile(user_id)
    if not profile:
        flash("Donor profile not found.", "danger")
        return redirect(url_for("public.index"))

    stats = fetch_one(
        """
        SELECT
            COUNT(*) AS total_donations,
            COALESCE(SUM(units_donated), 0) AS total_units,
            MAX(donation_date) AS latest_donation_date
        FROM donations
        WHERE donor_id = %s
        """,
        (profile["donor_id"],),
    )

    recent_donations = fetch_all(
        """
        SELECT
            dn.donation_id,
            dn.donation_date,
            dn.units_donated,
            dn.donation_center,
            dn.remarks,
            br.patient_name
        FROM donations dn
        LEFT JOIN blood_requests br ON dn.request_id = br.request_id
        WHERE dn.donor_id = %s
        ORDER BY dn.donation_date DESC, dn.donation_id DESC
        LIMIT 5
        """,
        (profile["donor_id"],),
    )

    matching_requests = fetch_all(
        """
        SELECT
            br.request_id,
            br.patient_name,
            br.units_required,
            br.urgency,
            br.hospital_name,
            br.city,
            br.needed_by_date,
            br.current_status,
            bg.group_name AS blood_group
        FROM blood_requests br
        INNER JOIN blood_groups bg ON br.blood_group_id = bg.blood_group_id
        WHERE br.blood_group_id = %s
          AND br.current_status IN ('Pending', 'Approved')
        ORDER BY FIELD(br.urgency, 'Critical', 'Urgent', 'Normal'), br.needed_by_date ASC
        LIMIT 6
        """,
        (profile["blood_group_id"],),
    )

    return render_template(
        "donor/dashboard.html",
        profile=profile,
        stats=stats or {"total_donations": 0, "total_units": 0, "latest_donation_date": None},
        recent_donations=recent_donations,
        matching_requests=matching_requests,
    )


@donor_bp.route("/availability", methods=["POST"])
@role_required("donor")
def update_availability():
    """Toggle or set donor availability status in the donors table."""
    user_id = session["user_id"]
    desired = request.form.get("is_available")
    new_status = 1 if desired == "1" else 0

    try:
        with transaction() as (_conn, cursor):
            cursor.execute(
                "UPDATE donors SET is_available = %s WHERE user_id = %s",
                (new_status, user_id),
            )
        label = "Available" if new_status == 1 else "Unavailable"
        flash(f"Your donor availability has been updated to: {label}.", "success")
    except MySQLError as exc:
        flash(f"Failed to update availability: {exc}", "danger")

    return redirect(url_for("donor.dashboard"))


@donor_bp.route("/profile", methods=["GET", "POST"])
@role_required("donor")
def edit_profile():
    """Edit donor personal & medical details atomically across users and donors."""
    user_id = session["user_id"]
    profile = get_donor_profile(user_id)
    if not profile:
        flash("Donor profile not found.", "danger")
        return redirect(url_for("public.index"))

    blood_groups = fetch_all("SELECT blood_group_id, group_name FROM blood_groups ORDER BY blood_group_id")

    if request.method == "POST":
        full_name = clean_str(request.form.get("full_name"))
        phone = clean_str(request.form.get("phone"))
        city = clean_str(request.form.get("city"))
        blood_group_id = parse_int(request.form.get("blood_group_id"), 1, 8)
        age = parse_int(request.form.get("age"), 18, 65)
        gender = clean_str(request.form.get("gender"))
        weight_kg = parse_float(request.form.get("weight_kg"), 50.0, 250.0)
        medical_notes = clean_str(request.form.get("medical_notes"))[:255] or None

        errors = []
        if len(full_name) < 2 or len(full_name) > 100:
            errors.append("Full name must be between 2 and 100 characters.")
        if not validate_phone(phone):
            errors.append("Phone number must be 7-20 valid characters.")
        if len(city) < 2 or len(city) > 80:
            errors.append("City must be between 2 and 80 characters.")
        if blood_group_id is None:
            errors.append("Select a valid blood group.")
        if age is None:
            errors.append("Age must be between 18 and 65.")
        if gender not in ALLOWED_GENDERS:
            errors.append("Select a valid gender.")
        if weight_kg is None:
            errors.append("Weight must be at least 50 kg.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("donor/profile.html", profile=profile, blood_groups=blood_groups)

        try:
            with transaction() as (_conn, cursor):
                cursor.execute(
                    """
                    UPDATE users
                    SET full_name = %s, phone = %s, city = %s
                    WHERE user_id = %s
                    """,
                    (full_name, phone, city, user_id),
                )
                cursor.execute(
                    """
                    UPDATE donors
                    SET blood_group_id = %s, age = %s, gender = %s, weight_kg = %s, medical_notes = %s
                    WHERE user_id = %s
                    """,
                    (blood_group_id, age, gender, weight_kg, medical_notes, user_id),
                )
            session["full_name"] = full_name
            session["city"] = city
            flash("Donor profile updated successfully.", "success")
            return redirect(url_for("donor.dashboard"))
        except MySQLError as exc:
            flash(f"Profile update failed (rolled back): {exc}", "danger")

    return render_template("donor/profile.html", profile=profile, blood_groups=blood_groups)


@donor_bp.route("/donations", methods=["GET", "POST"])
@role_required("donor")
def donation_history():
    """View full donation history and optionally log a new donation record."""
    user_id = session["user_id"]
    profile = get_donor_profile(user_id)
    if not profile:
        flash("Donor profile not found.", "danger")
        return redirect(url_for("public.index"))

    if request.method == "POST":
        donation_date = parse_iso_date(request.form.get("donation_date"))
        units_donated = parse_int(request.form.get("units_donated"), 1, 2)
        donation_center = clean_str(request.form.get("donation_center"))
        remarks = clean_str(request.form.get("remarks"))[:255] or None

        errors = []
        if donation_date is None:
            errors.append("Please enter a valid donation date (YYYY-MM-DD).")
        if units_donated is None:
            errors.append("Units donated must be 1 or 2.")
        if len(donation_center) < 2 or len(donation_center) > 150:
            errors.append("Donation center name must be between 2 and 150 characters.")

        if errors:
            for err in errors:
                flash(err, "danger")
        else:
            try:
                with transaction() as (_conn, cursor):
                    cursor.execute(
                        """
                        INSERT INTO donations
                            (donor_id, donation_date, units_donated, donation_center, remarks, recorded_by)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            profile["donor_id"],
                            donation_date,
                            units_donated,
                            donation_center,
                            remarks,
                            user_id,
                        ),
                    )
                flash("Donation record saved. Last donation date updated via database trigger.", "success")
                return redirect(url_for("donor.donation_history"))
            except MySQLError as exc:
                flash(f"Could not save donation record: {exc}", "danger")

    donations = fetch_all(
        """
        SELECT
            dn.donation_id,
            dn.donation_date,
            dn.units_donated,
            dn.donation_center,
            dn.remarks,
            dn.created_at,
            br.request_id,
            br.patient_name,
            u.full_name AS recorded_by_name
        FROM donations dn
        LEFT JOIN blood_requests br ON dn.request_id = br.request_id
        LEFT JOIN users u ON dn.recorded_by = u.user_id
        WHERE dn.donor_id = %s
        ORDER BY dn.donation_date DESC, dn.donation_id DESC
        """,
        (profile["donor_id"],),
    )
    summary = fetch_one(
        """
        SELECT
            COUNT(*) AS total_count,
            COALESCE(SUM(units_donated), 0) AS total_units
        FROM donations
        WHERE donor_id = %s
        """,
        (profile["donor_id"],),
    )

    return render_template(
        "donor/donations.html",
        profile=profile,
        donations=donations,
        summary=summary or {"total_count": 0, "total_units": 0},
    )
