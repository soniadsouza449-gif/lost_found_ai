"""Routes for Home, Dashboard, Item Reporting, Browsing, Claims, and REST APIs."""
from datetime import datetime
from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import func, or_

from models import db, Claim, Item, Match, Notification
from routes.auth import get_current_user, login_required
from services.ai_matching import run_matching_for_item
from services.image_analysis import ImageAnalysisService
from services.notification_service import create_notification, notify_admins

items_bp = Blueprint("items", __name__)


def _parse_date(date_str: str):
    """Parse YYYY-MM-DD form date safely."""
    try:
        parsed = datetime.strptime((date_str or "").strip(), "%Y-%m-%d").date()
        if parsed > datetime.utcnow().date():
            return None, "Date cannot be in the future."
        return parsed, None
    except ValueError:
        return None, "Please select a valid date."


def _get_platform_stats() -> dict:
    """Query live platform statistics from SQLite database."""
    total_lost = Item.query.filter_by(item_type="lost").count()
    total_found = Item.query.filter_by(item_type="found").count()
    approved_found = Item.query.filter_by(item_type="found", status="approved").count()
    total_matches = Match.query.count()
    returned_items = Item.query.filter_by(status="returned").count()
    return {
        "total_lost": total_lost,
        "total_found": total_found,
        "approved_found": approved_found,
        "total_matches": total_matches,
        "returned_items": returned_items,
        "total_reports": total_lost + total_found,
    }


@items_bp.route("/")
def index():
    """Modern SaaS landing page with live stats and recently reported approved items."""
    stats = _get_platform_stats()
    recent_items = (
        Item.query.filter(Item.status.in_(["approved", "returned"]))
        .order_by(Item.created_at.desc())
        .limit(6)
        .all()
    )
    return render_template("index.html", stats=stats, recent_items=recent_items)


@items_bp.route("/dashboard")
@login_required
def dashboard():
    """Personalized user dashboard backed by live SQLite data and Chart.js metrics."""
    user = get_current_user()
    platform_stats = _get_platform_stats()

    user_items = (
        Item.query.filter_by(user_id=user.id)
        .order_by(Item.created_at.desc())
        .all()
    )
    user_item_ids = [item.id for item in user_items]

    if user_item_ids:
        user_matches = (
            Match.query.filter(
                or_(
                    Match.lost_item_id.in_(user_item_ids),
                    Match.found_item_id.in_(user_item_ids),
                )
            )
            .order_by(Match.similarity_score.desc())
            .limit(6)
            .all()
        )
    else:
        user_matches = []

    user_stats = {
        "my_lost": sum(1 for i in user_items if i.item_type == "lost"),
        "my_found": sum(1 for i in user_items if i.item_type == "found"),
        "my_matches": len(user_matches),
        "my_returned": sum(1 for i in user_items if i.status == "returned"),
    }

    recent_notifications = (
        Notification.query.filter_by(user_id=user.id)
        .order_by(Notification.created_at.desc())
        .limit(5)
        .all()
    )

    my_claims = (
        Claim.query.filter_by(claimant_id=user.id)
        .order_by(Claim.created_at.desc())
        .limit(5)
        .all()
    )

    # Category distribution chart from live DB items
    cat_rows = (
        db.session.query(Item.category, func.count(Item.id))
        .group_by(Item.category)
        .order_by(func.count(Item.id).desc())
        .all()
    )
    chart_categories = {
        "labels": [row[0] for row in cat_rows] or ["No Data"],
        "counts": [row[1] for row in cat_rows] or [0],
    }

    # Lost vs Found vs Returned summary chart
    chart_status = {
        "labels": ["Lost Reports", "Found Reports", "AI Matches", "Returned"],
        "counts": [
            platform_stats["total_lost"],
            platform_stats["total_found"],
            platform_stats["total_matches"],
            platform_stats["returned_items"],
        ],
    }

    return render_template(
        "dashboard.html",
        platform_stats=platform_stats,
        user_stats=user_stats,
        recent_reports=user_items[:6],
        recommended_matches=user_matches,
        recent_notifications=recent_notifications,
        my_claims=my_claims,
        chart_categories=chart_categories,
        chart_status=chart_status,
    )


def _handle_item_report(item_type: str):
    """Shared handler for reporting either a lost or found item."""
    user = get_current_user()
    template = "report_lost.html" if item_type == "lost" else "report_found.html"

    if request.method == "POST":
        item_name = (request.form.get("item_name") or "").strip()
        category = (request.form.get("category") or "").strip()
        description = (request.form.get("description") or "").strip()
        location = (request.form.get("location") or "").strip()
        additional_details = (request.form.get("additional_details") or "").strip()
        date_str = request.form.get("date_reported") or ""

        errors = []
        if len(item_name) < 3:
            errors.append("Item name must be at least 3 characters.")
        if category not in current_app.config["CATEGORIES"]:
            errors.append("Please select a valid item category.")
        if len(description) < 10:
            errors.append("Please provide a clear description (at least 10 characters).")
        if len(location) < 2:
            errors.append("Please specify the location.")

        parsed_date, date_err = _parse_date(date_str)
        if date_err:
            errors.append(date_err)

        uploaded_file = request.files.get("image")
        image_rel_path = None
        if uploaded_file and uploaded_file.filename:
            image_rel_path, img_err = ImageAnalysisService.validate_and_save_upload(
                uploaded_file,
                current_app.config["UPLOAD_FOLDER"],
                storage_mode=current_app.config.get("UPLOAD_STORAGE", "local"),
            )
            if img_err:
                errors.append(img_err)

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                template,
                categories=current_app.config["CATEGORIES"],
                locations=current_app.config["CAMPUS_LOCATIONS"],
                form_data=request.form,
            )

        new_item = Item(
            user_id=user.id,
            item_name=item_name,
            category=category,
            description=description,
            additional_details=additional_details or None,
            image_path=image_rel_path,
            location=location,
            date_reported=parsed_date,
            item_type=item_type,
            status="approved",  # Approved immediately so AI matching & browse work smoothly; admins can reject/flag
        )
        db.session.add(new_item)
        db.session.commit()

        # Trigger AI Smart Matching Engine
        matches = run_matching_for_item(
            new_item,
            static_dir=current_app.static_folder,
            threshold=current_app.config["MATCH_THRESHOLD"],
            notify_users=True,
        )

        notify_admins(
            f"New {item_type} item reported: '{new_item.item_name}' in {new_item.category} ({new_item.location}).",
            link=url_for("admin.admin_dashboard"),
            commit=True,
        )

        if matches:
            flash(
                f"Report submitted! Our AI matching engine found {len(matches)} potential match(es) for review.",
                "success",
            )
        else:
            flash(
                "Report submitted and indexed by our AI engine! You will be notified as soon as a potential match appears.",
                "info",
            )
        return redirect(url_for("matching.view_matches", item_id=new_item.id, new=1))

    return render_template(
        template,
        categories=current_app.config["CATEGORIES"],
        locations=current_app.config["CAMPUS_LOCATIONS"],
        form_data={},
        today=datetime.utcnow().strftime("%Y-%m-%d"),
    )


@items_bp.route("/report-lost", methods=["GET", "POST"])
@login_required
def report_lost():
    """Report a lost item and run AI matching against found reports."""
    return _handle_item_report("lost")


@items_bp.route("/report-found", methods=["GET", "POST"])
@login_required
def report_found():
    """Report a found item and run AI matching against lost reports."""
    return _handle_item_report("found")


@items_bp.route("/browse")
def browse():
    """Browse approved found-item reports with search, filters, sorting, and pagination."""
    search = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    location = (request.args.get("location") or "").strip()
    sort_by = request.args.get("sort") or "newest"
    page = max(1, request.args.get("page", 1, type=int))

    query = Item.query.filter_by(item_type="found", status="approved")

    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Item.item_name.ilike(pattern),
                Item.description.ilike(pattern),
                Item.location.ilike(pattern),
                Item.category.ilike(pattern),
            )
        )
    if category:
        query = query.filter(Item.category == category)
    if location:
        query = query.filter(Item.location.ilike(f"%{location}%"))

    if sort_by == "oldest":
        query = query.order_by(Item.date_reported.asc(), Item.created_at.asc())
    elif sort_by == "name_asc":
        query = query.order_by(Item.item_name.asc())
    else:
        query = query.order_by(Item.created_at.desc())

    pagination = query.paginate(
        page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False
    )

    distinct_locations = [
        row[0]
        for row in db.session.query(Item.location)
        .filter_by(item_type="found", status="approved")
        .distinct()
        .order_by(Item.location.asc())
        .all()
    ]

    return render_template(
        "browse.html",
        items=pagination.items,
        pagination=pagination,
        categories=current_app.config["CATEGORIES"],
        locations=distinct_locations,
        filters={"q": search, "category": category, "location": location, "sort": sort_by},
    )


@items_bp.route("/items/<int:item_id>")
def item_detail(item_id: int):
    """View item details while protecting sensitive ownership/reporter details."""
    item = db.get_or_404(Item, item_id)
    user = get_current_user()
    is_owner_or_admin = bool(user and (user.id == item.user_id or user.is_admin))

    # Non-approved reports are only visible to owner or admin
    if item.status not in ("approved", "returned") and not is_owner_or_admin:
        flash("This item report is not publicly visible.", "warning")
        return redirect(url_for("items.browse"))

    # Related AI matches (visible to owner or admin, or general score hints)
    if item.item_type == "lost":
        item_matches = (
            Match.query.filter_by(lost_item_id=item.id)
            .order_by(Match.similarity_score.desc())
            .all()
        )
    else:
        item_matches = (
            Match.query.filter_by(found_item_id=item.id)
            .order_by(Match.similarity_score.desc())
            .all()
        )

    existing_user_claim = None
    if user:
        existing_user_claim = Claim.query.filter_by(
            item_id=item.id, claimant_id=user.id
        ).first()

    return render_template(
        "item_detail.html",
        item=item,
        is_owner_or_admin=is_owner_or_admin,
        item_matches=item_matches,
        existing_user_claim=existing_user_claim,
    )


@items_bp.route("/items/<int:item_id>/claim", methods=["POST"])
@login_required
def submit_claim(item_id: int):
    """Submit a protected ownership claim on an approved found item."""
    user = get_current_user()
    item = db.get_or_404(Item, item_id)

    if item.item_type != "found" or item.status != "approved":
        flash("Ownership claims can only be submitted on active approved found items.", "warning")
        return redirect(url_for("items.item_detail", item_id=item.id))

    if item.user_id == user.id:
        flash("You cannot submit an ownership claim on an item you reported yourself.", "danger")
        return redirect(url_for("items.item_detail", item_id=item.id))

    existing = Claim.query.filter_by(item_id=item.id, claimant_id=user.id).first()
    if existing and existing.status == "pending":
        flash("You already have a pending claim for this item.", "info")
        return redirect(url_for("items.item_detail", item_id=item.id))

    claim_description = (request.form.get("claim_description") or "").strip()
    distinctive_features = (request.form.get("distinctive_features") or "").strip()
    supporting_info = (request.form.get("supporting_info") or "").strip()

    if len(claim_description) < 10 or len(distinctive_features) < 5:
        flash(
            "Please provide both a detailed item description and distinctive identifying features.",
            "danger",
        )
        return redirect(url_for("items.item_detail", item_id=item.id))

    claim = Claim(
        item_id=item.id,
        claimant_id=user.id,
        claim_description=claim_description,
        distinctive_features=distinctive_features,
        supporting_info=supporting_info or None,
        status="pending",
    )
    db.session.add(claim)

    # Notify item finder and admins without exposing private claim text to finder
    create_notification(
        user_id=item.user_id,
        message=f"An ownership claim has been submitted for '{item.item_name}' and is awaiting administrator verification.",
        link=url_for("items.item_detail", item_id=item.id),
    )
    notify_admins(
        f"New ownership claim submitted by {user.name} for '{item.item_name}'.",
        link=url_for("admin.admin_dashboard"),
    )
    db.session.commit()

    flash("Your ownership claim has been submitted securely for administrator review.", "success")
    return redirect(url_for("items.item_detail", item_id=item.id))


# ---------------------------------------------------------------------------
# RESTful JSON Endpoints (Items, Stats, and AI Chatbot Assistant)
# ---------------------------------------------------------------------------


@items_bp.route("/api/items", methods=["GET"])
def api_items():
    """REST endpoint returning approved found items (sensitive details omitted)."""
    search = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    query = Item.query.filter_by(item_type="found", status="approved")
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(Item.item_name.ilike(pattern), Item.description.ilike(pattern), Item.location.ilike(pattern))
        )
    if category:
        query = query.filter_by(category=category)
    results = query.order_by(Item.created_at.desc()).limit(25).all()
    return jsonify({"count": len(results), "items": [i.to_public_dict() for i in results]})


@items_bp.route("/api/stats", methods=["GET"])
def api_stats():
    """REST endpoint returning live platform statistics."""
    return jsonify(_get_platform_stats())


@items_bp.route("/api/chatbot", methods=["POST"])
def api_chatbot():
    """
    Lightweight rule-based + live database search website assistant.
    Requires no external paid API.
    """
    payload = request.get_json(silent=True) or {}
    msg = (payload.get("message") or "").strip()
    lower = msg.lower()

    if not msg:
        return jsonify({"reply": "Hi! Ask me how AI matching works, how to report or claim an item, or ask me to search found items (e.g., 'search blue backpack').", "links": []})

    # Check if user is asking to search for an item
    search_triggers = ("search ", "find ", "looking for ", "lost my ", "any ", "check ")
    if any(lower.startswith(t) or f" {t}" in f" {lower}" for t in search_triggers) and not any(
        w in lower for w in ("how", "work", "explain", "score", "ai")
    ):
        keywords = lower
        for prefix in ("search for ", "search ", "find ", "looking for ", "lost my ", "check for ", "check ", "any "):
            keywords = keywords.replace(prefix, " ")
        tokens = [t for t in keywords.split() if len(t) > 2 and t not in ("item", "items", "lost", "found")]
        if tokens:
            filters = [
                or_(
                    Item.item_name.ilike(f"%{tok}%"),
                    Item.description.ilike(f"%{tok}%"),
                    Item.category.ilike(f"%{tok}%"),
                    Item.location.ilike(f"%{tok}%"),
                )
                for tok in tokens[:3]
            ]
            found = (
                Item.query.filter_by(item_type="found", status="approved")
                .filter(or_(*filters))
                .order_by(Item.created_at.desc())
                .limit(3)
                .all()
            )
            if found:
                links = [
                    {
                        "label": f"{it.item_name} ({it.location})",
                        "url": url_for("items.item_detail", item_id=it.id),
                    }
                    for it in found
                ]
                return jsonify({
                    "reply": f"I searched our approved found items and found {len(found)} potential item(s) matching '{' '.join(tokens)}':",
                    "links": links,
                })
            return jsonify({
                "reply": f"I didn't find an exact approved found item for '{' '.join(tokens)}' right now. You can report it as lost so our AI automatically alerts you if it turns up!",
                "links": [
                    {"label": "Report Lost Item", "url": url_for("items.report_lost")},
                    {"label": "Browse All Found Items", "url": url_for("items.browse")},
                ],
            })

    if any(k in lower for k in ("hello", "hi", "hey", "help")):
        return jsonify({
            "reply": "Hello! I'm the Lost & Found AI Assistant. I can help you report lost/found belongings, explain our AI matching score, search found items, or navigate the site.",
            "links": [
                {"label": "Report Lost Item", "url": url_for("items.report_lost")},
                {"label": "Report Found Item", "url": url_for("items.report_found")},
                {"label": "Browse Found Items", "url": url_for("items.browse")},
            ],
        })

    if any(k in lower for k in ("report lost", "lost item", "lost something", "missing")):
        return jsonify({
            "reply": "To report a lost item: click 'Report Lost Item', upload a photo if you have one, enter the category, description, date, and last seen location. Our AI immediately compares it against all found items!",
            "links": [{"label": "Go to Report Lost Form", "url": url_for("items.report_lost")}],
        })

    if any(k in lower for k in ("report found", "found item", "found something", "picked up")):
        return jsonify({
            "reply": "Thank you for reporting a found item! Use 'Report Found Item' to upload a photo and location. Avoid posting sensitive numbers publicly—use the private details field for verification.",
            "links": [{"label": "Go to Report Found Form", "url": url_for("items.report_found")}],
        })

    if any(k in lower for k in ("ai", "match", "score", "similarity", "how it works", "algorithm")):
        return jsonify({
            "reply": "Our AI Smart Matching Engine combines 5 signals: Text Similarity via TF-IDF & cosine similarity (35%), Image Visual Features via color/layout/dHash/edge analysis (35%), Category (15%), Location proximity (10%), and Date proximity (5%). Missing images trigger automatic weight normalization. Matches are suggestions, not confirmed identities.",
            "links": [{"label": "View My AI Matches", "url": url_for("matching.view_matches")}],
        })

    if any(k in lower for k in ("claim", "verify", "ownership", "return", "proof")):
        return jsonify({
            "reply": "To claim an item, open the found item's details page and submit an Ownership Claim with distinctive features only the real owner would know. An administrator reviews your proof before marking the item returned.",
            "links": [{"label": "Browse Found Items", "url": url_for("items.browse")}],
        })

    if any(k in lower for k in ("admin", "dashboard", "notifications", "profile")):
        return jsonify({
            "reply": "You can track your reports, AI recommendations, and alerts from your Dashboard or Notifications page.",
            "links": [
                {"label": "Open Dashboard", "url": url_for("items.dashboard")},
                {"label": "View Notifications", "url": url_for("notifications.list_notifications")},
            ],
        })

    return jsonify({
        "reply": "I can help with reporting lost/found items, explaining AI matching scores, claiming ownership, or searching found items (try typing: 'search ID card' or 'search backpack').",
        "links": [
            {"label": "Browse Items", "url": url_for("items.browse")},
            {"label": "Report Lost", "url": url_for("items.report_lost")},
        ],
    })
