"""Security utilities: password hashing, CSRF protection, and RBAC decorators."""

import hmac
import secrets
from functools import wraps

from flask import abort, flash, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Werkzeug PBKDF2/scrypt."""
    return generate_password_hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    """Verify a plaintext password against its stored hash."""
    return check_password_hash(password_hash, plain_password)


def get_csrf_token() -> str:
    """Retrieve or generate a per-session CSRF token."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf_request() -> None:
    """Abort with 400 if a state-changing POST request lacks a valid CSRF token."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        expected = session.get("_csrf_token", "")
        submitted = request.form.get("csrf_token", "") or request.headers.get("X-CSRF-Token", "")
        if not expected or not submitted or not hmac.compare_digest(expected, submitted):
            abort(400, description="Invalid or missing CSRF token. Please refresh and try again.")


def login_required(view):
    """Require an authenticated user in session."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles: str):
    """Restrict route access to users with one of the specified roles."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("auth.login"))
            if session.get("role") not in allowed_roles:
                flash("You do not have permission to access that page.", "danger")
                return redirect(url_for("public.index"))
            return view(*args, **kwargs)

        return wrapped

    return decorator
