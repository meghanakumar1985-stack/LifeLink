"""Public routes: home overview, indexed donor search, and DBMS query insights."""

from flask import Blueprint, render_template, request, session
from mysql.connector import Error as MySQLError

from db.connection import check_db_health, fetch_all
from utils.validators import clean_str, parse_int

public_bp = Blueprint("public", __name__)


def mask_phone(phone: str) -> str:
    """Mask donor contact number for unauthenticated visitors."""
    if not phone or len(phone) < 4:
        return "Login to view"
    return f"{'*' * max(len(phone) - 4, 4)}{phone[-4:]}"


@public_bp.route("/")
def index():
    """Landing page showing live blood-group availability summary via LEFT JOIN + GROUP BY."""
    db_ok, db_message = check_db_health()
    summary = []
    totals = {"total_donors": 0, "available_donors": 0, "open_requests": 0, "total_donations": 0}

    if db_ok:
        try:
            summary = fetch_all(
                """
                SELECT
                    bg.blood_group_id,
                    bg.group_name,
                    bg.can_donate_to,
                    COUNT(d.donor_id) AS total_donors,
                    COALESCE(
                        SUM(CASE WHEN d.is_available = 1 AND d.is_verified = 1 AND u.is_active = 1 THEN 1 ELSE 0 END),
                        0
                    ) AS available_donors
                FROM blood_groups bg
                LEFT JOIN donors d ON bg.blood_group_id = d.blood_group_id
                LEFT JOIN users u ON d.user_id = u.user_id
                GROUP BY bg.blood_group_id, bg.group_name, bg.can_donate_to
                ORDER BY bg.blood_group_id ASC
                """
            )
            stats_rows = fetch_all(
                """
                SELECT
                    (SELECT COUNT(*) FROM donors d INNER JOIN users u ON d.user_id = u.user_id WHERE u.is_active = 1) AS total_donors,
                    (SELECT COUNT(*) FROM donors d INNER JOIN users u ON d.user_id = u.user_id WHERE u.is_active = 1 AND d.is_available = 1 AND d.is_verified = 1) AS available_donors,
                    (SELECT COUNT(*) FROM blood_requests WHERE current_status IN ('Pending', 'Approved')) AS open_requests,
                    (SELECT COUNT(*) FROM donations) AS total_donations
                """
            )
            if stats_rows:
                totals = stats_rows[0]
        except MySQLError as exc:
            db_ok = False
            db_message = f"Schema not initialized or query error: {exc}"

    return render_template(
        "index.html",
        db_ok=db_ok,
        db_message=db_message,
        summary=summary,
        totals=totals,
    )


@public_bp.route("/search")
def search_donors():
    """Search donors using parameterized INNER JOIN filters on indexed columns."""
    blood_group_id = parse_int(request.args.get("blood_group_id"), 1, 8)
    city = clean_str(request.args.get("city"))
    only_available = request.args.get("only_available", "1") == "1"

    blood_groups = []
    donors = []
    db_error = None

    try:
        blood_groups = fetch_all("SELECT blood_group_id, group_name FROM blood_groups ORDER BY blood_group_id")

        clauses = ["u.is_active = 1", "u.role = 'donor'", "d.is_verified = 1"]
        params: list = []

        if only_available:
            clauses.append("d.is_available = 1")
        if blood_group_id is not None:
            clauses.append("d.blood_group_id = %s")
            params.append(blood_group_id)
        if city:
            clauses.append("u.city LIKE %s")
            params.append(f"%{city}%")

        where_sql = " AND ".join(clauses)
        donors = fetch_all(
            f"""
            SELECT
                d.donor_id,
                u.full_name,
                u.city,
                u.phone,
                bg.group_name AS blood_group,
                d.age,
                d.gender,
                d.is_available,
                d.last_donation_date,
                COUNT(dn.donation_id) AS total_donations
            FROM donors d
            INNER JOIN users u ON d.user_id = u.user_id
            INNER JOIN blood_groups bg ON d.blood_group_id = bg.blood_group_id
            LEFT JOIN donations dn ON d.donor_id = dn.donor_id
            WHERE {where_sql}
            GROUP BY
                d.donor_id, u.full_name, u.city, u.phone,
                bg.group_name, d.age, d.gender, d.is_available, d.last_donation_date
            ORDER BY d.is_available DESC, total_donations DESC, u.full_name ASC
            """,
            params,
        )

        is_authenticated = "user_id" in session
        for row in donors:
            row["display_phone"] = row["phone"] if is_authenticated else mask_phone(row["phone"])
    except MySQLError as exc:
        db_error = str(exc)

    return render_template(
        "search.html",
        blood_groups=blood_groups,
        donors=donors,
        selected_bg=blood_group_id,
        selected_city=city,
        only_available=only_available,
        db_error=db_error,
    )


@public_bp.route("/db-insights")
def db_insights():
    """Read-only DBMS showcase demonstrating GROUP BY, HAVING, Subqueries, and Views."""
    demand_summary = []
    top_donors = []
    view_rows = []
    db_error = None

    try:
        demand_summary = fetch_all(
            """
            SELECT
                bg.group_name,
                COUNT(br.request_id) AS total_requests,
                COALESCE(SUM(br.units_required), 0) AS total_units,
                ROUND(COALESCE(AVG(br.units_required), 0), 2) AS avg_units
            FROM blood_groups bg
            INNER JOIN blood_requests br ON bg.blood_group_id = br.blood_group_id
            GROUP BY bg.blood_group_id, bg.group_name
            HAVING COUNT(br.request_id) >= 1
            ORDER BY total_units DESC
            """
        )
        top_donors = fetch_all(
            """
            SELECT
                u.full_name,
                u.city,
                bg.group_name AS blood_group,
                (SELECT COUNT(*) FROM donations dn WHERE dn.donor_id = d.donor_id) AS donation_count
            FROM donors d
            INNER JOIN users u ON d.user_id = u.user_id
            INNER JOIN blood_groups bg ON d.blood_group_id = bg.blood_group_id
            WHERE u.is_active = 1
            ORDER BY donation_count DESC, u.full_name ASC
            LIMIT 10
            """
        )
        view_rows = fetch_all(
            "SELECT donor_id, full_name, blood_group, city, is_available, total_donations FROM v_available_donors LIMIT 10"
        )
    except MySQLError as exc:
        db_error = str(exc)

    return render_template(
        "db_insights.html",
        demand_summary=demand_summary,
        top_donors=top_donors,
        view_rows=view_rows,
        db_error=db_error,
    )
