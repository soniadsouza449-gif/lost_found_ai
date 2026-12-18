"""Sample demonstration data seeder with generated local item images and real AI matching."""
import os
from datetime import date, timedelta
from flask import has_request_context, url_for
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.exc import IntegrityError

from models import db, Item, Notification, User
from services.ai_matching import run_matching_for_item


def _generate_sample_image(
    dest_path: str,
    bg_color: tuple,
    accent_color: tuple,
    shape: str,
    label: str,
) -> None:
    """Create a clean, realistic sample illustration image for demonstration items."""
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    img = Image.new("RGB", (600, 420), (242, 246, 252))
    draw = ImageDraw.Draw(img)

    # Subtle background frame
    draw.rounded_rectangle([24, 24, 576, 396], radius=24, fill=bg_color, outline=accent_color, width=4)

    if shape == "card":
        draw.rounded_rectangle([110, 95, 490, 325], radius=18, fill=(255, 255, 255), outline=accent_color, width=5)
        draw.rectangle([110, 95, 490, 145], fill=accent_color)
        draw.rounded_rectangle([140, 170, 225, 265], radius=10, fill=(205, 220, 245))
        draw.rectangle([250, 175, 455, 195], fill=(15, 41, 74))
        draw.rectangle([250, 212, 415, 228], fill=(100, 130, 170))
        draw.rectangle([250, 244, 385, 260], fill=(140, 165, 200))
    elif shape == "backpack":
        draw.rounded_rectangle([185, 90, 415, 345], radius=45, fill=accent_color, outline=(255, 255, 255), width=4)
        draw.rounded_rectangle([220, 200, 380, 310], radius=18, fill=bg_color)
        draw.arc([245, 55, 355, 125], start=180, end=360, fill=accent_color, width=12)
    elif shape == "earbuds":
        draw.rounded_rectangle([195, 110, 405, 315], radius=55, fill=(250, 252, 255), outline=accent_color, width=5)
        draw.line([195, 185, 405, 185], fill=accent_color, width=4)
        draw.ellipse([285, 215, 315, 245], fill=(56, 189, 248))
    elif shape == "keys":
        draw.ellipse([175, 135, 265, 225], outline=accent_color, width=10)
        draw.rectangle([255, 172, 420, 190], fill=accent_color)
        draw.rectangle([365, 190, 385, 220], fill=accent_color)
        draw.rectangle([395, 190, 415, 212], fill=accent_color)
        draw.rounded_rectangle([135, 220, 235, 290], radius=16, fill=(14, 165, 233))
    elif shape == "watch":
        draw.rectangle([272, 60, 328, 360], fill=(30, 41, 59))
        draw.rounded_rectangle([240, 135, 360, 285], radius=26, fill=(15, 23, 42), outline=accent_color, width=5)
        draw.ellipse([272, 182, 328, 238], outline=(56, 189, 248), width=4)
    elif shape == "notebook":
        draw.rounded_rectangle([175, 80, 425, 340], radius=16, fill=accent_color)
        draw.rectangle([175, 80, 212, 340], fill=(15, 23, 42))
        draw.rounded_rectangle([240, 135, 385, 195], radius=8, fill=(255, 255, 255))

    # Footer badge
    font = ImageFont.load_default()
    draw.rounded_rectangle([155, 348, 445, 382], radius=10, fill=(10, 25, 47))
    draw.text((178, 359), label[:36], fill=(255, 255, 255), font=font)
    img.save(dest_path, format="JPEG", quality=90)


def seed_database(static_dir: str, allow_generate_images: bool = True) -> None:
    """Populate initial demonstration users, items, and genuine AI matches if DB is empty."""
    if User.query.first() is not None:
        return

    # 1. Create Demo Users & Admin
    admin = User(name="Dr. Priya Nair (Admin)", email="admin@lostfound.edu", role="admin", is_active=True)
    admin.set_password("Admin@123")

    student1 = User(name="Aarav Sharma", email="aarav@college.edu", role="user", is_active=True)
    student1.set_password("Student@123")

    student2 = User(name="Meera Krishnan", email="meera@college.edu", role="user", is_active=True)
    student2.set_password("Student@123")

    student3 = User(name="Rohan Verma", email="rohan@college.edu", role="user", is_active=True)
    student3.set_password("Student@123")

    db.session.add_all([admin, student1, student2, student3])
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return

    # 2. Generate local demonstration item images only during writable local dev
    if allow_generate_images and static_dir and os.access(static_dir, os.W_OK):
        samples_dir = os.path.join(static_dir, "images", "samples")
        img_specs = {
            "id_lost.jpg": ((224, 242, 254), (15, 41, 74), "card", "STUDENT ID CARD - CSE"),
            "id_found.jpg": ((219, 234, 254), (15, 41, 74), "card", "FOUND COLLEGE ID CARD"),
            "bag_lost.jpg": ((226, 232, 240), (30, 58, 138), "backpack", "NAVY DELL LAPTOP BAG"),
            "bag_found.jpg": ((219, 234, 254), (29, 78, 216), "backpack", "BLUE BACKPACK FOUND"),
            "earbuds_found.jpg": ((224, 242, 254), (2, 132, 199), "earbuds", "WHITE WIRELESS EARBUDS"),
            "keys_found.jpg": ((241, 245, 249), (51, 65, 85), "keys", "SILVER KEYCHAIN & TAG"),
            "watch_found.jpg": ((224, 242, 254), (56, 189, 248), "watch", "BLACK SMARTWATCH"),
            "book_lost.jpg": ((254, 243, 199), (180, 83, 9), "notebook", "ENGINEERING LAB RECORD"),
        }
        for filename, args in img_specs.items():
            path = os.path.join(samples_dir, filename)
            if not os.path.exists(path):
                try:
                    _generate_sample_image(path, *args)
                except OSError:
                    pass

    today = date.today()

    demo_items = [
        Item(
            user_id=student1.id,
            item_name="College Student ID Card - Aarav",
            category="Identity Cards",
            description="Blue and white engineering college student identity card with navy lanyard and barcode on the back.",
            additional_details="Roll No: 24CSE104, Department of Computer Science",
            image_path="images/samples/id_lost.jpg",
            location="Main Library",
            date_reported=today - timedelta(days=2),
            item_type="lost",
            status="approved",
        ),
        Item(
            user_id=student2.id,
            item_name="Found Student Identity Card with Lanyard",
            category="Identity Cards",
            description="Found a blue and white college ID card near the second floor reading room desks in the library.",
            additional_details="Roll number ends with 104, Computer Science department badge",
            image_path="images/samples/id_found.jpg",
            location="Main Library",
            date_reported=today - timedelta(days=1),
            item_type="found",
            status="approved",
        ),
        Item(
            user_id=student1.id,
            item_name="Navy Blue Dell Laptop Backpack",
            category="Bags",
            description="Navy blue 15-inch Dell backpack with front zip pocket, water bottle mesh, and silver zipper pulls.",
            additional_details="Contains blue scientific calculator and notebook inside front pocket",
            image_path="images/samples/bag_lost.jpg",
            location="Computer Science Block",
            date_reported=today - timedelta(days=3),
            item_type="lost",
            status="approved",
        ),
        Item(
            user_id=student3.id,
            item_name="Blue Laptop Backpack",
            category="Bags",
            description="Found a dark blue Dell laptop bag left under bench 4 in CSE Seminar Hall.",
            additional_details="Has a calculator in front pocket",
            image_path="images/samples/bag_found.jpg",
            location="Computer Science Block",
            date_reported=today - timedelta(days=2),
            item_type="found",
            status="approved",
        ),
        Item(
            user_id=student2.id,
            item_name="White Wireless Earbuds Charging Case",
            category="Electronics",
            description="Compact glossy white wireless earbuds case with blue LED indicator found on cafeteria table.",
            additional_details="Small scratch near hinge, 80% battery",
            image_path="images/samples/earbuds_found.jpg",
            location="Central Cafeteria",
            date_reported=today - timedelta(days=1),
            item_type="found",
            status="approved",
        ),
        Item(
            user_id=student3.id,
            item_name="Silver Bike Keys with Blue Tag",
            category="Keys",
            description="Set of two silver metallic keys attached to a light blue rectangular plastic keychain tag.",
            additional_details="Tag has faded sticker reading B-12",
            image_path="images/samples/keys_found.jpg",
            location="Parking Area",
            date_reported=today - timedelta(days=4),
            item_type="found",
            status="approved",
        ),
        Item(
            user_id=student2.id,
            item_name="Black Digital Smartwatch",
            category="Accessories",
            description="Matte black silicone strap fitness smartwatch picked up near the basketball court bleachers.",
            additional_details="Custom blue analog watch face",
            image_path="images/samples/watch_found.jpg",
            location="Sports Complex",
            date_reported=today - timedelta(days=5),
            item_type="found",
            status="approved",
        ),
        Item(
            user_id=student3.id,
            item_name="Python & Data Structures Lab Record",
            category="Books and Stationery",
            description="Spiral-bound amber cover engineering lab manual with handwritten algorithm notes.",
            additional_details="Name written on page 3",
            image_path="images/samples/book_lost.jpg",
            location="Engineering Block A",
            date_reported=today - timedelta(days=2),
            item_type="lost",
            status="approved",
        ),
        Item(
            user_id=student1.id,
            item_name="Casio Scientific Calculator FX-991EX",
            category="Electronics",
            description="Black and silver Casio scientific calculator returned to owner after verification at Admin Desk.",
            additional_details="Initials A.S. on battery cover",
            image_path=None,
            location="Engineering Block B",
            date_reported=today - timedelta(days=6),
            item_type="found",
            status="returned",
        ),
    ]

    db.session.add_all(demo_items)
    db.session.commit()

    # 3. Run the actual AI matching engine across seeded items
    for item in demo_items:
        if item.status == "approved":
            run_matching_for_item(item, static_dir=static_dir, threshold=45.0, notify_users=True)

    admin_link = url_for("admin.admin_dashboard") if has_request_context() else "/admin/"
    db.session.add(
        Notification(
            user_id=admin.id,
            message="Demonstration dataset initialized with real AI-computed similarity scores.",
            link=admin_link,
        )
    )
    db.session.commit()
