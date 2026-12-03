"""Administrator routes: dashboard, request status updates, donor & recipient management."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error as MySQLError

from db.connection import fetch_all, fetch_one, transaction
from utils.security import role_required
from utils.validators import ALLOWED_STATUSES, ALLOWED_URGENCIES, clean_str, parse_int, parse_iso_date

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@role_required("admin")
def dashboard():
    """Admin overview dashboard with aggregate metrics and filterable blood requests."""
    status_filter = clean_str(request.args.get("status"))
    urgency_filter = clean_str(request.args.get("urgency"))

    metrics = fetch_one(
        """
        SELECT
            (SELECT COUNT(*) FROM donors) AS total_donors,
            (SELECT COUNT(*) FROM donors d INNER JOIN users u ON d.user_id = u.user_id WHERE u.is_active = 1 AND d.is_available = 1) AS available_donors,
            (SELECT COUNT(*) FROM users WHERE role = 'recipient') AS total_recipients,
            (SELECT COUNT(*) FROM blood_requests WHERE current_status = 'Pending') AS pending_requests,
            (SELECT COUNT(*) FROM blood_requests WHERE current_status = 'Fulfilled') AS fulfilled_requests,
            (SELECT COALESCE(SUM(units_donated), 0) FROM donations) AS total_units_donated
        """
    )

    clauses = ["1=1"]
    params: list = []
    if status_filter in ALLOWED_STATUSES:
        clauses.append("br.current_status = %s")
        params.append(status_filter)
    if urgency_filter in ALLOWED_URGENCIES:
        clauses.append("br.urgency = %s")
        params.append(urgency_filter)

    requests_list = fetch_all(
        f"""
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
            u.full_name AS recipient_name,
            u.phone AS recipient_phone
        FROM blood_requests br
        INNER JOIN users u ON br.recipient_id = u.user_id
        INNER JOIN blood_groups bg ON br.blood_group_id = bg.blood_group_id
        WHERE {' AND '.join(clauses)}
        ORDER BY FIELD(br.current_status, 'Pending', 'Approved', 'Fulfilled', 'Rejected', 'Cancelled'),
                 FIELD(br.urgency, 'Critical', 'Urgent', 'Normal'),
                 br.created_at DESC
        """,
        params,
    )

    return render_template(
        "admin/dashboard.html",
        metrics=metrics or {},
        requests_list=requests_list,
        status_filter=status_filter,
        urgency_filter=urgency_filter,
        allowed_statuses=sorted(ALLOWED_STATUSES),
        allowed_urgencies=["Critical", "Urgent", "Normal"],
    )


@admin_bp.route("/requests/<int:request_id>")
@role_required("admin")
def request_detail(request_id: int):
    """View request details, status timeline, and record donation fulfillment."""
    req = fetch_one(
        """
        SELECT
            br.*,
            bg.group_name AS blood_group,
            u.full_name AS recipient_name,
            u.email AS recipient_email,
            u.phone AS recipient_phone
        FROM blood_requests br
        INNER JOIN users u ON br.recipient_id = u.user_id
        INNER JOIN blood_groups bg ON br.blood_group_id = bg.blood_group_id
        WHERE br.request_id = %s
        """,
        (request_id,),
    )
    if not req:
        flash("Blood request not found.", "danger")
        return redirect(url_for("admin.dashboard"))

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

    eligible_donors = fetch_all(
        """
        SELECT
            d.donor_id,
            u.full_name,
            u.city,
            bg.group_name AS blood_group
        FROM donors d
        INNER JOIN users u ON d.user_id = u.user_id
        INNER JOIN blood_groups bg ON d.blood_group_id = bg.blood_group_id
        WHERE u.is_active = 1 AND d.is_verified = 1
        ORDER BY (d.blood_group_id = %s) DESC, d.is_available DESC, u.full_name ASC
        """,
        (req["blood_group_id"],),
    )

    return render_template(
        "admin/request_detail.html",
        req=req,
        history=history,
        eligible_donors=eligible_donors,
        allowed_statuses=["Pending", "Approved", "Fulfilled", "Rejected", "Cancelled"],
    )


@admin_bp.route("/requests/<int:request_id>/status", methods=["POST"])
@role_required("admin")
def update_request_status(request_id: int):
    """Atomically update blood_requests.current_status and append request_status row."""
    new_status = clean_str(request.form.get("status"))
    remarks = clean_str(request.form.get("remarks"))[:255] or f"Status updated to {new_status} by admin."

    if new_status not in ALLOWED_STATUSES:
        flash("Invalid status value.", "danger")
        return redirect(url_for("admin.dashboard"))

    try:
        with transaction() as (_conn, cursor):
            cursor.execute(
                "UPDATE blood_requests SET current_status = %s WHERE request_id = %s",
                (new_status, request_id),
            )
            if cursor.rowcount == 0:
                raise ValueError("Blood request not found.")
            cursor.execute(
                """
                INSERT INTO request_status (request_id, status, changed_by, remarks)
                VALUES (%s, %s, %s, %s)
                """,
                (request_id, new_status, session["user_id"], remarks),
            )
        flash(f"Request #{request_id} status updated to {new_status}.", "success")
    except (MySQLError, ValueError) as exc:
        flash(f"Could not update status (rolled back): {exc}", "danger")

    next_target = request.form.get("next") or "dashboard"
    if next_target == "detail":
        return redirect(url_for("admin.request_detail", request_id=request_id))
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/donations/record", methods=["POST"])
@role_required("admin")
def record_donation():
    """Admin records a donation (optionally fulfilling a linked blood request atomically)."""
    donor_id = parse_int(request.form.get("donor_id"), 1, 10**9)
    request_id = parse_int(request.form.get("request_id"), 1, 10**9) if request.form.get("request_id") else None
    donation_date = parse_iso_date(request.form.get("donation_date"))
    units_donated = parse_int(request.form.get("units_donated"), 1, 2)
    donation_center = clean_str(request.form.get("donation_center"))
    remarks = clean_str(request.form.get("remarks"))[:255] or None
    mark_fulfilled = request.form.get("mark_fulfilled") == "1"

    if not donor_id or not donation_date or not units_donated or len(donation_center) < 2:
        flash("Please provide valid donor, date, units (1-2), and donation center.", "danger")
        if request_id:
            return redirect(url_for("admin.request_detail", request_id=request_id))
        return redirect(url_for("admin.manage_donors"))

    try:
        with transaction() as (_conn, cursor):
            cursor.execute(
                """
                INSERT INTO donations
                    (donor_id, request_id, donation_date, units_donated, donation_center, remarks, recorded_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    donor_id,
                    request_id,
                    donation_date,
                    units_donated,
                    donation_center,
                    remarks,
                    session["user_id"],
                ),
            )
            if request_id and mark_fulfilled:
                cursor.execute(
                    "UPDATE blood_requests SET current_status = 'Fulfilled' WHERE request_id = %s",
                    (request_id,),
                )
                cursor.execute(
                    """
                    INSERT INTO request_status (request_id, status, changed_by, remarks)
                    VALUES (%s, 'Fulfilled', %s, %s)
                    """,
                    (request_id, session["user_id"], f"Fulfilled via donation by donor #{donor_id}."),
                )
        flash("Donation recorded successfully.", "success")
    except MySQLError as exc:
        flash(f"Failed to record donation (rolled back): {exc}", "danger")

    if request_id:
        return redirect(url_for("admin.request_detail", request_id=request_id))
    return redirect(url_for("admin.manage_donors"))


@admin_bp.route("/donors")
@role_required("admin")
def manage_donors():
    """Admin donor management list with blood-group/city filtering and donation counts."""
    blood_group_id = parse_int(request.args.get("blood_group_id"), 1, 8)
    city = clean_str(request.args.get("city"))
    blood_groups = fetch_all("SELECT blood_group_id, group_name FROM blood_groups ORDER BY blood_group_id")

    clauses = ["u.role = 'donor'"]
    params: list = []
    if blood_group_id is not None:
        clauses.append("d.blood_group_id = %s")
        params.append(blood_group_id)
    if city:
        clauses.append("u.city LIKE %s")
        params.append(f"%{city}%")

    donors = fetch_all(
        f"""
        SELECT
            d.donor_id,
            u.user_id,
            u.full_name,
            u.email,
            u.phone,
            u.city,
            u.is_active,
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
        WHERE {' AND '.join(clauses)}
        GROUP BY
            d.donor_id, u.user_id, u.full_name, u.email, u.phone, u.city, u.is_active,
            bg.group_name, d.age, d.gender, d.weight_kg, d.is_available, d.is_verified, d.last_donation_date
        ORDER BY d.donor_id DESC
        """,
        params,
    )

    return render_template(
        "admin/donors.html",
        donors=donors,
        blood_groups=blood_groups,
        selected_bg=blood_group_id,
        selected_city=city,
    )


@admin_bp.route("/donors/<int:donor_id>/toggle-verify", methods=["POST"])
@role_required("admin")
def toggle_donor_verify(donor_id: int):
    """Toggle donor verification flag."""
    try:
        with transaction() as (_conn, cursor):
            cursor.execute(
                "UPDATE donors SET is_verified = 1 - is_verified WHERE donor_id = %s",
                (donor_id,),
            )
        flash(f"Updated verification status for donor #{donor_id}.", "success")
    except MySQLError as exc:
        flash(f"Failed to update verification: {exc}", "danger")
    return redirect(url_for("admin.manage_donors"))


@admin_bp.route("/donors/<int:donor_id>/toggle-active", methods=["POST"])
@role_required("admin")
def toggle_donor_active(donor_id: int):
    """Activate or deactivate a donor's user account safely."""
    try:
        with transaction() as (_conn, cursor):
            cursor.execute(
                """
                UPDATE users u
                INNER JOIN donors d ON u.user_id = d.user_id
                SET u.is_active = 1 - u.is_active
                WHERE d.donor_id = %s
                """,
                (donor_id,),
            )
        flash(f"Updated account active status for donor #{donor_id}.", "success")
    except MySQLError as exc:
        flash(f"Failed to update donor status: {exc}", "danger")
    return redirect(url_for("admin.manage_donors"))


@admin_bp.route("/donors/<int:donor_id>/delete", methods=["POST"])
@role_required("admin")
def delete_donor(donor_id: int):
    """Delete donor only if no donation history exists (enforces ON DELETE RESTRICT integrity)."""
    donor = fetch_one("SELECT donor_id, user_id FROM donors WHERE donor_id = %s", (donor_id,))
    if not donor:
        flash("Donor not found.", "danger")
        return redirect(url_for("admin.manage_donors"))

    try:
        with transaction() as (_conn, cursor):
            cursor.execute("DELETE FROM donors WHERE donor_id = %s", (donor_id,))
            cursor.execute("DELETE FROM users WHERE user_id = %s", (donor["user_id"],))
        flash(f"Donor #{donor_id} deleted (no linked donation records).", "info")
    except MySQLError as exc:
        if getattr(exc, "errno", None) == 1451:
            flash(
                f"Cannot delete donor #{donor_id} because donation history exists "
                "(protected by ON DELETE RESTRICT foreign key). Deactivate the account instead.",
                "warning",
            )
        else:
            flash(f"Delete blocked: {exc}", "danger")

    return redirect(url_for("admin.manage_donors"))


@admin_bp.route("/recipients")
@role_required("admin")
def manage_recipients():
    """Admin recipient management using LEFT JOIN + GROUP BY across users and blood_requests."""
    city = clean_str(request.args.get("city"))
    clauses = ["u.role = 'recipient'"]
    params: list = []
    if city:
        clauses.append("u.city LIKE %s")
        params.append(f"%{city}%")

    recipients = fetch_all(
        f"""
        SELECT
            u.user_id,
            u.full_name,
            u.email,
            u.phone,
            u.city,
            u.is_active,
            u.created_at,
            COUNT(br.request_id) AS total_requests,
            COALESCE(SUM(CASE WHEN br.current_status = 'Pending' THEN 1 ELSE 0 END), 0) AS pending_requests,
            COALESCE(SUM(CASE WHEN br.current_status = 'Fulfilled' THEN 1 ELSE 0 END), 0) AS fulfilled_requests
        FROM users u
        LEFT JOIN blood_requests br ON u.user_id = br.recipient_id
        WHERE {' AND '.join(clauses)}
        GROUP BY u.user_id, u.full_name, u.email, u.phone, u.city, u.is_active, u.created_at
        ORDER BY total_requests DESC, u.created_at DESC
        """,
        params,
    )

    return render_template("admin/recipients.html", recipients=recipients, selected_city=city)


@admin_bp.route("/recipients/<int:user_id>/toggle-active", methods=["POST"])
@role_required("admin")
def toggle_recipient_active(user_id: int):
    """Activate or deactivate a recipient account."""
    try:
        with transaction() as (_conn, cursor):
            cursor.execute(
                "UPDATE users SET is_active = 1 - is_active WHERE user_id = %s AND role = 'recipient'",
                (user_id,),
            )
        flash(f"Updated status for recipient account #{user_id}.", "success")
    except MySQLError as exc:
        flash(f"Failed to update recipient status: {exc}", "danger")
    return redirect(url_for("admin.manage_recipients"))
