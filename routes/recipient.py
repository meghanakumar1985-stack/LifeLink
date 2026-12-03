"""Recipient routes: dashboard, blood request submission, and status tracking."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error as MySQLError

from db.connection import fetch_all, fetch_one, transaction
from utils.security import role_required
from utils.validators import (
    ALLOWED_URGENCIES,
    clean_str,
    parse_int,
    parse_iso_date,
    validate_phone,
)

recipient_bp = Blueprint("recipient", __name__, url_prefix="/recipient")


@recipient_bp.route("/dashboard")
@role_required("recipient")
def dashboard():
    """Recipient dashboard listing all submitted requests and status summary."""
    user_id = session["user_id"]
    requests_list = fetch_all(
        """
        SELECT
            br.request_id,
            br.patient_name,
            bg.group_name AS blood_group,
            br.units_required,
            br.urgency,
            br.hospital_name,
            br.city,
            br.needed_by_date,
            br.current_status,
            br.created_at,
            COUNT(rs.status_id) AS status_updates
        FROM blood_requests br
        INNER JOIN blood_groups bg ON br.blood_group_id = bg.blood_group_id
        LEFT JOIN request_status rs ON br.request_id = rs.request_id
        WHERE br.recipient_id = %s
        GROUP BY
            br.request_id, br.patient_name, bg.group_name, br.units_required,
            br.urgency, br.hospital_name, br.city, br.needed_by_date,
            br.current_status, br.created_at
        ORDER BY br.created_at DESC
        """,
        (user_id,),
    )

    counts_rows = fetch_all(
        """
        SELECT current_status, COUNT(*) AS cnt
        FROM blood_requests
        WHERE recipient_id = %s
        GROUP BY current_status
        """,
        (user_id,),
    )
    status_counts = {row["current_status"]: row["cnt"] for row in counts_rows}

    return render_template(
        "recipient/dashboard.html",
        requests_list=requests_list,
        status_counts=status_counts,
    )


@recipient_bp.route("/request", methods=["GET", "POST"])
@role_required("recipient")
def submit_request():
    """Submit a blood request + initial Pending history row in an ACID transaction."""
    blood_groups = fetch_all("SELECT blood_group_id, group_name FROM blood_groups ORDER BY blood_group_id")

    if request.method == "POST":
        user_id = session["user_id"]
        patient_name = clean_str(request.form.get("patient_name"))
        blood_group_id = parse_int(request.form.get("blood_group_id"), 1, 8)
        units_required = parse_int(request.form.get("units_required"), 1, 10)
        urgency = clean_str(request.form.get("urgency"))
        hospital_name = clean_str(request.form.get("hospital_name"))
        city = clean_str(request.form.get("city"))
        contact_phone = clean_str(request.form.get("contact_phone"))
        needed_by_date = parse_iso_date(request.form.get("needed_by_date"))
        notes = clean_str(request.form.get("notes"))[:255] or None

        errors = []
        if len(patient_name) < 2 or len(patient_name) > 100:
            errors.append("Patient name must be between 2 and 100 characters.")
        if blood_group_id is None:
            errors.append("Select a valid blood group.")
        if units_required is None:
            errors.append("Units required must be between 1 and 10.")
        if urgency not in ALLOWED_URGENCIES:
            errors.append("Select a valid urgency level.")
        if len(hospital_name) < 2 or len(hospital_name) > 150:
            errors.append("Hospital name must be between 2 and 150 characters.")
        if len(city) < 2 or len(city) > 80:
            errors.append("City must be between 2 and 80 characters.")
        if not validate_phone(contact_phone):
            errors.append("Contact phone must be 7-20 valid characters.")
        if needed_by_date is None:
            errors.append("Please provide a valid needed-by date (YYYY-MM-DD).")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "recipient/submit_request.html",
                blood_groups=blood_groups,
                form=request.form,
            )

        try:
            with transaction() as (_conn, cursor):
                cursor.execute(
                    """
                    INSERT INTO blood_requests
                        (recipient_id, blood_group_id, patient_name, units_required, urgency,
                         hospital_name, city, contact_phone, needed_by_date, current_status, notes)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Pending', %s)
                    """,
                    (
                        user_id,
                        blood_group_id,
                        patient_name,
                        units_required,
                        urgency,
                        hospital_name,
                        city,
                        contact_phone,
                        needed_by_date,
                        notes,
                    ),
                )
                request_id = cursor.lastrowid
                cursor.execute(
                    """
                    INSERT INTO request_status (request_id, status, changed_by, remarks)
                    VALUES (%s, 'Pending', %s, %s)
                    """,
                    (request_id, user_id, "Blood request submitted by recipient."),
                )
            flash(f"Blood request #{request_id} submitted and logged.", "success")
            return redirect(url_for("recipient.track_request", request_id=request_id))
        except MySQLError as exc:
            flash(f"Failed to submit blood request (rolled back): {exc}", "danger")
            return render_template(
                "recipient/submit_request.html",
                blood_groups=blood_groups,
                form=request.form,
            )

    return render_template("recipient/submit_request.html", blood_groups=blood_groups, form={})


@recipient_bp.route("/requests/<int:request_id>")
@role_required("recipient")
def track_request(request_id: int):
    """Track a single blood request and its full status audit history."""
    user_id = session["user_id"]
    req = fetch_one(
        """
        SELECT
            br.*,
            bg.group_name AS blood_group
        FROM blood_requests br
        INNER JOIN blood_groups bg ON br.blood_group_id = bg.blood_group_id
        WHERE br.request_id = %s AND br.recipient_id = %s
        """,
        (request_id, user_id),
    )
    if not req:
        flash("Blood request not found or access denied.", "danger")
        return redirect(url_for("recipient.dashboard"))

    history = fetch_all(
        """
        SELECT
            rs.status_id,
            rs.status,
            rs.remarks,
            rs.changed_at,
            u.full_name AS changed_by_name,
            u.role AS changed_by_role
        FROM request_status rs
        LEFT JOIN users u ON rs.changed_by = u.user_id
        WHERE rs.request_id = %s
        ORDER BY rs.changed_at ASC, rs.status_id ASC
        """,
        (request_id,),
    )

    return render_template("recipient/track_request.html", req=req, history=history)


@recipient_bp.route("/requests/<int:request_id>/cancel", methods=["POST"])
@role_required("recipient")
def cancel_request(request_id: int):
    """Allow recipient to cancel their own Pending request atomically."""
    user_id = session["user_id"]
    req = fetch_one(
        "SELECT request_id, current_status FROM blood_requests WHERE request_id = %s AND recipient_id = %s",
        (request_id, user_id),
    )
    if not req:
        flash("Request not found.", "danger")
        return redirect(url_for("recipient.dashboard"))
    if req["current_status"] not in ("Pending", "Approved"):
        flash("Only Pending or Approved requests can be cancelled.", "warning")
        return redirect(url_for("recipient.track_request", request_id=request_id))

    try:
        with transaction() as (_conn, cursor):
            cursor.execute(
                "UPDATE blood_requests SET current_status = 'Cancelled' WHERE request_id = %s",
                (request_id,),
            )
            cursor.execute(
                """
                INSERT INTO request_status (request_id, status, changed_by, remarks)
                VALUES (%s, 'Cancelled', %s, %s)
                """,
                (request_id, user_id, "Cancelled by recipient."),
            )
        flash(f"Request #{request_id} has been cancelled.", "info")
    except MySQLError as exc:
        flash(f"Failed to cancel request: {exc}", "danger")

    return redirect(url_for("recipient.track_request", request_id=request_id))
