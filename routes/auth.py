"""Authentication, session management, and user profile routes."""
import re
from functools import wraps
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from models import db, User, Item, Claim, Notification

auth_bp = Blueprint("auth", __name__)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def get_current_user():
    """Fetch the currently authenticated active user from session, if any."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = db.session.get(User, user_id)
    if not user or not user.is_active:
        session.clear()
        return None
    return user


def login_required(view_func):
    """Decorator protecting routes that require an authenticated user."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            flash("Please sign in to access that page.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view_func(*args, **kwargs)

    return wrapped


def admin_required(view_func):
    """Decorator protecting administrator-only routes via RBAC."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            flash("Please sign in with an administrator account.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        if not user.is_admin:
            flash("Access denied. Administrator privileges are required.", "danger")
            return redirect(url_for("items.dashboard"))
        return view_func(*args, **kwargs)

    return wrapped


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new student or staff account."""
    if get_current_user():
        return redirect(url_for("items.dashboard"))

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        errors = []
        if len(name) < 2:
            errors.append("Full name must be at least 2 characters.")
        if not EMAIL_REGEX.match(email):
            errors.append("Please enter a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        if password != confirm_password:
            errors.append("Password and confirm password do not match.")
        if User.query.filter_by(email=email).first():
            errors.append("An account with this email address already exists.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("register.html", form_data={"name": name, "email": email})

        new_user = User(name=name, email=email, role="user", is_active=True)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.flush()

        welcome_notif = Notification(
            user_id=new_user.id,
            message="Welcome to Lost & Found AI! Report a lost or found item anytime to let our AI find matches.",
            link=url_for("items.dashboard"),
        )
        db.session.add(welcome_notif)
        db.session.commit()

        session.clear()
        session.permanent = True
        session["user_id"] = new_user.id
        flash(f"Account created successfully! Welcome, {new_user.name}.", "success")
        return redirect(url_for("items.dashboard"))

    return render_template("register.html", form_data={})


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user and create a secure session."""
    if get_current_user():
        return redirect(url_for("items.dashboard"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        next_url = request.form.get("next") or request.args.get("next")

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            flash("Invalid email or password. Please try again.", "danger")
            return render_template("login.html", email=email)

        if not user.is_active:
            flash("Your account has been deactivated. Please contact an administrator.", "danger")
            return render_template("login.html", email=email)

        session.clear()
        session.permanent = True
        session["user_id"] = user.id
        flash(f"Welcome back, {user.name}!", "success")

        if next_url and next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
        return redirect(url_for("admin.admin_dashboard") if user.is_admin else url_for("items.dashboard"))

    return render_template("login.html", email="")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Terminate the user session."""
    session.clear()
    flash("You have been signed out securely.", "info")
    return redirect(url_for("items.index"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    """Display and update authenticated user's profile and password."""
    user = get_current_user()

    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_profile":
            new_name = (request.form.get("name") or "").strip()
            if len(new_name) < 2:
                flash("Full name must be at least 2 characters.", "danger")
            else:
                user.name = new_name
                db.session.commit()
                flash("Profile details updated successfully.", "success")
        elif action == "change_password":
            current_pw = request.form.get("current_password") or ""
            new_pw = request.form.get("new_password") or ""
            confirm_pw = request.form.get("confirm_password") or ""
            if not user.check_password(current_pw):
                flash("Current password is incorrect.", "danger")
            elif len(new_pw) < 6:
                flash("New password must be at least 6 characters.", "danger")
            elif new_pw != confirm_pw:
                flash("New password and confirmation do not match.", "danger")
            else:
                user.set_password(new_pw)
                db.session.commit()
                flash("Password changed successfully.", "success")
        return redirect(url_for("auth.profile"))

    stats = {
        "lost_count": Item.query.filter_by(user_id=user.id, item_type="lost").count(),
        "found_count": Item.query.filter_by(user_id=user.id, item_type="found").count(),
        "claims_count": Claim.query.filter_by(claimant_id=user.id).count(),
        "returned_count": Item.query.filter_by(user_id=user.id, status="returned").count(),
    }
    return render_template("profile.html", user=user, stats=stats)
