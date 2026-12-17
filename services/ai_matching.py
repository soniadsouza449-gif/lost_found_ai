"""AI Smart Matching Engine for Lost & Found AI."""
import math
import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple
from flask import has_request_context, url_for

from models import db, Item, Match
from services.image_analysis import ImageAnalysisService
from services.notification_service import create_notification

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity as sk_cosine_similarity

    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False


STOP_WORDS = {
    "a", "an", "the", "is", "it", "in", "on", "at", "of", "for", "to", "with",
    "and", "or", "near", "by", "from", "my", "i", "was", "were", "has", "have",
    "this", "that", "lost", "found", "item", "around", "inside", "outside",
}

# Related category pairs receive partial category similarity instead of 0
RELATED_CATEGORIES = {
    frozenset({"Identity Cards", "Documents"}): 0.45,
    frozenset({"Electronics", "Accessories"}): 0.30,
    frozenset({"Bags", "Accessories"}): 0.25,
    frozenset({"Keys", "Accessories"}): 0.25,
    frozenset({"Books and Stationery", "Documents"}): 0.30,
    frozenset({"Bags", "Clothing"}): 0.15,
}

LOCATION_SYNONYMS = {
    "lib": "library",
    "cs": "computer science",
    "cse": "computer science",
    "canteen": "cafeteria",
    "cafe": "cafeteria",
    "mess": "cafeteria",
    "aud": "auditorium",
    "audi": "auditorium",
    "blk": "block",
    "dept": "department",
    "eng": "engineering",
    "engg": "engineering",
    "admin": "administration",
    "ground": "sports complex",
    "parking": "parking area",
}

BASE_WEIGHTS = {
    "text": 0.35,
    "image": 0.35,
    "category": 0.15,
    "location": 0.10,
    "date": 0.05,
}


def _tokenize(text: str) -> List[str]:
    """Normalize and tokenize text while removing common stop words."""
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [t for t in tokens if t not in STOP_WORDS and len(t) > 1]


def _normalize_location(location: str) -> str:
    """Normalize campus location strings and expand common abbreviations."""
    words = re.findall(r"[a-z0-9]+", (location or "").lower())
    expanded = [LOCATION_SYNONYMS.get(w, w) for w in words]
    return " ".join(expanded)


def compute_text_similarity(item_a: Item, item_b: Item) -> Tuple[float, List[str]]:
    """
    Compute text similarity in [0, 1] between two items using TF-IDF cosine similarity
    plus meaningful token overlap, returning (score, shared_keywords).
    """
    text_a = " ".join(
        filter(
            None,
            [
                item_a.item_name,
                item_a.item_name,
                item_a.category,
                item_a.description,
                item_a.additional_details,
            ],
        )
    )
    text_b = " ".join(
        filter(
            None,
            [
                item_b.item_name,
                item_b.item_name,
                item_b.category,
                item_b.description,
                item_b.additional_details,
            ],
        )
    )

    tokens_a = _tokenize(text_a)
    tokens_b = _tokenize(text_b)
    if not tokens_a or not tokens_b:
        return 0.0, []

    set_a = set(tokens_a)
    set_b = set(tokens_b)
    shared = sorted(set_a & set_b)

    # TF-IDF Cosine Similarity
    tfidf_sim = 0.0
    if HAS_SKLEARN:
        try:
            vectorizer = TfidfVectorizer(
                stop_words="english",
                ngram_range=(1, 2),
                sublinear_tf=True,
            )
            matrix = vectorizer.fit_transform([text_a, text_b])
            tfidf_sim = float(sk_cosine_similarity(matrix[0:1], matrix[1:2])[0][0])
        except ValueError:
            tfidf_sim = 0.0
    else:
        # Lightweight pure-Python TF-IDF with 1-2 word n-grams and sublinear TF
        ngrams_a = tokens_a + [f"{tokens_a[i]} {tokens_a[i + 1]}" for i in range(len(tokens_a) - 1)]
        ngrams_b = tokens_b + [f"{tokens_b[i]} {tokens_b[i + 1]}" for i in range(len(tokens_b) - 1)]
        counts_a = Counter(ngrams_a)
        counts_b = Counter(ngrams_b)
        vocab = set(counts_a.keys()) | set(counts_b.keys())
        vec_a, vec_b = [], []
        for term in vocab:
            df = (1 if term in counts_a else 0) + (1 if term in counts_b else 0)
            idf = math.log((2 + 1) / (df + 1)) + 1.0
            tf_a = (1.0 + math.log(counts_a[term])) if counts_a[term] > 0 else 0.0
            tf_b = (1.0 + math.log(counts_b[term])) if counts_b[term] > 0 else 0.0
            vec_a.append(tf_a * idf)
            vec_b.append(tf_b * idf)
        dot = sum(x * y for x, y in zip(vec_a, vec_b))
        mag_a = math.sqrt(sum(x * x for x in vec_a))
        mag_b = math.sqrt(sum(y * y for y in vec_b))
        tfidf_sim = dot / (mag_a * mag_b) if mag_a > 0 and mag_b > 0 else 0.0

    # Token Jaccard + Item-Name Fuzzy Boost
    jaccard = len(shared) / len(set_a | set_b)
    name_fuzzy = SequenceMatcher(
        None, (item_a.item_name or "").lower(), (item_b.item_name or "").lower()
    ).ratio()

    combined = 0.65 * tfidf_sim + 0.20 * jaccard + 0.15 * name_fuzzy
    return max(0.0, min(1.0, combined)), shared[:6]


def compute_category_similarity(cat_a: str, cat_b: str) -> float:
    """Return 1.0 for exact category match, partial score for related categories, else 0.0."""
    if not cat_a or not cat_b:
        return 0.0
    if cat_a.strip().lower() == cat_b.strip().lower():
        return 1.0
    return RELATED_CATEGORIES.get(frozenset({cat_a, cat_b}), 0.0)


def compute_location_similarity(loc_a: str, loc_b: str) -> float:
    """Compute normalized location similarity in [0, 1] using token overlap & fuzzy match."""
    norm_a = _normalize_location(loc_a)
    norm_b = _normalize_location(loc_b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0

    tokens_a = set(norm_a.split())
    tokens_b = set(norm_b.split())
    token_overlap = len(tokens_a & tokens_b) / len(tokens_a | tokens_b) if (tokens_a | tokens_b) else 0.0
    seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
    return max(0.0, min(1.0, 0.55 * token_overlap + 0.45 * seq_ratio))


def compute_date_proximity(lost_item: Item, found_item: Item) -> Tuple[float, int]:
    """
    Compute date proximity score in [0, 1] and absolute day gap.
    Items reported closer in time score higher; found dates slightly after lost dates
    are treated naturally while large gaps decay smoothly over 30 days.
    """
    delta_days = (found_item.date_reported - lost_item.date_reported).days
    abs_days = abs(delta_days)

    if abs_days > 45:
        return 0.0, abs_days

    base_score = max(0.0, 1.0 - (abs_days / 30.0))
    # Slight penalty if item was reported found more than 2 days BEFORE it was reportedly lost
    if delta_days < -2:
        base_score *= 0.65
    return max(0.0, min(1.0, base_score)), abs_days


def evaluate_match(
    lost_item: Item,
    found_item: Item,
    image_service: ImageAnalysisService,
) -> Dict:
    """
    Evaluate a lost/found pair across all AI signals and return normalized scores
    (0-100), weights used, and a transparent human-readable explanation.
    """
    text_sim, shared_keywords = compute_text_similarity(lost_item, found_item)
    cat_sim = compute_category_similarity(lost_item.category, found_item.category)
    loc_sim = compute_location_similarity(lost_item.location, found_item.location)
    date_sim, abs_days = compute_date_proximity(lost_item, found_item)

    image_cmp = image_service.compare_images(lost_item.image_path, found_item.image_path)
    has_image_cmp = image_cmp is not None

    # Adjust weights dynamically if images are missing on either report
    weights = dict(BASE_WEIGHTS)
    if not has_image_cmp:
        removed_weight = weights.pop("image")
        remaining_total = sum(weights.values())
        for key in weights:
            weights[key] = weights[key] / remaining_total
        image_sim = None
    else:
        image_sim = image_cmp["score"]

    total_score_01 = (
        weights["text"] * text_sim
        + (weights["image"] * image_sim if has_image_cmp else 0.0)
        + weights["category"] * cat_sim
        + weights["location"] * loc_sim
        + weights["date"] * date_sim
    )
    overall_pct = round(max(0.0, min(100.0, total_score_01 * 100.0)), 1)

    # Build transparent explanation
    reasons = []
    if shared_keywords:
        reasons.append(f"keyword overlap ({', '.join(shared_keywords)}) with {round(text_sim * 100)}% text similarity")
    else:
        reasons.append(f"{round(text_sim * 100)}% text description similarity")

    if has_image_cmp:
        reasons.append(f"{round(image_sim * 100)}% visual image similarity ({image_cmp['summary']})")
    else:
        reasons.append("image comparison skipped (one or both reports lack photos; weights re-normalized)")

    if cat_sim == 1.0:
        reasons.append(f"exact category match ({lost_item.category})")
    elif cat_sim > 0:
        reasons.append(f"related categories ({lost_item.category} & {found_item.category})")
    else:
        reasons.append(f"different categories ({lost_item.category} vs {found_item.category})")

    if loc_sim >= 0.75:
        reasons.append(f"matching location proximity ({lost_item.location} / {found_item.location})")
    elif loc_sim >= 0.35:
        reasons.append(f"partial location match ({round(loc_sim * 100)}%)")

    if abs_days == 0:
        reasons.append("reported on the same day")
    elif abs_days <= 3:
        reasons.append(f"reported {abs_days} day(s) apart")
    else:
        reasons.append(f"reported {abs_days} days apart")

    explanation = (
        "AI Potential Match Analysis: "
        + "; ".join(reasons)
        + ". Note: This is an automated similarity suggestion, not a confirmed identity."
    )

    return {
        "similarity_score": overall_pct,
        "text_score": round(text_sim * 100.0, 1),
        "image_score": round(image_sim * 100.0, 1) if image_sim is not None else None,
        "category_score": round(cat_sim * 100.0, 1),
        "location_score": round(loc_sim * 100.0, 1),
        "date_score": round(date_sim * 100.0, 1),
        "match_explanation": explanation,
    }


def run_matching_for_item(
    target_item: Item,
    static_dir: str,
    threshold: float = 25.0,
    notify_users: bool = True,
) -> List[Match]:
    """
    Compare `target_item` against all approved active opposite-type items,
    upsert Match records above `threshold`, and notify owners of potential matches.
    """
    if target_item.status != "approved":
        return []

    opposite_type = "found" if target_item.item_type == "lost" else "lost"
    candidates = Item.query.filter(
        Item.item_type == opposite_type,
        Item.status == "approved",
        Item.id != target_item.id,
    ).all()

    image_service = ImageAnalysisService(base_static_dir=static_dir)
    created_or_updated: List[Match] = []

    for candidate in candidates:
        lost_item = target_item if target_item.item_type == "lost" else candidate
        found_item = candidate if target_item.item_type == "lost" else target_item

        result = evaluate_match(lost_item, found_item, image_service)
        existing = Match.query.filter_by(
            lost_item_id=lost_item.id, found_item_id=found_item.id
        ).first()

        if result["similarity_score"] >= threshold:
            is_new_match = existing is None
            if existing:
                existing.similarity_score = result["similarity_score"]
                existing.text_score = result["text_score"]
                existing.image_score = result["image_score"]
                existing.category_score = result["category_score"]
                existing.location_score = result["location_score"]
                existing.date_score = result["date_score"]
                existing.match_explanation = result["match_explanation"]
                match_record = existing
            else:
                match_record = Match(
                    lost_item_id=lost_item.id,
                    found_item_id=found_item.id,
                    similarity_score=result["similarity_score"],
                    text_score=result["text_score"],
                    image_score=result["image_score"],
                    category_score=result["category_score"],
                    location_score=result["location_score"],
                    date_score=result["date_score"],
                    match_explanation=result["match_explanation"],
                )
                db.session.add(match_record)

            created_or_updated.append(match_record)

            # Notify both users when a new potential match is discovered
            if notify_users and is_new_match and lost_item.user_id != found_item.user_id:
                lost_link = (
                    url_for("matching.view_matches", item_id=lost_item.id)
                    if has_request_context()
                    else f"/matches?item_id={lost_item.id}"
                )
                found_link = (
                    url_for("matching.view_matches", item_id=found_item.id)
                    if has_request_context()
                    else f"/matches?item_id={found_item.id}"
                )
                create_notification(
                    user_id=lost_item.user_id,
                    message=(
                        f"AI Match Alert ({result['similarity_score']}%): A newly reported found item "
                        f"'{found_item.item_name}' may match your lost '{lost_item.item_name}'."
                    ),
                    link=lost_link,
                )
                create_notification(
                    user_id=found_item.user_id,
                    message=(
                        f"AI Match Alert ({result['similarity_score']}%): The found item '{found_item.item_name}' "
                        f"you reported may belong to someone looking for '{lost_item.item_name}'."
                    ),
                    link=found_link,
                )
        elif existing:
            # Remove stale match if item was edited and no longer meets threshold
            db.session.delete(existing)

    db.session.commit()
    created_or_updated.sort(key=lambda m: m.similarity_score, reverse=True)
    return created_or_updated
