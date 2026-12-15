# Lost & Found AI
### Intelligent AI-Powered Lost and Found Management System

**Lost & Found AI** is a full-stack Flask web application designed for college campus lost-and-found recovery. It combines **NLP text similarity**, **computer-vision image feature matching**, **campus location & temporal proximity**, **privacy-preserving ownership claim verification**, and an **administrator review console**—without requiring any paid APIs or external cloud AI services.

---

## Key Features

- **AI Smart Matching Engine (`services/ai_matching.py`)**:
  - Compares Lost reports against Found reports (and vice versa) using a deterministic weighted scoring model (0–100%):
    - **Text Similarity (35%)**: `scikit-learn` TF-IDF (`ngram_range=(1,2)`) + cosine similarity + token Jaccard + fuzzy item-name matching (with a pure-Python TF-IDF fallback).
    - **Image Similarity (35%)**: Modular `ImageAnalysisService` (`services/image_analysis.py`) extracting quantized HSV color histograms, 4×4 spatial RGB grid moments, 64-bit perceptual difference hashes (dHash), and edge gradient histograms.
    - **Category Similarity (15%)**: Exact match + semantic related-category scoring.
    - **Location Proximity (10%)**: Normalized campus-zone matching (expands abbreviations such as `CS` → `computer science`, `lib` → `library`, `canteen` → `cafeteria`).
    - **Date Proximity (5%)**: Smooth temporal decay over reporting dates.
  - **Dynamic Weight Re-Normalization**: If either item lacks an uploaded photo, the 35% image weight is redistributed proportionally across the remaining signals so scores stay accurately calibrated on a 0–100 scale.
  - **Transparent Explainability**: Every match includes a human-readable explanation and is clearly labeled as a **potential match**, not a confirmed identity.
- **Privacy-First Claim Verification**:
  - Sensitive identifying details (`additional_details`) and ownership claim proofs (`claims`) are never exposed publicly in Browse or REST APIs.
  - Administrators compare claimant proofs side-by-side with hidden finder notes before approving or rejecting claims and marking items as **Returned**.
- **Interactive AI Assistant Chatbot**:
  - Floating rule-based + live SQLite search assistant (`/api/chatbot`) requiring zero paid LLM APIs.
- **Modern SaaS UI & Dark Mode**:
  - Bootstrap 5, Font Awesome, Chart.js analytics, responsive dashboard sidebar, drag-and-drop image upload previews, loading animations, and Light/Dark mode persisted in `localStorage`.
- **Security**:
  - Password hashing (`werkzeug.security`), HTTP-only sessions, CSRF protection (`Flask-WTF`), role-based access control (`@admin_required`), file type & magic-byte validation via Pillow, and 5 MB upload size enforcement.

---

## Project Structure

```text
lost_found_ai/
├── app.py                   # Flask application factory & error handlers
├── config.py                # Configuration, categories, weights & upload limits
├── models.py                # SQLAlchemy ORM models (User, Item, Match, Claim, Notification)
├── seed_data.py             # Sample demonstration data + local item image generator
├── requirements.txt         # Python dependencies
├── tests_e2e.py             # End-to-end automated workflow verification
├── routes/
│   ├── auth.py              # Register, login, logout, profile, RBAC decorators
│   ├── items.py             # Landing page, dashboard, report forms, browse, claims & REST APIs
│   ├── matching.py          # AI match viewer, on-demand re-scan & JSON match API
│   ├── notifications.py     # Internal notifications & unread-count API
│   └── admin.py             # Admin console, claim verification, moderation & user management
├── services/
│   ├── ai_matching.py       # Multi-signal TF-IDF + CV matching engine
│   ├── image_analysis.py    # Modular Pillow + NumPy visual feature extractor
│   └── notification_service.py
├── templates/               # Jinja2 HTML templates (base, index, dashboard, admin, etc.)
├── static/
│   ├── css/style.css        # Navy, White & Light Blue SaaS theme + Dark mode
│   ├── js/main.js           # Theme toggle, drag-drop preview, loading overlay & chatbot
│   ├── images/samples/      # Generated demonstration images
│   └── uploads/             # User-uploaded item images
└── instance/                # SQLite database (lost_found.db)
```

---

## Demonstration Accounts

On first launch, `seed_data.py` automatically populates sample students, sample lost/found reports with local images, and genuine AI-computed matches.

| Role | Email | Password |
| :--- | :--- | :--- |
| **Administrator** | `admin@lostfound.edu` | `Admin@123` |
| **Student (Demo 1)** | `aarav@college.edu` | `Student@123` |
| **Student (Demo 2)** | `meera@college.edu` | `Student@123` |
| **Student (Demo 3)** | `rohan@college.edu` | `Student@123` |

---

## Installation & Running Locally

### 1. Prerequisites
- Python 3.10+ (with `pip`)

### 2. Create Virtual Environment & Install Dependencies
```bash
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

pip install -r requirements.txt
```

### 3. Run the Application
```bash
python app.py
```
Open your browser and visit: **http://127.0.0.1:5000**

### 4. Run End-to-End Tests
```bash
python tests_e2e.py
```

---

## Lightweight AI Architecture & Limitations

To ensure the system runs smoothly on any student laptop without GPU hardware, large downloads, or paid API keys:
- **Text Matching** uses TF-IDF + cosine similarity rather than a multi-hundred-MB transformer embedding model. Synonyms outside the campus location dictionary may receive lower lexical overlap unless words share stems or n-grams.
- **Image Matching** uses HSV color histograms, 4×4 spatial RGB grids, perceptual dHash, and edge gradient histograms via Pillow + NumPy instead of deep CNN/CLIP embeddings. Extreme lighting differences or heavily cropped photos may yield lower visual similarity scores.
- **Upgrade Path**: `services/image_analysis.py` exposes `ImageAnalysisService.extract_features()` and `compare_images()`, allowing drop-in replacement with MobileNetV2, ResNet50, or OpenCLIP embeddings in future iterations.
