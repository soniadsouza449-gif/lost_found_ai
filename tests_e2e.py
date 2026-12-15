"""Automated End-to-End Workflow Test for Lost & Found AI (Section 20 checklist)."""
import io
import os
import re
import tempfile
from PIL import Image

from config import Config


def _make_test_image_bytes(color=(30, 80, 180)) -> io.BytesIO:
    """Create a valid in-memory JPEG image for upload testing."""
    buf = io.BytesIO()
    img = Image.new("RGB", (240, 180), color=color)
    img.save(buf, format="JPEG")
    buf.seek(0)
    return buf


def _extract_csrf(html: str) -> str:
    m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert m, "CSRF token not found in HTML response"
    return m.group(1)


def _run_workflow(app, client, db, Claim, Item, Match, Notification, User):
    # 1. Open home page
    res = client.get("/")
    assert res.status_code == 200
    assert b"Lost Something? Let AI Help You Find It." in res.data
    print("[PASS] 1. Home page loaded with hero and live stats")

    # 2. Register a new user (User A - loses item)
    reg_page = client.get("/register").data.decode()
    csrf = _extract_csrf(reg_page)
    res = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "name": "Test Student Alpha",
            "email": "alpha@college.edu",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Welcome, Test Student Alpha" in res.data
    print("[PASS] 2-3. Registered and logged in User A")

    # 4. User A reports a lost item with an image
    lost_page = client.get("/report-lost").data.decode()
    csrf = _extract_csrf(lost_page)
    res = client.post(
        "/report-lost",
        data={
            "csrf_token": csrf,
            "item_name": "Blue Sony Wireless Headphones",
            "category": "Electronics",
            "description": "Over-ear navy blue Sony WH-CH720N wireless headphones with silver logo.",
            "date_reported": "2026-12-14",
            "location": "Main Library",
            "additional_details": "Small scratch on left earcup, serial ends 9921",
            "image": (_make_test_image_bytes((20, 65, 160)), "sony_lost.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    with app.app_context():
        lost_item = Item.query.filter_by(item_name="Blue Sony Wireless Headphones").first()
        assert lost_item is not None
        lost_id = lost_item.id
    print(f"[PASS] 4. Reported lost item #{lost_id} with image validation")

    # Logout User A
    csrf = _extract_csrf(client.get("/dashboard").data.decode())
    client.post("/logout", data={"csrf_token": csrf}, follow_redirects=True)

    # 5. Register/Login User B (finds item)
    csrf = _extract_csrf(client.get("/register").data.decode())
    res = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "name": "Test Finder Beta",
            "email": "beta@college.edu",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200

    # 6 & 7. Report a found item with similar details -> triggers AI matching engine
    found_page = client.get("/report-found").data.decode()
    csrf = _extract_csrf(found_page)
    res = client.post(
        "/report-found",
        data={
            "csrf_token": csrf,
            "item_name": "Navy Blue Sony Headphones",
            "category": "Electronics",
            "description": "Found navy blue Sony wireless over-ear headphones on library study desk.",
            "date_reported": "2026-12-15",
            "location": "Main Library",
            "additional_details": "Left earcup has a faint scratch",
            "image": (_make_test_image_bytes((25, 70, 165)), "sony_found.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200

    # 8 & 9. Verify real AI matching score & notifications generated
    with app.app_context():
        found_item = Item.query.filter_by(item_name="Navy Blue Sony Headphones").first()
        assert found_item is not None
        found_id = found_item.id
        match = Match.query.filter_by(lost_item_id=lost_id, found_item_id=found_id).first()
        assert match is not None, "Expected AI match between similar lost and found items"
        assert match.similarity_score > 50.0, f"Unexpectedly low match score: {match.similarity_score}"
        alpha = User.query.filter_by(email="alpha@college.edu").first()
        alpha_notifs = Notification.query.filter_by(user_id=alpha.id).all()
        assert any("AI Match Alert" in n.message for n in alpha_notifs)
        print(f"[PASS] 6-9. AI Matching Engine scored pair at {match.similarity_score}% & generated notifications")

    # Logout User B, login User A to view match & submit claim
    csrf = _extract_csrf(client.get("/dashboard").data.decode())
    client.post("/logout", data={"csrf_token": csrf}, follow_redirects=True)

    csrf = _extract_csrf(client.get("/login").data.decode())
    client.post(
        "/login",
        data={"csrf_token": csrf, "email": "alpha@college.edu", "password": "Password123"},
        follow_redirects=True,
    )

    # Verify Browse & Chatbot API
    browse_res = client.get("/browse?q=Sony")
    assert browse_res.status_code == 200
    assert b"Navy Blue Sony Headphones" in browse_res.data
    assert b"faint scratch" not in browse_res.data  # Private details hidden publicly!

    chat_csrf = _extract_csrf(browse_res.data.decode())
    chat_res = client.post(
        "/api/chatbot",
        json={"message": "search Sony headphones"},
        headers={"X-CSRFToken": chat_csrf},
    )
    assert chat_res.status_code == 200
    chat_data = chat_res.get_json()
    assert "sony" in chat_data["reply"].lower()
    assert any("Navy Blue Sony Headphones" in lnk["label"] for lnk in chat_data["links"])
    print("[PASS] Browse search, private-detail protection & AI Chatbot verified")

    # Verify Dashboard, Matches, Notifications, Profile & REST APIs
    assert client.get("/dashboard").status_code == 200
    assert client.get(f"/matches?item_id={lost_id}").status_code == 200
    assert client.get("/notifications").status_code == 200
    assert client.get("/profile").status_code == 200
    assert client.get("/api/items").status_code == 200
    assert client.get("/api/stats").status_code == 200
    assert client.get(f"/api/matches/{lost_id}").status_code == 200
    print("[PASS] Dashboard, Matches, Notifications, Profile & REST APIs verified")

    # 10. Submit ownership claim
    detail_html = client.get(f"/items/{found_id}").data.decode()
    csrf = _extract_csrf(detail_html)
    res = client.post(
        f"/items/{found_id}/claim",
        data={
            "csrf_token": csrf,
            "claim_description": "My navy Sony WH-CH720N headphones lost in Main Library.",
            "distinctive_features": "Scratch on left earcup, serial ends 9921",
            "supporting_info": "Student ID 24CSE99",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"submitted securely for administrator review" in res.data
    print("[PASS] 10. Ownership claim submitted by User A")

    # Logout User A
    csrf = _extract_csrf(client.get("/dashboard").data.decode())
    client.post("/logout", data={"csrf_token": csrf}, follow_redirects=True)

    # 11. Login as Administrator
    csrf = _extract_csrf(client.get("/login").data.decode())
    res = client.post(
        "/login",
        data={"csrf_token": csrf, "email": "admin@lostfound.edu", "password": "Admin@123"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Administrator Dashboard" in res.data

    # 12 & 13. Approve claim & mark item as returned
    with app.app_context():
        claim = Claim.query.filter_by(item_id=found_id).first()
        assert claim is not None
        claim_id = claim.id

    admin_html = client.get("/admin/").data.decode()
    csrf = _extract_csrf(admin_html)
    res = client.post(
        f"/admin/claims/{claim_id}/review",
        data={
            "csrf_token": csrf,
            "decision": "approved",
            "mark_returned": "1",
            "admin_notes": "Verified scratch on left earcup and student ID.",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200

    # 14. Verify database states & dashboard statistics
    with app.app_context():
        assert db.session.get(Claim, claim_id).status == "approved"
        assert db.session.get(Item, found_id).status == "returned"
        assert db.session.get(Item, lost_id).status == "returned"
        returned_total = Item.query.filter_by(status="returned").count()
        assert returned_total >= 2  # Seeded Casio calculator + Sony headphones
    print("[PASS] 11-14. Admin approved claim, marked item returned & verified live DB stats")
    print("\nALL END-TO-END WORKFLOW TESTS PASSED!")


def run_e2e():
    with tempfile.TemporaryDirectory() as tmpdir:
        class TestConfig(Config):
            TESTING = True
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{os.path.join(tmpdir, 'test.db')}"
            UPLOAD_FOLDER = os.path.join(tmpdir, "uploads")

        from app import create_app
        from models import db, Claim, Item, Match, Notification, User

        app = create_app(TestConfig)
        client = app.test_client()
        try:
            _run_workflow(app, client, db, Claim, Item, Match, Notification, User)
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    run_e2e()
