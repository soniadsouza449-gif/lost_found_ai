import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    """Application configuration for Lost & Found AI."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "lost-found-ai-dev-secret-key-change-in-prod")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'lost_found.db')}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Upload settings
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
    SAMPLE_IMAGES_FOLDER = os.path.join(BASE_DIR, "static", "images", "samples")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB limit
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Session & CSRF settings
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    WTF_CSRF_TIME_LIMIT = 3600

    # Domain constants
    CATEGORIES = [
        "Electronics",
        "Identity Cards",
        "Books and Stationery",
        "Bags",
        "Accessories",
        "Clothing",
        "Documents",
        "Keys",
        "Other",
    ]

    CAMPUS_LOCATIONS = [
        "Main Library",
        "Computer Science Block",
        "Engineering Block A",
        "Engineering Block B",
        "Central Cafeteria",
        "Main Auditorium",
        "Sports Complex",
        "Admin & Reception Block",
        "Parking Area",
        "Hostel Courtyard",
    ]

    # AI matching defaults
    MATCH_THRESHOLD = 45.0  # Minimum overall % score to store/surface as potential match
    ITEMS_PER_PAGE = 9
