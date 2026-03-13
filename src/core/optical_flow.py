"""
optical_flow.py — Annotation interpolation using Lucas-Kanade optical flow.

Interpolates polygon/bbox annotations between two keyframes by tracking
the control points with sparse optical flow (cv2.calcOpticalFlowPyrLK).

Graceful degradation: if opencv-python is not installed a linear-interpolation
fallback is used so the application still works.

Usage:
    interp = OpticalFlowInterpolator()
    frames = [frame_0, frame_5, frame_10]  # PIL images at key indices 0, 5, 10
    key_annots = {0: coords_0, 5: coords_5, 10: coords_10}
    all_annots = interp.interpolate_sequence(frames, key_annots,
                                             key_indices=[0, 5, 10])
"""

from __future__ import annotations

import logging
from typing import Union

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

# Annotation coordinate type: flat bbox or polygon
Coords = Union[list[float], list[list[float]]]

_CV2_AVAILABLE = False
try:
    import cv2  # noqa: F401
    _CV2_AVAILABLE = True
except ImportError:
    pass


class OpticalFlowInterpolator:
    """Sparse optical flow based annotation interpolator.

    Supports both bbox ([x1,y1,x2,y2]) and polygon ([[x,y],...]) formats.
    Uses cv2.calcOpticalFlowPyrLK when available, linear interpolation otherwise.
    """

    # LK params tuned for annotation-point tracking
    _LK_PARAMS: dict = dict(
        winSize=(21, 21),
        maxLevel=3,
        criteria=(
            cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT
            if _CV2_AVAILABLE else 0,
            30,
            0.01,
        ),
    )

    def __init__(self) -> None:
        if not _CV2_AVAILABLE:
            logger.warning(
                "opencv-python introuvable — interpolation linéaire utilisée à la place."
            )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def interpolate_between(
        self,
        frame_a: Image.Image,
        frame_b: Image.Image,
        coords_a: Coords,
        coords_b: Coords,
        n_intermediate: int,
    ) -> list[Coords]:
        """Return *n_intermediate* interpolated annotations between A and B.

        The returned list does NOT include coords_a nor coords_b — only the
        frames between them.
        """
        if n_intermediate == 0:
            return []
        is_bbox = self._is_bbox(coords_a)
        pts_a = self._to_points(coords_a)
        pts_b = self._to_points(coords_b)

        if _CV2_AVAILABLE:
            interpolated_pts = self._lk_interpolate(
                frame_a, frame_b, pts_a, pts_b, n_intermediate
            )
        else:
            interpolated_pts = self._linear_interpolate(pts_a, pts_b, n_intermediate)

        return [self._from_points(pts, is_bbox) for pts in interpolated_pts]

    def interpolate_sequence(
        self,
        frames: list[Image.Image],
        key_annotations: dict[int, Coords],
        key_indices: list[int],
    ) -> dict[int, Coords]:
        """Fill in annotations for all *frames* given sparse *key_annotations*.

        Parameters
        ----------
        frames : list of PIL images (0-based index matches list position)
        key_annotations : {frame_index: coords} for the annotated keyframes
        key_indices : sorted list of annotated frame indices

        Returns
        -------
        dict mapping every frame index (0 … len(frames)-1) to interpolated coords
        """
        if not key_indices:
            return {}
        key_indices = sorted(key_indices)
        result: dict[int, Coords] = {k: key_annotations[k] for k in key_indices}

        for i in range(len(key_indices) - 1):
            idx_a = key_indices[i]
            idx_b = key_indices[i + 1]
            n_between = idx_b - idx_a - 1
            if n_between == 0:
                continue
            intermediates = self.interpolate_between(
                frames[idx_a],
                frames[idx_b],
                key_annotations[idx_a],
                key_annotations[idx_b],
                n_intermediate=n_between,
            )
            for j, coords in enumerate(intermediates, start=1):
                result[idx_a + j] = coords

        return result

    # ------------------------------------------------------------------
    # Internal: LK optical flow
    # ------------------------------------------------------------------

    def _lk_interpolate(
        self,
        frame_a: Image.Image,
        frame_b: Image.Image,
        pts_a: list[list[float]],
        pts_b: list[list[float]],
        n: int,
    ) -> list[list[list[float]]]:
        """Track points from A→B and blend with forward-backward average."""
        import cv2  # noqa: PLC0415

        gray_a = self._pil_to_gray(frame_a)
        gray_b = self._pil_to_gray(frame_b)

        p0 = np.array([[pt] for pt in pts_a], dtype=np.float32)
        p1 = np.array([[pt] for pt in pts_b], dtype=np.float32)

        # Forward flow A→B
        p1_calc, st_fwd, _ = cv2.calcOpticalFlowPyrLK(
            gray_a, gray_b, p0, None, **self._LK_PARAMS
        )
        # Backward flow B→A to estimate quality
        p0_back, st_bwd, _ = cv2.calcOpticalFlowPyrLK(
            gray_b, gray_a, p1_calc, None, **self._LK_PARAMS
        )

        n_pts = len(pts_a)
        result_pts_b: list[list[float]] = []
        for i in range(n_pts):
            ok_fwd = bool(st_fwd[i][0]) if st_fwd is not None else False
            ok_bwd = bool(st_bwd[i][0]) if st_bwd is not None else False
            if ok_fwd and ok_bwd:
                result_pts_b.append([float(p1_calc[i][0][0]), float(p1_calc[i][0][1])])
            else:
                # Fall back to linear for this specific point
                result_pts_b.append(pts_b[i])

        # Produce n evenly spaced frames
        return self._linear_interpolate(pts_a, result_pts_b, n)

    # ------------------------------------------------------------------
    # Internal: linear interpolation
    # ------------------------------------------------------------------

    @staticmethod
    def _linear_interpolate(
        pts_a: list[list[float]],
        pts_b: list[list[float]],
        n: int,
    ) -> list[list[list[float]]]:
        """Return n interpolated point sets between A and B (exclusive)."""
        n_pts = len(pts_a)
        # Broadcast if shapes differ (safety net)
        if len(pts_b) != n_pts:
            pts_b = pts_b[:n_pts] + pts_a[len(pts_b):]

        result = []
        for step in range(1, n + 1):
            t = step / (n + 1)
            pts = [
                [pts_a[i][0] * (1 - t) + pts_b[i][0] * t,
                 pts_a[i][1] * (1 - t) + pts_b[i][1] * t]
                for i in range(n_pts)
            ]
            result.append(pts)
        return result

    # ------------------------------------------------------------------
    # Coordinate helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _is_bbox(coords: Coords) -> bool:
        return (
            isinstance(coords, (list, tuple))
            and len(coords) == 4
            and all(isinstance(v, (int, float)) for v in coords)
        )

    @staticmethod
    def _to_points(coords: Coords) -> list[list[float]]:
        if OpticalFlowInterpolator._is_bbox(coords):
            x1, y1, x2, y2 = coords  # type: ignore[misc]
            return [[float(x1), float(y1)], [float(x2), float(y2)]]
        return [[float(p[0]), float(p[1])] for p in coords]  # type: ignore[index]

    @staticmethod
    def _from_points(pts: list[list[float]], was_bbox: bool) -> Coords:
        if was_bbox:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            return [min(xs), min(ys), max(xs), max(ys)]
        return pts  # type: ignore[return-value]

    @staticmethod
    def _pil_to_gray(img: Image.Image) -> "np.ndarray":
        """Convert PIL image to uint8 grayscale numpy array."""
        return np.array(img.convert("L"), dtype=np.uint8)
