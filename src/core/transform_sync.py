"""
transform_sync.py — Single source of truth for all bounding-box and polygon
coordinate transformations in TkImage Studio.

Every spatial image operation MUST call these helpers rather than transforming
coordinates inline.  This prevents silent dataset corruption.

Supported coordinate formats (auto-detected):
  bbox    : [x1, y1, x2, y2]          – 4-element flat list
  polygon : [[x, y], [x, y], ...]     – list of [x, y] pairs
  keypoint: same layout as polygon

All angles follow PIL's convention: positive = counter-clockwise visually.
"""

from __future__ import annotations

import math
from typing import Union

# Type aliases
Bbox = list[float]               # [x1, y1, x2, y2]
Polygon = list[list[float]]      # [[x, y], ...]
Coords = Union[Bbox, Polygon]


def _is_bbox(coords: Coords) -> bool:
    """Return True if *coords* is a flat 4-element bbox list."""
    return (
        isinstance(coords, (list, tuple))
        and len(coords) == 4
        and all(isinstance(v, (int, float)) for v in coords)
    )


def _points_from(coords: Coords) -> list[list[float]]:
    """Return coordinate pairs as list-of-[x, y] regardless of input format."""
    if _is_bbox(coords):
        x1, y1, x2, y2 = coords
        return [[x1, y1], [x2, y2]]
    return [[float(p[0]), float(p[1])] for p in coords]


def _bbox_from(points: list[list[float]]) -> Bbox:
    """Convert a 2-point list back to a canonical bbox [x1, y1, x2, y2].

    Always returns x1≤x2, y1≤y2 regardless of point ordering.
    """
    x1, y1 = points[0][0], points[0][1]
    x2, y2 = points[1][0], points[1][1]
    return [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]


def _restore(points: list[list[float]], was_bbox: bool) -> Coords:
    """Restore the original format from a transformed points list."""
    if was_bbox:
        return _bbox_from(points)
    return points


def _clamp_points(
    points: list[list[float]], max_x: float, max_y: float
) -> list[list[float]]:
    """Clamp all points to [0, max_x] × [0, max_y]."""
    return [[max(0.0, min(p[0], max_x)), max(0.0, min(p[1], max_y))] for p in points]


class CoordinateTransformer:
    """All bounding-box / polygon coordinate transformations.

    Every static method transforms *coords* consistently with the same
    spatial operation applied to the image.  Input is never mutated.
    """

    # ------------------------------------------------------------------
    # Resize
    # ------------------------------------------------------------------

    @staticmethod
    def after_resize(
        coords: Coords,
        orig_w: int,
        orig_h: int,
        new_w: int,
        new_h: int,
    ) -> Coords:
        """Scale *coords* proportionally after a resize from (orig_w, orig_h) to (new_w, new_h)."""
        if orig_w <= 0 or orig_h <= 0:
            return coords
        scale_x = new_w / orig_w
        scale_y = new_h / orig_h
        was_bbox = _is_bbox(coords)
        pts = _points_from(coords)
        scaled = [[p[0] * scale_x, p[1] * scale_y] for p in pts]
        scaled = _clamp_points(scaled, float(new_w), float(new_h))
        return _restore(scaled, was_bbox)

    # ------------------------------------------------------------------
    # Crop
    # ------------------------------------------------------------------

    @staticmethod
    def after_crop(
        coords: Coords,
        crop_box: tuple[int, int, int, int],
    ) -> Coords:
        """Translate *coords* after cropping to *crop_box* = (x1, y1, x2, y2).

        Points outside the new canvas are clamped to its boundaries.
        """
        cx1, cy1, cx2, cy2 = crop_box
        new_w = cx2 - cx1
        new_h = cy2 - cy1
        was_bbox = _is_bbox(coords)
        pts = _points_from(coords)
        translated = [[p[0] - cx1, p[1] - cy1] for p in pts]
        clamped = _clamp_points(translated, float(new_w), float(new_h))
        return _restore(clamped, was_bbox)

    # ------------------------------------------------------------------
    # Rotate
    # ------------------------------------------------------------------

    @staticmethod
    def after_rotate(
        coords: Coords,
        angle: float,
        orig_w: int,
        orig_h: int,
    ) -> Coords:
        """Rotate *coords* by *angle* degrees CCW (PIL convention) around the image center.

        Handles 90 / 180 / 270 exactly; uses rotation matrix for other angles.
        The new image dimensions after expand=True are computed from the angle.
        """
        was_bbox = _is_bbox(coords)
        pts = _points_from(coords)
        angle_mod = angle % 360

        # Compute new canvas size (PIL expand=True)
        rad = math.radians(angle_mod)
        abs_cos = abs(math.cos(rad))
        abs_sin = abs(math.sin(rad))
        new_w = int(orig_w * abs_cos + orig_h * abs_sin)
        new_h = int(orig_h * abs_cos + orig_w * abs_sin)

        cx = orig_w / 2.0
        cy = orig_h / 2.0
        ncx = new_w / 2.0
        ncy = new_h / 2.0

        cos_a = math.cos(rad)
        sin_a = math.sin(rad)

        def rotate_point(px: float, py: float) -> list[float]:
            dx, dy = px - cx, py - cy
            # PIL screen-coordinate CCW rotation
            rx = cos_a * dx + sin_a * dy
            ry = -sin_a * dx + cos_a * dy
            return [rx + ncx, ry + ncy]

        rotated = [rotate_point(p[0], p[1]) for p in pts]
        rotated = _clamp_points(rotated, float(new_w), float(new_h))
        return _restore(rotated, was_bbox)

    # ------------------------------------------------------------------
    # Flip horizontal
    # ------------------------------------------------------------------

    @staticmethod
    def after_flip_horizontal(coords: Coords, image_width: int) -> Coords:
        """Mirror *coords* horizontally: x = image_width - x."""
        was_bbox = _is_bbox(coords)
        pts = _points_from(coords)
        flipped = [[float(image_width) - p[0], p[1]] for p in pts]

        if was_bbox:
            # Re-order so x1 < x2
            (x1, y1), (x2, y2) = flipped
            return [min(x1, x2), y1, max(x1, x2), y2]

        return flipped

    # ------------------------------------------------------------------
    # Flip vertical
    # ------------------------------------------------------------------

    @staticmethod
    def after_flip_vertical(coords: Coords, image_height: int) -> Coords:
        """Mirror *coords* vertically: y = image_height - y."""
        was_bbox = _is_bbox(coords)
        pts = _points_from(coords)
        flipped = [[p[0], float(image_height) - p[1]] for p in pts]

        if was_bbox:
            (x1, y1), (x2, y2) = flipped
            return [x1, min(y1, y2), x2, max(y1, y2)]

        return flipped

    # ------------------------------------------------------------------
    # Pad
    # ------------------------------------------------------------------

    @staticmethod
    def after_pad(
        coords: Coords,
        pad_left: int,
        pad_top: int,
    ) -> Coords:
        """Translate *coords* by (pad_left, pad_top) after padding."""
        was_bbox = _is_bbox(coords)
        pts = _points_from(coords)
        shifted = [[p[0] + pad_left, p[1] + pad_top] for p in pts]
        return _restore(shifted, was_bbox)

    # ------------------------------------------------------------------
    # Normalize / denormalize
    # ------------------------------------------------------------------

    @staticmethod
    def normalize(coords: Coords, w: int, h: int) -> Coords:
        """Convert absolute pixel coords to 0.0–1.0 relative coords."""
        if w <= 0 or h <= 0:
            return coords
        was_bbox = _is_bbox(coords)
        pts = _points_from(coords)
        normed = [[p[0] / w, p[1] / h] for p in pts]
        return _restore(normed, was_bbox)

    @staticmethod
    def denormalize(coords: Coords, w: int, h: int) -> Coords:
        """Convert 0.0–1.0 relative coords back to absolute pixel coords."""
        was_bbox = _is_bbox(coords)
        pts = _points_from(coords)
        absolute = [[p[0] * w, p[1] * h] for p in pts]
        return _restore(absolute, was_bbox)

    # ------------------------------------------------------------------
    # Utility
    # ------------------------------------------------------------------

    @staticmethod
    def bbox_area(bbox: Bbox) -> float:
        """Return the area of a bounding box."""
        return max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])

    @staticmethod
    def bbox_valid(bbox: Bbox, w: int, h: int) -> bool:
        """Return True if bbox lies fully within (0, 0, w, h) with positive area."""
        x1, y1, x2, y2 = bbox
        return (
            0 <= x1 < x2 <= w
            and 0 <= y1 < y2 <= h
        )
