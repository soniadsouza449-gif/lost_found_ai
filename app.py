"""Main Flask application factory and entry point for Lost & Found AI."""
import os
from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config, is_vercel_env
from models import db, Notification
from routes.auth import auth_bp, get_current_user
from routes.items import items_bp
from routes.matching import matching_bp
from routes.notifications import notifications_bp
from routes.admin import admin_bp
from seed_data import seed_database

csrf = CSRFProtect()


def item_image_src(image_path: str | None) -> str:
    """Resolve an item's image_path to a browser-loadable URL or Data URI."""
    if not image_path:
        return ""
    if image_path.startswith(("data:", "http://", "https://", "/")):
        return image_path
    return url_for("static", filename=image_path)


def create_app(config_class=Config) -> Flask:
    """Create and configure the Lost & Found AI Flask application."""
    running_on_vercel = getattr(config_class, "IS_VERCEL", False) or is_vercel_env()
    instance_path = (
        "/tmp/instance"
        if running_on_vercel
        else getattr(config_class, "INSTANCE_PATH", None)
    )
    app = Flask(__name__, instance_path=instance_path)
    app.config.from_object(config_class)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # Never create directories inside the read-only deployed project directory on Vercel
    if running_on_vercel:
        os.makedirs("/tmp/instance", exist_ok=True)
        if str(app.config.get("UPLOAD_FOLDER", "")).startswith("/tmp"):
            os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    else:
        os.makedirs(os.path.join(app.root_path, "instance"), exist_ok=True)
        if app.config.get("UPLOAD_STORAGE") == "local":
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
        """Make current user, unread notification count, and image helper available in templates."""
        user = None
        unread_count = 0
        try:
            user = get_current_user()
            if user:
                unread_count = Notification.query.filter_by(
                    user_id=user.id, is_read=False
                ).count()
        except Exception:
            db.session.rollback()
        return {
            "current_user": user,
            "unread_notifications_count": unread_count,
            "item_image_src": item_image_src,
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

    with app.test_request_context():
        db.create_all()
        seed_database(
            app.static_folder,
            allow_generate_images=not running_on_vercel,
        )

    return app


app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(debug=debug, host=host, port=port)
