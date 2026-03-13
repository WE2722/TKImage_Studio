"""
stats_manager.py — Image and session statistics for TkImage Studio v2.0.
All computation is pure (no I/O side effects).
Handles grayscale, RGB, RGBA, and palette-mode images without crashing.
"""

from __future__ import annotations

import os
import statistics
from typing import TYPE_CHECKING, Optional

from PIL import Image

from src.utils.helpers import format_file_size

if TYPE_CHECKING:
    from src.core.image_loader import ImageLoader
    from src.core.classification_manager import ClassificationManager
    from src.core.annotation_manager import AnnotationManager


class StatsManager:
    """Computes metadata and statistical summaries for images and sessions."""

    # ------------------------------------------------------------------
    # Per-image stats
    # ------------------------------------------------------------------

    def compute_image_stats(
        self,
        image: Image.Image,
        path: str = "",
    ) -> dict:
        """Return a flat dict of metadata and channel statistics.

        Keys
        ----
        width, height, mode, format,
        file_size_str, file_size_bytes,
        mean_r, mean_g, mean_b, mean_l,
        std_r,  std_g,  std_b,  std_l,
        histogram (list[int] 256 values, luminance),
        dominant_color (tuple[int,int,int]),
        filename, filepath
        """
        iw, ih = image.size
        fmt = image.format or ""
        file_size_bytes = 0
        if path and os.path.isfile(path):
            file_size_bytes = os.path.getsize(path)

        mean_r = mean_g = mean_b = mean_l = 0.0
        std_r  = std_g  = std_b  = std_l  = 0.0
        histogram: list[int] = [0] * 256
        dominant_color: tuple[int, int, int] = (128, 128, 128)

        try:
            import numpy as np
            rgb = image.convert("RGB")
            arr = np.array(rgb, dtype=float)

            r_arr = arr[:, :, 0].ravel()
            g_arr = arr[:, :, 1].ravel()
            b_arr = arr[:, :, 2].ravel()

            mean_r, std_r = float(r_arr.mean()), float(r_arr.std())
            mean_g, std_g = float(g_arr.mean()), float(g_arr.std())
            mean_b, std_b = float(b_arr.mean()), float(b_arr.std())

            gray_arr = (0.299 * r_arr + 0.587 * g_arr + 0.114 * b_arr).astype(np.uint8)
            mean_l = float(gray_arr.mean())
            std_l  = float(gray_arr.std())

            # Luminance histogram (256 bins)
            counts, _ = np.histogram(gray_arr, bins=256, range=(0, 255))
            histogram = counts.tolist()

            # Dominant colour via small quantised thumbnail
            small = rgb.resize((50, 50), Image.LANCZOS)
            small_q = small.quantize(colors=1, method=Image.Quantize.MEDIANCUT)
            pal = small_q.getpalette()
            if pal and len(pal) >= 3:
                dominant_color = (int(pal[0]), int(pal[1]), int(pal[2]))

        except Exception:  # noqa: BLE001
            pass

        return {
            "width":          iw,
            "height":         ih,
            "mode":           image.mode,
            "format":         fmt,
            "file_size_bytes": file_size_bytes,
            "file_size_str":  format_file_size(file_size_bytes),
            "mean_r":         round(mean_r, 2),
            "mean_g":         round(mean_g, 2),
            "mean_b":         round(mean_b, 2),
            "mean_l":         round(mean_l, 2),
            "std_r":          round(std_r,  2),
            "std_g":          round(std_g,  2),
            "std_b":          round(std_b,  2),
            "std_l":          round(std_l,  2),
            "histogram":      histogram,
            "dominant_color": dominant_color,
            "filename":       os.path.basename(path) if path else "",
            "filepath":       path,
        }

    # ------------------------------------------------------------------
    # Session summary
    # ------------------------------------------------------------------

    def session_summary(
        self,
        loader: "ImageLoader",
        classifier: "ClassificationManager",
        annotator: "AnnotationManager",
    ) -> dict:
        """Return high-level session statistics.

        Keys
        ----
        total, per_class (dict), annotated_count, avg_note (float | None)
        """
        total          = loader.total
        per_class      = classifier.images_per_class()
        annotated_count = annotator.annotated_count()

        notes: list[float] = []
        for ann in annotator.all_annotations().values():
            raw = ann.get("note", "")
            try:
                notes.append(float(str(raw).replace(",", ".")))
            except (ValueError, TypeError):
                pass
        avg_note: Optional[float] = (
            round(statistics.mean(notes), 2) if notes else None
        )

        return {
            "total":           total,
            "per_class":       per_class,
            "annotated_count": annotated_count,
            "avg_note":        avg_note,
        }
