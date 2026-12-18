import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def is_vercel_env() -> bool:
    """Detect whether the application is running inside Vercel or a read-only filesystem."""
    if any(
        os.environ.get(var)
        for var in (
            "VERCEL",
            "VERCEL_ENV",
            "VERCEL_URL",
            "VERCEL_REGION",
            "NOW_REGION",
            "AWS_LAMBDA_FUNCTION_NAME",
        )
    ):
        return True
    if BASE_DIR.startswith("/var/task"):
        return True
    try:
        return not os.access(BASE_DIR, os.W_OK)
    except OSError:
        return True


def resolve_database_uri() -> str:
    """
    Resolve database URI for production or local development.

    Production checks DATABASE_URL / POSTGRES_URL / POSTGRES_PRISMA_URL and
    normalizes postgres:// -> postgresql:// for SQLAlchemy 2.0 compatibility.
    Serverless fallback uses /tmp when no external DB is attached so read-only
    deployments still boot cleanly instead of crashing.
    """
    raw_url = (
        os.environ.get("DATABASE_URL")
        or os.environ.get("POSTGRES_URL")
        or os.environ.get("POSTGRES_PRISMA_URL")
        or os.environ.get("SQLALCHEMY_DATABASE_URI")
    )
    if raw_url:
        if raw_url.startswith("postgres://"):
            raw_url = "postgresql://" + raw_url[len("postgres://") :]
        return raw_url

    if is_vercel_env():
        return "sqlite:////tmp/lost_found.db"

    return f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'lost_found.db')}"


class Config:
    """Application configuration for Lost & Found AI."""

    IS_VERCEL = is_vercel_env()
    INSTANCE_PATH = (
        "/tmp/instance" if IS_VERCEL else os.path.join(BASE_DIR, "instance")
    )
    SECRET_KEY = os.environ.get("SECRET_KEY", "lost-found-ai-dev-secret-key-change-in-prod")
    SQLALCHEMY_DATABASE_URI = resolve_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Upload settings: database-backed base64 Data URIs on Vercel, local disk in dev
    UPLOAD_STORAGE = os.environ.get(
        "UPLOAD_STORAGE", "database" if IS_VERCEL else "local"
    )
    UPLOAD_FOLDER = (
        "/tmp/uploads" if IS_VERCEL else os.path.join(BASE_DIR, "static", "uploads")
    )
    SAMPLE_IMAGES_FOLDER = os.path.join(BASE_DIR, "static", "images", "samples")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB limit
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Session & CSRF settings
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_VERCEL
    PREFERRED_URL_SCHEME = "https" if IS_VERCEL else "http"
    WTF_CSRF_TIME_LIMIT = 3600
    WTF_CSRF_SSL_STRICT = False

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
