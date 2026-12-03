"""Main Flask application factory for LifeLink – Blood Donor Management System."""

from datetime import timedelta

from flask import Flask, render_template, session

from config import Config
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.donor import donor_bp
from routes.public import public_bp
from routes.recipient import recipient_bp
from utils.security import get_csrf_token, validate_csrf_request


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    # Static files live in public/static so Vercel serves them from its CDN;
    # Flask still serves the same folder at /static when run locally.
    app = Flask(__name__, static_folder="public/static", static_url_path="/static")
    app.config.from_object(Config)
    app.permanent_session_lifetime = timedelta(minutes=Config.PERMANENT_SESSION_LIFETIME_MINUTES)

    if test_config:
        app.config.update(test_config)

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(donor_bp)
    app.register_blueprint(recipient_bp)
    app.register_blueprint(admin_bp)

    @app.before_request
    def enforce_csrf():
        validate_csrf_request()

    @app.context_processor
    def inject_globals():
        return {
            "csrf_token": get_csrf_token,
            "current_user": {
                "user_id": session.get("user_id"),
                "full_name": session.get("full_name"),
                "role": session.get("role"),
                "city": session.get("city"),
            }
            if "user_id" in session
            else None,
        }

    @app.errorhandler(400)
    def bad_request(err):
        return render_template("error.html", code=400, title="Bad Request", message=str(err)), 400

    @app.errorhandler(404)
    def not_found(err):
        return render_template("error.html", code=404, title="Page Not Found", message="The requested page does not exist."), 404

    @app.errorhandler(500)
    def server_error(err):
        return render_template("error.html", code=500, title="Server Error", message="An unexpected error occurred."), 500

    return app


app = create_app()

if __name__ == "__main__":
    import os

    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=Config.FLASK_ENV == "development",
    )
