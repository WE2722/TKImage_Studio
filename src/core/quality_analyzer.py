"""
quality_analyzer.py — Image quality analysis for TkImage Studio.

Provides per-image quality metrics:
  • Sharpness (Laplacian variance)
  • Brightness (mean luminance)
  • Contrast (std of luminance)
  • Noise estimate (difference from Gaussian-blurred version)
  • Clipping (fraction of near-white or near-black pixels)
  • Resolution adequacy (based on a minimum-pixels threshold)

All methods are pure-function / stateless — no side effects.

Usage:
    from src.core.quality_analyzer import QualityAnalyzer
    report = QualityAnalyzer.analyze(pil_image)
    score  = QualityAnalyzer.composite_score(report)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from PIL import Image, ImageFilter

logger = logging.getLogger(__name__)

# Thresholds (tweak per project)
_MIN_PIXELS: int = 224 * 224          # absolute minimum useful resolution
_SHARP_GOOD: float = 100.0            # Laplacian variance above this = sharp
_BRIGHT_LOW: float = 30.0             # mean luma below this = too dark
_BRIGHT_HIGH: float = 225.0           # mean luma above this = over-exposed
_CONTRAST_MIN: float = 20.0           # std below this = low contrast
_CLIP_MAX: float = 0.05               # >5 % clipped pixels = bad
_NOISE_MAX: float = 20.0              # noise level above this = noisy


@dataclass
class QualityReport:
    """Holds all quality metrics for a single image."""
    width: int
    height: int
    sharpness: float          # Laplacian variance (higher = sharper)
    brightness: float         # mean luminance 0–255
    contrast: float           # std dev of luminance 0–255
    noise_level: float        # estimated noise (0–255 scale)
    black_clip_frac: float    # fraction of pixels near-black (darkest 5/ 255)
    white_clip_frac: float    # fraction of pixels near-white (brightest 5/ 255)
    issues: list[str]         = field(default_factory=list)
    composite_score: float    = 0.0   # 0–100 quality score (filled by analyze())


class QualityAnalyzer:
    """Static utility class for image quality assessment."""

    @staticmethod
    def analyze(image: Image.Image) -> QualityReport:
        """Compute all quality metrics and return a QualityReport."""
        rgb = image.convert("RGB")
        gray = image.convert("L")
        arr = np.array(gray, dtype=np.float32)

        w, h = rgb.size
        n_pixels = w * h

        # Sharpness — Laplacian variance
        laplacian = QualityAnalyzer._laplacian(arr)
        sharpness = float(np.var(laplacian))

        # Brightness / contrast
        brightness = float(np.mean(arr))
        contrast   = float(np.std(arr))

        # Noise estimate (diff from Gaussian blur)
        blurred = np.array(gray.filter(ImageFilter.GaussianBlur(radius=2)), dtype=np.float32)
        noise   = float(np.std(arr - blurred))

        # Clipping
        flat = arr.ravel()
        black_clip = float(np.sum(flat < 5)  / max(n_pixels, 1))
        white_clip = float(np.sum(flat > 250) / max(n_pixels, 1))

        issues: list[str] = []
        if sharpness < _SHARP_GOOD:
            issues.append(f"flou (sharpness={sharpness:.1f})")
        if brightness < _BRIGHT_LOW:
            issues.append(f"trop sombre (brightness={brightness:.1f})")
        if brightness > _BRIGHT_HIGH:
            issues.append(f"surexposé (brightness={brightness:.1f})")
        if contrast < _CONTRAST_MIN:
            issues.append(f"faible contraste (std={contrast:.1f})")
        if noise > _NOISE_MAX:
            issues.append(f"trop bruité (noise={noise:.1f})")
        if black_clip > _CLIP_MAX:
            issues.append(f"écrêtage noir ({black_clip*100:.1f} %)")
        if white_clip > _CLIP_MAX:
            issues.append(f"écrêtage blanc ({white_clip*100:.1f} %)")
        if n_pixels < _MIN_PIXELS:
            issues.append(f"résolution insuffisante ({w}×{h})")

        report = QualityReport(
            width=w, height=h,
            sharpness=sharpness, brightness=brightness, contrast=contrast,
            noise_level=noise, black_clip_frac=black_clip, white_clip_frac=white_clip,
            issues=issues,
        )
        report.composite_score = QualityAnalyzer._composite(report)
        return report

    @staticmethod
    def analyze_batch(
        images: list[tuple[str, Image.Image]],
        progress_cb: Optional[callable] = None,
    ) -> dict[str, QualityReport]:
        """Analyze a batch of (filename, PIL image) pairs.

        Parameters
        ----------
        images : list of (filename, pil_image)
        progress_cb : optional callable(fraction: float) for progress

        Returns
        -------
        dict mapping filename → QualityReport
        """
        results: dict[str, QualityReport] = {}
        total = len(images)
        for i, (filename, img) in enumerate(images):
            try:
                results[filename] = QualityAnalyzer.analyze(img)
            except Exception as exc:
                logger.warning("quality_analyze failed for %s: %s", filename, exc)
            if progress_cb and total > 0:
                progress_cb((i + 1) / total)
        return results

    @staticmethod
    def summary_stats(reports: dict[str, QualityReport]) -> dict[str, float]:
        """Return aggregate statistics over a batch of reports."""
        if not reports:
            return {}
        scores = [r.composite_score for r in reports.values()]
        sharp  = [r.sharpness for r in reports.values()]
        return {
            "count":         float(len(reports)),
            "mean_score":    float(np.mean(scores)),
            "min_score":     float(np.min(scores)),
            "max_score":     float(np.max(scores)),
            "mean_sharpness": float(np.mean(sharp)),
            "n_issues":      float(sum(len(r.issues) > 0 for r in reports.values())),
        }

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _laplacian(gray_arr: np.ndarray) -> np.ndarray:
        """Apply a discrete 3×3 Laplacian kernel."""
        kernel = np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], dtype=np.float32)
        from scipy.ndimage import convolve  # type: ignore[import]
        try:
            return convolve(gray_arr, kernel)
        except ImportError:
            # Fallback: simple finite differences
            dy = np.diff(gray_arr, n=2, axis=0)
            dx = np.diff(gray_arr, n=2, axis=1)
            return (dy[:, 1:-1] + dx[1:-1, :]) / 2

    @staticmethod
    def _composite(r: QualityReport) -> float:
        """Compute a 0–100 composite quality score."""
        score = 100.0
        # Sharpness penalty (−30 max)
        if r.sharpness < _SHARP_GOOD:
            penalty = min(30.0, 30.0 * (1 - r.sharpness / _SHARP_GOOD))
            score -= penalty
        # Brightness deviation penalty (−20 max)
        if r.brightness < _BRIGHT_LOW:
            score -= min(20.0, 20.0 * (1 - r.brightness / _BRIGHT_LOW))
        elif r.brightness > _BRIGHT_HIGH:
            score -= min(20.0, 20.0 * ((r.brightness - _BRIGHT_HIGH) / (255 - _BRIGHT_HIGH)))
        # Contrast penalty (−15 max)
        if r.contrast < _CONTRAST_MIN:
            score -= min(15.0, 15.0 * (1 - r.contrast / _CONTRAST_MIN))
        # Noise penalty (−15 max)
        if r.noise_level > _NOISE_MAX:
            score -= min(15.0, 15.0 * min(1.0, (r.noise_level - _NOISE_MAX) / _NOISE_MAX))
        # Clipping penalty (−10 max per channel)
        score -= min(10.0, (r.black_clip_frac + r.white_clip_frac) * 100.0)
        return max(0.0, score)
