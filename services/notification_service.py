"""Internal notification service for matches, claims, and admin updates."""
from typing import Optional
from models import db, Notification, User


def create_notification(
    user_id: int, message: str, link: Optional[str] = None, commit: bool = False
) -> Notification:
    """Create and persist an internal notification for a specific user."""
    notif = Notification(user_id=user_id, message=message, link=link, is_read=False)
    db.session.add(notif)
    if commit:
        db.session.commit()
    return notif


def notify_admins(message: str, link: Optional[str] = None, commit: bool = False) -> None:
    """Send a notification to all active administrator accounts."""
    admins = User.query.filter_by(role="admin", is_active=True).all()
    for admin in admins:
        create_notification(admin.id, message, link=link, commit=False)
    if commit:
        db.session.commit()
