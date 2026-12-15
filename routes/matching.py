"""Routes and REST APIs for viewing and running AI smart matches."""
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy import or_

from models import db, Item, Match
from routes.auth import get_current_user, login_required
from services.ai_matching import run_matching_for_item

matching_bp = Blueprint("matching", __name__)


@matching_bp.route("/matches")
@login_required
def view_matches():
    """Display potential AI matches for a specific item or all of the user's items."""
    user = get_current_user()
    item_id = request.args.get("item_id", type=int)
    is_new_report = request.args.get("new", type=int) == 1

    target_item = None
    if item_id:
        target_item = db.get_or_404(Item, item_id)
        if target_item.user_id != user.id and not user.is_admin:
            flash("You can only view AI match reports for your own submitted items.", "warning")
            return redirect(url_for("matching.view_matches"))

        if target_item.item_type == "lost":
            matches = (
                Match.query.filter_by(lost_item_id=target_item.id)
                .order_by(Match.similarity_score.desc())
                .all()
            )
        else:
            matches = (
                Match.query.filter_by(found_item_id=target_item.id)
                .order_by(Match.similarity_score.desc())
                .all()
            )
    else:
        my_item_ids = [i.id for i in Item.query.filter_by(user_id=user.id).all()]
        if my_item_ids:
            matches = (
                Match.query.filter(
                    or_(
                        Match.lost_item_id.in_(my_item_ids),
                        Match.found_item_id.in_(my_item_ids),
                    )
                )
                .order_by(Match.similarity_score.desc())
                .all()
            )
        else:
            matches = []

    my_items = Item.query.filter_by(user_id=user.id).order_by(Item.created_at.desc()).all()
    return render_template(
        "matches.html",
        matches=matches,
        target_item=target_item,
        my_items=my_items,
        is_new_report=is_new_report,
    )


@matching_bp.route("/matches/rescan/<int:item_id>", methods=["POST"])
@login_required
def rescan_item(item_id: int):
    """Re-run the AI matching engine on demand for an item."""
    user = get_current_user()
    item = db.get_or_404(Item, item_id)
    if item.user_id != user.id and not user.is_admin:
        flash("Unauthorized action.", "danger")
        return redirect(url_for("matching.view_matches"))

    if item.status != "approved":
        flash("AI matching only runs on approved active items.", "warning")
        return redirect(url_for("matching.view_matches", item_id=item.id))

    matches = run_matching_for_item(
        item,
        static_dir=current_app.static_folder,
        threshold=current_app.config["MATCH_THRESHOLD"],
        notify_users=False,
    )
    flash(f"AI re-scan complete. Found {len(matches)} potential match(es) above threshold.", "success")
    return redirect(url_for("matching.view_matches", item_id=item.id))


@matching_bp.route("/api/matches/<int:item_id>", methods=["GET"])
@login_required
def api_item_matches(item_id: int):
    """REST endpoint returning AI match scores & explanations for an item."""
    user = get_current_user()
    item = db.get_or_404(Item, item_id)
    if item.user_id != user.id and not user.is_admin:
        return jsonify({"error": "Forbidden"}), 403

    if item.item_type == "lost":
        matches = Match.query.filter_by(lost_item_id=item.id).order_by(Match.similarity_score.desc()).all()
    else:
        matches = Match.query.filter_by(found_item_id=item.id).order_by(Match.similarity_score.desc()).all()

    return jsonify({
        "item_id": item.id,
        "item_name": item.item_name,
        "matches": [m.to_dict() for m in matches],
    })
