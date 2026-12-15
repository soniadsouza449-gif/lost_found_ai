"""Main Flask application factory and entry point for Lost & Found AI."""
import os
from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

from config import Config
from models import db, Notification
from routes.auth import auth_bp, get_current_user
from routes.items import items_bp
from routes.matching import matching_bp
from routes.notifications import notifications_bp
from routes.admin import admin_bp
from seed_data import seed_database

csrf = CSRFProtect()


def create_app(config_class=Config) -> Flask:
    """Create and configure the Lost & Found AI Flask application."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Ensure required local directories exist
    os.makedirs(os.path.join(app.root_path, "instance"), exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["SAMPLE_IMAGES_FOLDER"], exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)

    # Register modular Blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(items_bp)
    app.register_blueprint(matching_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(admin_bp)

    @app.context_processor
    def inject_globals():
        """Make current user and unread notification count available in all templates."""
        user = get_current_user()
        unread_count = 0
        if user:
            unread_count = Notification.query.filter_by(
                user_id=user.id, is_read=False
            ).count()
        return {
            "current_user": user,
            "unread_notifications_count": unread_count,
        }

    @app.errorhandler(413)
    def file_too_large(_error):
        flash("Uploaded image is too large. Maximum allowed size is 5 MB.", "danger")
        return redirect(request.referrer or url_for("items.dashboard"))

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        flash(f"Security token expired or invalid ({error.description}). Please try again.", "warning")
        return redirect(request.referrer or url_for("items.index"))

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404, title="Page Not Found", message="The page or item you requested could not be found."), 404

    @app.errorhandler(500)
    def server_error(_error):
        return render_template("error.html", code=500, title="Server Error", message="An unexpected error occurred. Please try again."), 500

    with app.app_context():
        db.create_all()
        seed_database(app.static_folder)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
