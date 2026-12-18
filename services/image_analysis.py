"""Modular AI image analysis & visual similarity service."""
import base64
import io
import os
import uuid
from typing import Dict, Optional, Tuple
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError


class ImageAnalysisService:
    """
    Lightweight computer-vision feature extraction and similarity service.

    Extracts:
      1. Quantized HSV color histogram (color palette distribution)
      2. Spatial 4x4 grid RGB mean & std color moments (spatial layout)
      3. 64-bit Perceptual Difference Hash / dHash (structural shape)
      4. Edge gradient magnitude histogram (texture complexity)

    Kept modular so pretrained CNN/CLIP embeddings can replace or augment
    `extract_features` in the future without altering callers.
    """

    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    def __init__(self, base_static_dir: Optional[str] = None):
        self.base_static_dir = base_static_dir

    def resolve_path(self, relative_or_abs_path: Optional[str]) -> Optional[str]:
        """Resolve stored static-relative image path to an absolute filesystem path."""
        if not relative_or_abs_path:
            return None
        if os.path.isabs(relative_or_abs_path) and os.path.exists(relative_or_abs_path):
            return relative_or_abs_path
        if self.base_static_dir:
            candidate = os.path.join(self.base_static_dir, relative_or_abs_path.lstrip("/\\"))
            if os.path.exists(candidate):
                return candidate
        return relative_or_abs_path if os.path.exists(relative_or_abs_path) else None

    @classmethod
    def is_allowed_filename(cls, filename: str) -> bool:
        return "." in filename and filename.rsplit(".", 1)[1].lower() in cls.ALLOWED_EXTENSIONS

    @classmethod
    def validate_and_save_upload(
        cls,
        file_storage,
        upload_folder: str,
        max_dim: int = 1024,
        storage_mode: str = "local",
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Validate an uploaded image file and store a sanitized, resized copy.

        When `storage_mode == "database"` (used on serverless platforms like Vercel),
        the compressed JPEG is encoded as a base64 Data URI so it persists in the
        database without requiring a writable/persistent local filesystem.

        Returns:
            (stored_path_or_data_uri, error_message)
        """
        if not file_storage or not file_storage.filename:
            return None, None

        if not cls.is_allowed_filename(file_storage.filename):
            return None, "Invalid image format. Please upload PNG, JPG, JPEG, or WEBP."

        try:
            # Verify image integrity before processing
            file_storage.stream.seek(0)
            with Image.open(file_storage.stream) as img:
                img.verify()

            # Re-open after verify() to read pixel data and normalize orientation/mode
            file_storage.stream.seek(0)
            with Image.open(file_storage.stream) as img:
                img = ImageOps.exif_transpose(img)
                if img.mode in ("RGBA", "LA", "P"):
                    background = Image.new("RGB", img.size, (255, 255, 255))
                    if img.mode == "P":
                        img = img.convert("RGBA")
                    background.paste(img, mask=img.split()[-1] if "A" in img.mode else None)
                    img = background
                elif img.mode != "RGB":
                    img = img.convert("RGB")

                target_dim = 720 if storage_mode == "database" else max_dim
                img.thumbnail((target_dim, target_dim), Image.Resampling.LANCZOS)

                if storage_mode == "database":
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=80, optimize=True)
                    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
                    return f"data:image/jpeg;base64,{encoded}", None

                try:
                    os.makedirs(upload_folder, exist_ok=True)
                    unique_name = f"{uuid.uuid4().hex}.jpg"
                    dest_path = os.path.join(upload_folder, unique_name)
                    img.save(dest_path, format="JPEG", quality=88, optimize=True)
                    return f"uploads/{unique_name}", None
                except OSError:
                    # Fallback to base64 Data URI if deployment filesystem is read-only
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=80, optimize=True)
                    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
                    return f"data:image/jpeg;base64,{encoded}", None

        except (UnidentifiedImageError, OSError, ValueError):
            return None, "The uploaded file is corrupted or is not a valid image."

    def _open_image(self, image_path: str) -> Optional[Image.Image]:
        """Open an image either from a base64 Data URI or from the local filesystem."""
        if not image_path:
            return None
        if image_path.startswith("data:image/") and "," in image_path:
            try:
                _, b64_data = image_path.split(",", 1)
                raw = base64.b64decode(b64_data)
                return Image.open(io.BytesIO(raw))
            except (ValueError, UnidentifiedImageError, OSError):
                return None

        resolved = self.resolve_path(image_path)
        if not resolved or not os.path.exists(resolved):
            return None
        return Image.open(resolved)

    def extract_features(self, image_path: str) -> Optional[Dict[str, np.ndarray]]:
        """Extract normalized visual feature vectors from an image."""
        try:
            opened = self._open_image(image_path)
            if opened is None:
                return None
            with opened as img:
                rgb_img = ImageOps.exif_transpose(img).convert("RGB")

                # 1. HSV Color Histogram (128x128)
                small = rgb_img.resize((128, 128), Image.Resampling.BILINEAR)
                arr = np.asarray(small, dtype=np.float32) / 255.0
                hsv_hist = self._compute_hsv_histogram(arr)

                # 2. Spatial 4x4 grid RGB color layout (mean + std)
                spatial_vec = self._compute_spatial_grid(arr, grid_size=4)

                # 3. 64-bit dHash for structural/shape matching
                gray_dhash = rgb_img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
                dhash_bits = self._compute_dhash(np.asarray(gray_dhash, dtype=np.float32))

                # 4. Edge gradient histogram on 64x64 grayscale
                gray_edge = rgb_img.convert("L").resize((64, 64), Image.Resampling.BILINEAR)
                edge_hist = self._compute_edge_histogram(np.asarray(gray_edge, dtype=np.float32) / 255.0)

                return {
                    "hsv_hist": hsv_hist,
                    "spatial": spatial_vec,
                    "dhash": dhash_bits,
                    "edge_hist": edge_hist,
                }
        except (UnidentifiedImageError, OSError, ValueError):
            return None

    @staticmethod
    def _compute_hsv_histogram(rgb_norm: np.ndarray) -> np.ndarray:
        """Compute a quantized 12x4x4 HSV color histogram + normalized counts."""
        # Vectorized RGB -> HSV conversion
        r, g, b = rgb_norm[..., 0], rgb_norm[..., 1], rgb_norm[..., 2]
        cmax = np.max(rgb_norm, axis=-1)
        cmin = np.min(rgb_norm, axis=-1)
        delta = cmax - cmin

        hue = np.zeros_like(cmax)
        mask = delta > 1e-6
        r_mask = mask & (cmax == r)
        g_mask = mask & (cmax == g)
        b_mask = mask & (cmax == b)

        hue[r_mask] = ((g[r_mask] - b[r_mask]) / delta[r_mask]) % 6.0
        hue[g_mask] = ((b[g_mask] - r[g_mask]) / delta[g_mask]) + 2.0
        hue[b_mask] = ((r[b_mask] - g[b_mask]) / delta[b_mask]) + 4.0
        hue = (hue / 6.0) % 1.0

        sat = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
        val = cmax

        h_bins = np.clip((hue * 12).astype(int), 0, 11)
        s_bins = np.clip((sat * 3).astype(int), 0, 2)
        v_bins = np.clip((val * 3).astype(int), 0, 2)

        indices = h_bins * 9 + s_bins * 3 + v_bins
        hist = np.bincount(indices.ravel(), minlength=108).astype(np.float32)
        norm = np.linalg.norm(hist)
        return hist / norm if norm > 0 else hist

    @staticmethod
    def _compute_spatial_grid(rgb_norm: np.ndarray, grid_size: int = 4) -> np.ndarray:
        """Compute per-cell mean and std RGB values across a grid."""
        h, w, _ = rgb_norm.shape
        ch, cw = h // grid_size, w // grid_size
        feats = []
        for gy in range(grid_size):
            for gx in range(grid_size):
                patch = rgb_norm[gy * ch : (gy + 1) * ch, gx * cw : (gx + 1) * cw]
                feats.extend(patch.mean(axis=(0, 1)).tolist())
                feats.extend(patch.std(axis=(0, 1)).tolist())
        vec = np.asarray(feats, dtype=np.float32)
        norm = np.linalg.norm(vec)
        return vec / norm if norm > 0 else vec

    @staticmethod
    def _compute_dhash(gray_9x8: np.ndarray) -> np.ndarray:
        """Compute 64-bit difference hash comparing adjacent horizontal pixels."""
        diff = gray_9x8[:, 1:] > gray_9x8[:, :-1]
        return diff.ravel().astype(np.uint8)

    @staticmethod
    def _compute_edge_histogram(gray_norm: np.ndarray) -> np.ndarray:
        """Compute 16-bin edge gradient magnitude histogram."""
        gx = np.abs(np.diff(gray_norm, axis=1))[:-1, :]
        gy = np.abs(np.diff(gray_norm, axis=0))[:, :-1]
        mag = np.sqrt(gx ** 2 + gy ** 2)
        hist, _ = np.histogram(mag, bins=16, range=(0.0, 1.42))
        hist = hist.astype(np.float32)
        norm = np.linalg.norm(hist)
        return hist / norm if norm > 0 else hist

    @staticmethod
    def _cosine(a: np.ndarray, b: np.ndarray) -> float:
        denom = float(np.linalg.norm(a) * np.linalg.norm(b))
        if denom <= 1e-8:
            return 0.0
        return float(np.clip(np.dot(a, b) / denom, 0.0, 1.0))

    def compare_images(self, path_a: Optional[str], path_b: Optional[str]) -> Optional[Dict]:
        """
        Compare two images and return a similarity dictionary or None if either image is unavailable.
        """
        feats_a = self.extract_features(path_a) if path_a else None
        feats_b = self.extract_features(path_b) if path_b else None
        if feats_a is None or feats_b is None:
            return None

        color_sim = self._cosine(feats_a["hsv_hist"], feats_b["hsv_hist"])
        spatial_sim = self._cosine(feats_a["spatial"], feats_b["spatial"])
        edge_sim = self._cosine(feats_a["edge_hist"], feats_b["edge_hist"])

        # Perceptual dHash similarity (normalized Hamming distance)
        hamming = int(np.sum(feats_a["dhash"] != feats_b["dhash"]))
        structure_sim = max(0.0, 1.0 - (hamming / 64.0))

        # Weighted visual similarity
        overall = (
            0.38 * color_sim
            + 0.27 * spatial_sim
            + 0.20 * structure_sim
            + 0.15 * edge_sim
        )
        overall = float(np.clip(overall, 0.0, 1.0))

        # Generate concise visual explanation
        notes = []
        if color_sim >= 0.72:
            notes.append("strong color palette similarity")
        elif color_sim >= 0.48:
            notes.append("moderate color overlap")

        if spatial_sim >= 0.78 and structure_sim >= 0.65:
            notes.append("similar visual layout & shape structure")
        elif structure_sim >= 0.70:
            notes.append("comparable structural outline")

        if not notes:
            notes.append("low visual similarity")

        return {
            "score": overall,
            "color_sim": round(color_sim * 100, 1),
            "spatial_sim": round(spatial_sim * 100, 1),
            "structure_sim": round(structure_sim * 100, 1),
            "edge_sim": round(edge_sim * 100, 1),
            "summary": ", ".join(notes),
        }
