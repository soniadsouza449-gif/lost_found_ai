"""Internal notification routes and unread-count API."""
from flask import Blueprint, flash, jsonify, redirect, render_template, url_for
from models import db, Notification
from routes.auth import get_current_user, login_required

notifications_bp = Blueprint("notifications", __name__)


@notifications_bp.route("/notifications")
@login_required
def list_notifications():
    """Render user's notifications page."""
    user = get_current_user()
    items = (
        Notification.query.filter_by(user_id=user.id)
        .order_by(Notification.created_at.desc())
        .all()
    )
    return render_template("notifications.html", notifications=items)


@notifications_bp.route("/notifications/<int:notif_id>/read", methods=["POST"])
@login_required
def mark_read(notif_id: int):
    """Mark a single notification as read."""
    user = get_current_user()
    notif = db.get_or_404(Notification, notif_id)
    if notif.user_id != user.id:
        flash("Unauthorized action.", "danger")
        return redirect(url_for("notifications.list_notifications"))
    notif.is_read = True
    db.session.commit()
    if notif.link:
        return redirect(notif.link)
    return redirect(url_for("notifications.list_notifications"))


@notifications_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_read():
    """Mark all notifications for the current user as read."""
    user = get_current_user()
    Notification.query.filter_by(user_id=user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("notifications.list_notifications"))


@notifications_bp.route("/api/notifications/unread-count", methods=["GET"])
def api_unread_count():
    """Return unread notification count for the active user."""
    user = get_current_user()
    if not user:
        return jsonify({"unread_count": 0})
    count = Notification.query.filter_by(user_id=user.id, is_read=False).count()
    return jsonify({"unread_count": count})
