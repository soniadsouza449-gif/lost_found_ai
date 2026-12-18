from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


def utc_now():
    """Return current UTC datetime (naive UTC for SQLite compatibility)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    """User account supporting students, staff, and administrators."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user")  # 'user' or 'admin'
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    items = db.relationship("Item", backref="reporter", lazy=True, cascade="all, delete-orphan")
    claims = db.relationship("Claim", backref="claimant", lazy=True, cascade="all, delete-orphan")
    notifications = db.relationship(
        "Notification",
        backref="user",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="Notification.created_at.desc()",
    )

    def set_password(self, password: str) -> None:
        """Hash and store the user password securely."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify plaintext password against stored hash."""
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
        }


class Item(db.Model):
    """Lost or Found item report."""

    __tablename__ = "items"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    item_name = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(80), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    additional_details = db.Column(db.Text, nullable=True)  # Private verification details
    image_path = db.Column(db.Text, nullable=True)  # Static relative path or data:image/... URI
    location = db.Column(db.String(160), nullable=False, index=True)
    date_reported = db.Column(db.Date, nullable=False)
    item_type = db.Column(db.String(10), nullable=False, index=True)  # 'lost' or 'found'
    status = db.Column(
        db.String(20), nullable=False, default="approved", index=True
    )  # 'pending', 'approved', 'rejected', 'returned'
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    lost_matches = db.relationship(
        "Match",
        foreign_keys="Match.lost_item_id",
        backref="lost_item",
        lazy=True,
        cascade="all, delete-orphan",
    )
    found_matches = db.relationship(
        "Match",
        foreign_keys="Match.found_item_id",
        backref="found_item",
        lazy=True,
        cascade="all, delete-orphan",
    )
    claims = db.relationship("Claim", backref="item", lazy=True, cascade="all, delete-orphan")

    def to_public_dict(self) -> dict:
        """Serialize item without exposing reporter personal info or hidden verification details."""
        return {
            "id": self.id,
            "item_name": self.item_name,
            "category": self.category,
            "description": self.description,
            "image_path": self.image_path,
            "location": self.location,
            "date_reported": self.date_reported.isoformat(),
            "item_type": self.item_type,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
        }


class Match(db.Model):
    """AI-generated potential match between a lost item and a found item."""

    __tablename__ = "matches"
    __table_args__ = (
        db.UniqueConstraint("lost_item_id", "found_item_id", name="uq_lost_found_pair"),
    )

    id = db.Column(db.Integer, primary_key=True)
    lost_item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    found_item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    similarity_score = db.Column(db.Float, nullable=False, index=True)
    text_score = db.Column(db.Float, nullable=False, default=0.0)
    image_score = db.Column(db.Float, nullable=True)
    category_score = db.Column(db.Float, nullable=False, default=0.0)
    location_score = db.Column(db.Float, nullable=False, default=0.0)
    date_score = db.Column(db.Float, nullable=False, default=0.0)
    match_explanation = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "lost_item_id": self.lost_item_id,
            "found_item_id": self.found_item_id,
            "similarity_score": round(self.similarity_score, 1),
            "text_score": round(self.text_score, 1),
            "image_score": round(self.image_score, 1) if self.image_score is not None else None,
            "category_score": round(self.category_score, 1),
            "location_score": round(self.location_score, 1),
            "date_score": round(self.date_score, 1),
            "match_explanation": self.match_explanation,
            "created_at": self.created_at.isoformat(),
        }


class Claim(db.Model):
    """Ownership claim submitted by a user on a reported item."""

    __tablename__ = "claims"

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    claimant_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    claim_description = db.Column(db.Text, nullable=False)
    distinctive_features = db.Column(db.Text, nullable=True)
    supporting_info = db.Column(db.Text, nullable=True)
    status = db.Column(
        db.String(20), nullable=False, default="pending", index=True
    )  # 'pending', 'approved', 'rejected'
    admin_notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "item_id": self.item_id,
            "claimant_id": self.claimant_id,
            "claim_description": self.claim_description,
            "distinctive_features": self.distinctive_features,
            "supporting_info": self.supporting_info,
            "status": self.status,
            "admin_notes": self.admin_notes,
            "created_at": self.created_at.isoformat(),
        }


class Notification(db.Model):
    """Internal notification for matches, claims, and admin updates."""

    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    message = db.Column(db.Text, nullable=False)
    link = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "message": self.message,
            "link": self.link,
            "is_read": self.is_read,
            "created_at": self.created_at.isoformat(),
        }
