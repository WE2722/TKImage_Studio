"""
test_transform_sync.py — Comprehensive test suite for CoordinateTransformer.

Tests every spatial transformation with:
  - Known bboxes and polygons
  - 90 / 180 / 270 / 45° rotations
  - Chained transforms
  - normalize → transform → denormalize round-trips
  - Edge cases: zero-sized coords, boundary points

Run with:
    cd tkimage_studio
    python -m pytest tests/test_transform_sync.py -v
"""

from __future__ import annotations

import math
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.core.transform_sync import CoordinateTransformer as CT


TOLERANCE = 1.5  # px — maximum allowed deviation


def approx_equal(a: float, b: float, tol: float = TOLERANCE) -> bool:
    return abs(a - b) <= tol


def assert_coords_close(
    result,
    expected,
    tol: float = TOLERANCE,
    msg: str = "",
) -> None:
    """Assert that two coordinate structures are equal within tolerance."""
    if isinstance(expected[0], (int, float)):
        # bbox
        for r, e in zip(result, expected):
            assert approx_equal(float(r), float(e), tol), (
                f"{msg}: got {result}, expected {expected}"
            )
    else:
        # polygon
        for rp, ep in zip(result, expected):
            assert approx_equal(float(rp[0]), float(ep[0]), tol), (
                f"{msg}: point x got {rp[0]}, expected {ep[0]}"
            )
            assert approx_equal(float(rp[1]), float(ep[1]), tol), (
                f"{msg}: point y got {rp[1]}, expected {ep[1]}"
            )


# ── Resize ────────────────────────────────────────────────────────────────────

def test_resize_bbox_half():
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_resize(bbox, 100, 100, 50, 50)
    assert_coords_close(result, [5.0, 10.0, 20.0, 30.0], msg="resize bbox half")


def test_resize_bbox_double():
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_resize(bbox, 100, 100, 200, 200)
    assert_coords_close(result, [20.0, 40.0, 80.0, 120.0], msg="resize bbox double")


def test_resize_bbox_non_square():
    bbox = [10.0, 20.0, 40.0, 60.0]
    # 100×100 → 200×100 (stretch x)
    result = CT.after_resize(bbox, 100, 100, 200, 100)
    assert_coords_close(result, [20.0, 20.0, 80.0, 60.0], msg="resize bbox non-square")


def test_resize_polygon():
    poly = [[10.0, 20.0], [40.0, 20.0], [40.0, 60.0], [10.0, 60.0]]
    result = CT.after_resize(poly, 100, 100, 50, 50)
    expected = [[5.0, 10.0], [20.0, 10.0], [20.0, 30.0], [5.0, 30.0]]
    assert_coords_close(result, expected, msg="resize polygon half")


def test_resize_clamps_to_new_dims():
    bbox = [90.0, 90.0, 100.0, 100.0]  # near edge of 100×100 image
    result = CT.after_resize(bbox, 100, 100, 80, 80)
    assert result[2] <= 80.0
    assert result[3] <= 80.0


# ── Crop ────────────────────────────────────────────────────────────────────

def test_crop_bbox_basic():
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_crop(bbox, (5, 10, 80, 90))
    assert_coords_close(result, [5.0, 10.0, 35.0, 50.0], msg="crop bbox basic")


def test_crop_bbox_clips_to_new_canvas():
    bbox = [0.0, 0.0, 100.0, 100.0]
    result = CT.after_crop(bbox, (20, 30, 70, 80))
    new_w, new_h = 50, 50
    assert result[0] >= 0
    assert result[1] >= 0
    assert result[2] <= new_w
    assert result[3] <= new_h


def test_crop_polygon():
    poly = [[10.0, 20.0], [40.0, 20.0], [40.0, 60.0], [10.0, 60.0]]
    result = CT.after_crop(poly, (5, 10, 80, 90))
    expected = [[5.0, 10.0], [35.0, 10.0], [35.0, 50.0], [5.0, 50.0]]
    assert_coords_close(result, expected, msg="crop polygon basic")


def test_crop_bbox_completely_inside():
    bbox = [10.0, 10.0, 30.0, 30.0]
    result = CT.after_crop(bbox, (5, 5, 50, 50))
    assert_coords_close(result, [5.0, 5.0, 25.0, 25.0])


# ── Rotate 90° ────────────────────────────────────────────────────────────────

def test_rotate_90_image_center_stays_center():
    """After 90° rotation, image center should map to new image center."""
    W, H = 100, 60
    center_bbox = [W / 2, H / 2, W / 2, H / 2]  # degenerate point at center
    result = CT.after_rotate(center_bbox, 90, W, H)
    new_W, new_H = H, W  # dimensions swap for 90°
    assert_coords_close(result, [new_W / 2, new_H / 2, new_W / 2, new_H / 2],
                        tol=2.0, msg="rotate 90° center stays center")


def test_rotate_180_inverts_coords():
    W, H = 100, 100
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_rotate(bbox, 180, W, H)
    # 180° → (x → W-x, y → H-y), then bbox re-ordered
    expected = [W - 40.0, H - 60.0, W - 10.0, H - 20.0]
    assert_coords_close(result, expected, tol=2.0, msg="rotate 180°")


def test_rotate_360_is_identity():
    W, H = 100, 100
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_rotate(bbox, 360, W, H)
    assert_coords_close(result, bbox, tol=2.0, msg="rotate 360° is identity")


def test_rotate_90_square_image():
    W, H = 100, 100
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_rotate(bbox, 90, W, H)
    # After 90° CCW on a square: (x, y) → (H-y, x) approximately
    # x1=10, y1=20, x2=40, y2=60
    # expected new points: (H-20, 10)=(80,10), (H-60, 40)=(40,40)
    # bbox: [min(80,40), min(10,40), max(80,40), max(10,40)] = [40, 10, 80, 40]
    assert result[0] >= 0
    assert result[1] >= 0
    assert result[2] <= W  # new_W == H == W for square
    assert result[3] <= H


def test_rotate_270_polygon():
    W, H = 100, 60
    poly = [[0.0, 0.0], [W, 0.0], [W, H], [0.0, H]]
    result = CT.after_rotate(poly, 270, W, H)
    # corners should still be near the corners of the new image (H×W)
    xs = [p[0] for p in result]
    ys = [p[1] for p in result]
    assert min(xs) < 10
    assert min(ys) < 10
    assert max(xs) > H - 10  # new_W = H
    assert max(ys) > W - 10  # new_H = W


def test_rotate_45_does_not_crash():
    W, H = 100, 100
    bbox = [20.0, 20.0, 80.0, 80.0]
    result = CT.after_rotate(bbox, 45, W, H)
    assert len(result) == 4
    assert all(isinstance(v, float) for v in result)


# ── Flip horizontal ───────────────────────────────────────────────────────────

def test_flip_h_bbox():
    W = 100
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_flip_horizontal(bbox, W)
    # x1 → W-x2=60, x2 → W-x1=90  (re-ordered so x1<x2)
    assert_coords_close(result, [60.0, 20.0, 90.0, 60.0], msg="flip-H bbox")


def test_flip_h_bbox_symmetric():
    W = 100
    bbox = [40.0, 20.0, 60.0, 80.0]  # symmetric around x=50
    result = CT.after_flip_horizontal(bbox, W)
    assert_coords_close(result, [40.0, 20.0, 60.0, 80.0], tol=2.0, msg="flip-H symmetric")


def test_flip_h_polygon():
    W = 100
    poly = [[10.0, 20.0], [40.0, 20.0], [40.0, 60.0], [10.0, 60.0]]
    result = CT.after_flip_horizontal(poly, W)
    # x values: 10→90, 40→60, 40→60, 10→90
    expected = [[90.0, 20.0], [60.0, 20.0], [60.0, 60.0], [90.0, 60.0]]
    assert_coords_close(result, expected, msg="flip-H polygon")


def test_flip_h_double_is_identity():
    W = 100
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_flip_horizontal(CT.after_flip_horizontal(bbox, W), W)
    assert_coords_close(result, bbox, tol=1.0, msg="flip-H double is identity")


# ── Flip vertical ─────────────────────────────────────────────────────────────

def test_flip_v_bbox():
    H = 100
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_flip_vertical(bbox, H)
    # y1 → H-y2=40, y2 → H-y1=80  (re-ordered)
    assert_coords_close(result, [10.0, 40.0, 40.0, 80.0], msg="flip-V bbox")


def test_flip_v_double_is_identity():
    H = 100
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_flip_vertical(CT.after_flip_vertical(bbox, H), H)
    assert_coords_close(result, bbox, tol=1.0, msg="flip-V double is identity")


def test_flip_v_polygon():
    H = 100
    poly = [[10.0, 20.0], [40.0, 20.0], [40.0, 60.0], [10.0, 60.0]]
    result = CT.after_flip_vertical(poly, H)
    expected = [[10.0, 80.0], [40.0, 80.0], [40.0, 40.0], [10.0, 40.0]]
    assert_coords_close(result, expected, msg="flip-V polygon")


# ── Pad ────────────────────────────────────────────────────────────────────────

def test_pad_bbox():
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_pad(bbox, pad_left=5, pad_top=10)
    assert_coords_close(result, [15.0, 30.0, 45.0, 70.0], msg="pad bbox")


def test_pad_polygon():
    poly = [[10.0, 20.0], [40.0, 60.0]]
    result = CT.after_pad(poly, pad_left=5, pad_top=10)
    assert_coords_close(result, [[15.0, 30.0], [45.0, 70.0]], msg="pad polygon")


def test_pad_zero_is_identity():
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_pad(bbox, 0, 0)
    assert_coords_close(result, bbox, msg="pad zero is identity")


# ── Normalize / Denormalize ───────────────────────────────────────────────────

def test_normalize_bbox():
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.normalize(bbox, 100, 100)
    assert_coords_close(result, [0.1, 0.2, 0.4, 0.6], tol=0.01, msg="normalize bbox")


def test_denormalize_bbox():
    bbox = [0.1, 0.2, 0.4, 0.6]
    result = CT.denormalize(bbox, 100, 100)
    assert_coords_close(result, [10.0, 20.0, 40.0, 60.0], msg="denormalize bbox")


def test_normalize_denormalize_roundtrip():
    bbox = [10.0, 20.0, 40.0, 60.0]
    normed = CT.normalize(bbox, 100, 100)
    restored = CT.denormalize(normed, 100, 100)
    assert_coords_close(restored, bbox, tol=0.01, msg="norm-denorm roundtrip")


def test_normalize_polygon():
    poly = [[10.0, 20.0], [40.0, 60.0]]
    result = CT.normalize(poly, 100, 100)
    assert_coords_close(result, [[0.1, 0.2], [0.4, 0.6]], tol=0.01, msg="normalize polygon")


# ── Normalize → transform → denormalize round-trips ──────────────────────────

def test_norm_resize_denorm_roundtrip():
    bbox = [10.0, 20.0, 40.0, 60.0]
    normed = CT.normalize(bbox, 100, 100)
    # Resize to 200×200 — normalized coords should be unchanged
    normed_after = CT.normalize(
        CT.after_resize(CT.denormalize(normed, 100, 100), 100, 100, 200, 200),
        200, 200
    )
    assert_coords_close(normed_after, normed, tol=0.01, msg="norm-resize-denorm roundtrip")


def test_norm_crop_denorm():
    bbox = [20.0, 20.0, 60.0, 60.0]  # in 100×100 image
    cropped = CT.after_crop(bbox, (10, 10, 90, 90))
    result = CT.normalize(cropped, 80, 80)
    assert all(0.0 <= v <= 1.0 for v in result), f"normalized values out of range: {result}"


# ── Chained transforms ────────────────────────────────────────────────────────

def test_chain_resize_then_crop():
    bbox = [10.0, 20.0, 40.0, 60.0]
    # Step 1: resize 100×100 → 200×200
    b2 = CT.after_resize(bbox, 100, 100, 200, 200)
    assert_coords_close(b2, [20.0, 40.0, 80.0, 120.0], msg="chain: after resize")
    # Step 2: crop (10, 10, 180, 180) from the 200×200 image
    b3 = CT.after_crop(b2, (10, 10, 180, 180))
    assert_coords_close(b3, [10.0, 30.0, 70.0, 110.0], msg="chain: after crop")


def test_chain_resize_crop_rotate():
    bbox = [10.0, 20.0, 40.0, 60.0]
    b2 = CT.after_resize(bbox, 100, 100, 200, 200)
    b3 = CT.after_crop(b2, (10, 10, 180, 180))
    # Rotate 180° in the 170×170 cropped image
    b4 = CT.after_rotate(b3, 180, 170, 170)
    assert len(b4) == 4
    assert all(isinstance(v, float) for v in b4)
    assert b4[0] >= 0 and b4[1] >= 0
    assert b4[2] <= 170 and b4[3] <= 170


def test_chain_flip_flip_is_identity():
    W, H = 100, 100
    bbox = [10.0, 20.0, 40.0, 60.0]
    result = CT.after_flip_horizontal(CT.after_flip_vertical(
        CT.after_flip_vertical(CT.after_flip_horizontal(bbox, W), H),
        H), W)
    assert_coords_close(result, bbox, tol=1.0, msg="flip-flip is identity")


# ── Utility ───────────────────────────────────────────────────────────────────

def test_bbox_area():
    assert CT.bbox_area([10.0, 20.0, 40.0, 60.0]) == 1200.0


def test_bbox_area_degenerate():
    assert CT.bbox_area([10.0, 20.0, 10.0, 60.0]) == 0.0


def test_bbox_valid_inside():
    assert CT.bbox_valid([10.0, 20.0, 40.0, 60.0], 100, 100) is True


def test_bbox_valid_outside():
    assert CT.bbox_valid([10.0, 20.0, 110.0, 60.0], 100, 100) is False


def test_bbox_valid_zero_area():
    assert CT.bbox_valid([10.0, 20.0, 10.0, 60.0], 100, 100) is False


if __name__ == "__main__":
    # Run all tests manually if pytest is not available
    import traceback
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    passed = 0
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"  ✅ {fn.__name__}")
            passed += 1
        except Exception as exc:
            print(f"  ❌ {fn.__name__}: {exc}")
            traceback.print_exc()
            failed += 1
    print(f"\n{'─'*50}")
    print(f"Results: {passed}/{passed+failed} passed")
    if failed:
        sys.exit(1)
