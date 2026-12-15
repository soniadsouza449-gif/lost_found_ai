"""Administrator dashboard and RBAC management routes."""
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from models import db, Claim, Item, Match, User
from routes.auth import admin_required, get_current_user
from services.ai_matching import run_matching_for_item
from services.notification_service import create_notification

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@admin_required
def admin_dashboard():
    """Full admin overview: stats, claim verification queue, item moderation, user management."""
    stats = {
        "total_users": User.query.count(),
        "total_lost": Item.query.filter_by(item_type="lost").count(),
        "total_found": Item.query.filter_by(item_type="found").count(),
        "pending_claims": Claim.query.filter_by(status="pending").count(),
        "total_matches": Match.query.count(),
        "returned_items": Item.query.filter_by(status="returned").count(),
    }

    claims = Claim.query.order_by(Claim.status.asc(), Claim.created_at.desc()).all()
    items = Item.query.order_by(Item.created_at.desc()).all()
    users = User.query.order_by(User.created_at.desc()).all()
    top_matches = Match.query.order_by(Match.similarity_score.desc()).limit(15).all()

    cat_rows = (
        db.session.query(Item.category, func.count(Item.id))
        .group_by(Item.category)
        .order_by(func.count(Item.id).desc())
        .all()
    )
    chart_categories = {
        "labels": [r[0] for r in cat_rows] or ["None"],
        "counts": [r[1] for r in cat_rows] or [0],
    }

    status_rows = (
        db.session.query(Item.status, func.count(Item.id))
        .group_by(Item.status)
        .all()
    )
    chart_statuses = {
        "labels": [r[0].title() for r in status_rows] or ["None"],
        "counts": [r[1] for r in status_rows] or [0],
    }

    return render_template(
        "admin.html",
        stats=stats,
        claims=claims,
        items=items,
        users=users,
        top_matches=top_matches,
        chart_categories=chart_categories,
        chart_statuses=chart_statuses,
    )


@admin_bp.route("/items/<int:item_id>/status", methods=["POST"])
@admin_required
def update_item_status(item_id: int):
    """Approve, reject, or mark an item report as returned."""
    item = db.get_or_404(Item, item_id)
    new_status = (request.form.get("status") or "").strip()
    if new_status not in ("pending", "approved", "rejected", "returned"):
        flash("Invalid item status.", "danger")
        return redirect(url_for("admin.admin_dashboard"))

    old_status = item.status
    item.status = new_status
    db.session.commit()

    if new_status == "approved" and old_status != "approved":
        run_matching_for_item(
            item,
            static_dir=current_app.static_folder,
            threshold=current_app.config["MATCH_THRESHOLD"],
            notify_users=True,
        )

    create_notification(
        user_id=item.user_id,
        message=f"Administrator updated the status of your {item.item_type} report '{item.item_name}' to '{new_status.upper()}'.",
        link=url_for("items.item_detail", item_id=item.id),
        commit=True,
    )
    flash(f"Item '{item.item_name}' status updated to {new_status}.", "success")
    return redirect(url_for("admin.admin_dashboard"))


@admin_bp.route("/items/<int:item_id>/delete", methods=["POST"])
@admin_required
def delete_item(item_id: int):
    """Remove an inappropriate or spam item report."""
    item = db.get_or_404(Item, item_id)
    owner_id = item.user_id
    item_name = item.item_name
    db.session.delete(item)
    create_notification(
        user_id=owner_id,
        message=f"Your report '{item_name}' was removed by an administrator during moderation.",
        link=url_for("items.dashboard"),
    )
    db.session.commit()
    flash(f"Item '{item_name}' deleted.", "info")
    return redirect(url_for("admin.admin_dashboard"))


@admin_bp.route("/claims/<int:claim_id>/review", methods=["POST"])
@admin_required
def review_claim(claim_id: int):
    """Approve or reject an ownership claim and optionally mark the item as returned."""
    claim = db.get_or_404(Claim, claim_id)
    decision = (request.form.get("decision") or "").strip()
    admin_notes = (request.form.get("admin_notes") or "").strip()
    mark_returned = request.form.get("mark_returned") == "1"

    if decision not in ("approved", "rejected"):
        flash("Invalid claim decision.", "danger")
        return redirect(url_for("admin.admin_dashboard"))

    claim.status = decision
    if admin_notes:
        claim.admin_notes = admin_notes

    item = claim.item

    if decision == "approved":
        # Reject other pending claims on the same item
        other_claims = Claim.query.filter(
            Claim.item_id == item.id, Claim.id != claim.id, Claim.status == "pending"
        ).all()
        for other in other_claims:
            other.status = "rejected"
            other.admin_notes = "Another ownership claim was verified and approved."
            create_notification(
                user_id=other.claimant_id,
                message=f"Your ownership claim for '{item.item_name}' was not approved as another claim was verified.",
                link=url_for("items.item_detail", item_id=item.id),
            )

        if mark_returned:
            item.status = "returned"
            # Also mark matched lost items if user had reported one
            for match in item.found_matches:
                if match.lost_item and match.lost_item.user_id == claim.claimant_id:
                    match.lost_item.status = "returned"
            create_notification(
                user_id=claim.claimant_id,
                message=f"Great news! Your claim for '{item.item_name}' was APPROVED and the item is marked as RETURNED.",
                link=url_for("items.item_detail", item_id=item.id),
            )
            create_notification(
                user_id=item.user_id,
                message=f"The found item '{item.item_name}' you reported has been verified and marked as RETURNED to its owner!",
                link=url_for("items.item_detail", item_id=item.id),
            )
        else:
            create_notification(
                user_id=claim.claimant_id,
                message=f"Your ownership claim for '{item.item_name}' was APPROVED! Please coordinate pickup at the Campus Lost & Found Desk.",
                link=url_for("items.item_detail", item_id=item.id),
            )
            create_notification(
                user_id=item.user_id,
                message=f"An ownership claim for '{item.item_name}' was approved by an administrator.",
                link=url_for("items.item_detail", item_id=item.id),
            )
    else:
        create_notification(
            user_id=claim.claimant_id,
            message=f"Your ownership claim for '{item.item_name}' was rejected."
            + (f" Note: {admin_notes}" if admin_notes else ""),
            link=url_for("items.item_detail", item_id=item.id),
        )

    db.session.commit()
    flash(f"Claim #{claim.id} marked as {decision}.", "success")
    return redirect(url_for("admin.admin_dashboard"))


@admin_bp.route("/users/<int:user_id>/toggle-active", methods=["POST"])
@admin_required
def toggle_user_active(user_id: int):
    """Activate or suspend a user account."""
    current_admin = get_current_user()
    target = db.get_or_404(User, user_id)
    if target.id == current_admin.id:
        flash("You cannot deactivate your own administrator account.", "warning")
        return redirect(url_for("admin.admin_dashboard"))

    target.is_active = not target.is_active
    db.session.commit()
    state = "activated" if target.is_active else "deactivated"
    flash(f"User {target.name} has been {state}.", "info")
    return redirect(url_for("admin.admin_dashboard"))


@admin_bp.route("/users/<int:user_id>/toggle-role", methods=["POST"])
@admin_required
def toggle_user_role(user_id: int):
    """Promote or demote user role safely."""
    current_admin = get_current_user()
    target = db.get_or_404(User, user_id)
    if target.id == current_admin.id:
        flash("You cannot change your own role.", "warning")
        return redirect(url_for("admin.admin_dashboard"))

    target.role = "admin" if target.role == "user" else "user"
    db.session.commit()
    flash(f"{target.name} is now a(n) {target.role}.", "success")
    return redirect(url_for("admin.admin_dashboard"))
