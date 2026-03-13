"""
image_processor.py — Pure image transformation functions for TkImage Studio v2.0.
Every function accepts a PIL.Image and returns a NEW PIL.Image.
Inputs are never mutated.  All functions are stateless and side-effect-free.
EXIF metadata is preserved where possible.
"""

from __future__ import annotations

import io
from typing import Optional

from PIL import Image, ImageEnhance, ImageFilter, ImageOps


# ── Helpers ────────────────────────────────────────────────────────────────────

def _copy_with_exif(src: Image.Image, dst: Image.Image) -> Image.Image:
    """Attach the EXIF bytes from *src* onto *dst* (best-effort)."""
    try:
        exif = src.info.get("exif")
        if exif:
            dst.info["exif"] = exif
    except Exception:  # noqa: BLE001
        pass
    return dst


def _ensure_rgb(image: Image.Image) -> Image.Image:
    """Return *image* as RGB (converts P/RGBA/L as needed)."""
    if image.mode == "RGB":
        return image
    return image.convert("RGB")


# ── Geometry ───────────────────────────────────────────────────────────────────

def resize_image(image: Image.Image, width: int, height: int) -> Image.Image:
    """Return a copy of *image* resized to *width* × *height* pixels."""
    result = image.copy().resize((max(1, width), max(1, height)), Image.LANCZOS)
    return _copy_with_exif(image, result)


def compress_image(image: Image.Image, quality: int = 75) -> Image.Image:
    """Re-encode *image* as JPEG at *quality* (1–95) and return decoded copy."""
    quality = max(1, min(95, quality))
    buf = io.BytesIO()
    rgb = _ensure_rgb(image)
    exif = image.info.get("exif")
    if exif:
        rgb.save(buf, format="JPEG", quality=quality, exif=exif)
    else:
        rgb.save(buf, format="JPEG", quality=quality)
    buf.seek(0)
    return Image.open(buf).copy()


def crop_image(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """Return the region of *image* defined by *box* = (x1, y1, x2, y2)."""
    iw, ih = image.size
    x0 = max(0, min(box[0], iw))
    y0 = max(0, min(box[1], ih))
    x1 = max(0, min(box[2], iw))
    y1 = max(0, min(box[3], ih))
    if x1 <= x0 or y1 <= y0:
        return image.copy()
    return image.crop((x0, y0, x1, y1))


def rotate_image(image: Image.Image, angle: float) -> Image.Image:
    """Return *image* rotated by *angle* degrees counter-clockwise (expands canvas)."""
    result = image.rotate(angle, expand=True, resample=Image.BICUBIC)
    return _copy_with_exif(image, result)


# ── Colour / tone filters ──────────────────────────────────────────────────────

def apply_grayscale(image: Image.Image) -> Image.Image:
    """Convert to grayscale then back to RGB for consistent downstream handling."""
    return image.convert("L").convert("RGB")


def apply_blur(image: Image.Image, radius: float = 2.0) -> Image.Image:
    """Apply a Gaussian blur with the given *radius*."""
    return image.filter(ImageFilter.GaussianBlur(radius=radius))


def apply_sharpen(image: Image.Image, factor: float = 2.0) -> Image.Image:
    """Sharpen *image* with an enhancement factor (>1 = sharper)."""
    return ImageEnhance.Sharpness(image).enhance(factor)


def apply_contrast(image: Image.Image, factor: float = 1.5) -> Image.Image:
    """Enhance contrast (factor=1.0 → original; >1 → more contrast)."""
    return ImageEnhance.Contrast(image).enhance(factor)


def apply_brightness(image: Image.Image, factor: float = 1.5) -> Image.Image:
    """Enhance brightness (factor=1.0 → original; >1 → brighter)."""
    return ImageEnhance.Brightness(image).enhance(factor)


def apply_invert(image: Image.Image) -> Image.Image:
    """Invert colours; preserves alpha on RGBA images."""
    if image.mode == "RGBA":
        r, g, b, a = image.split()
        inv = ImageOps.invert(Image.merge("RGB", (r, g, b)))
        ir, ig, ib = inv.split()
        return Image.merge("RGBA", (ir, ig, ib, a))
    return ImageOps.invert(_ensure_rgb(image))


def apply_autocontrast(image: Image.Image) -> Image.Image:
    """Stretch histogram to use the full 0–255 range."""
    return ImageOps.autocontrast(_ensure_rgb(image))


def apply_edge_detect(image: Image.Image) -> Image.Image:
    """Apply the FIND_EDGES filter to detect edges."""
    return _ensure_rgb(image).filter(ImageFilter.FIND_EDGES)


def apply_emboss(image: Image.Image) -> Image.Image:
    """Apply an emboss effect (raises surface-like shading)."""
    return _ensure_rgb(image).filter(ImageFilter.EMBOSS)


def apply_posterize(image: Image.Image, bits: int = 4) -> Image.Image:
    """Reduce each channel to *bits* bits per pixel (posterize effect)."""
    bits = max(1, min(8, bits))
    return ImageOps.posterize(_ensure_rgb(image), bits)


def apply_solarize(image: Image.Image, threshold: int = 128) -> Image.Image:
    """Invert all pixel values above *threshold* (solarize / Sabattier effect)."""
    return ImageOps.solarize(_ensure_rgb(image), threshold)


def apply_equalize(image: Image.Image) -> Image.Image:
    """Equalize the image histogram for improved contrast."""
    return ImageOps.equalize(_ensure_rgb(image))


def apply_denoise(image: Image.Image) -> Image.Image:
    """Reduce noise by applying three small successive GaussianBlur passes."""
    result = _ensure_rgb(image)
    for _ in range(3):
        result = result.filter(ImageFilter.GaussianBlur(radius=0.5))
    return result


# ── Segmentation ───────────────────────────────────────────────────────────────

def apply_threshold(image: Image.Image, threshold: int = 128) -> Image.Image:
    """Binary threshold on grayscale intensity → returns RGB image."""
    gray = image.convert("L")
    thresholded = gray.point(lambda p: 255 if p >= threshold else 0)
    return thresholded.convert("RGB")


def apply_binary_mask(image: Image.Image, threshold: int = 128) -> Image.Image:
    """Show original pixels where intensity ≥ threshold; black elsewhere."""
    gray = image.convert("L")
    mask = gray.point(lambda p: 255 if p >= threshold else 0).convert("L")
    rgb = _ensure_rgb(image)
    black = Image.new("RGB", rgb.size, (0, 0, 0))
    return Image.composite(rgb, black, mask)


def extract_roi(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """Extract and return the region of interest defined by *box*."""
    return crop_image(image, box)


# ── 3-D Visualisation ──────────────────────────────────────────────────────────

def simulate_3d_surface(image: Image.Image) -> Image.Image:
    """Render a 3-D surface plot from grayscale intensity using Matplotlib.

    Returns the rendered figure as a PIL.Image.
    """
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d import Axes3D  # noqa: F401

    MAX_SIZE = 128
    small = image.convert("L").resize((MAX_SIZE, MAX_SIZE), Image.LANCZOS)
    z = np.array(small, dtype=float)
    x = np.linspace(0, 1, z.shape[1])
    y = np.linspace(0, 1, z.shape[0])
    X, Y = np.meshgrid(x, y)

    fig = plt.figure(figsize=(6, 5), dpi=100)
    ax = fig.add_subplot(111, projection="3d")
    ax.plot_surface(X, Y, z, cmap="viridis", linewidth=0, antialiased=True)
    ax.set_xlabel("X")
    ax.set_ylabel("Y")
    ax.set_zlabel("Intensité")
    ax.set_title("Surface d'intensité 3D")
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100)
    plt.close(fig)
    buf.seek(0)
    return Image.open(buf).copy()


def simulate_depth_map(image: Image.Image) -> Image.Image:
    """Simulate a depth/heat map by colour-mapping grayscale intensity."""
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    gray = np.array(image.convert("L"), dtype=float) / 255.0
    h, w = gray.shape
    fig, ax = plt.subplots(figsize=(w / 100, h / 100), dpi=100)
    ax.imshow(gray, cmap="inferno", vmin=0, vmax=1)
    ax.axis("off")
    plt.tight_layout(pad=0)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, bbox_inches="tight", pad_inches=0)
    plt.close(fig)
    buf.seek(0)
    return Image.open(buf).copy()


def simulate_slice_stack(image: Image.Image, slices: int = 8) -> Image.Image:
    """Arrange *slices* horizontal slices of *image* in a 2-column grid."""
    iw, ih = image.size
    slice_h = max(1, ih // slices)
    cols = 2
    rows = (slices + cols - 1) // cols
    out_w = iw * cols
    out_h = slice_h * rows
    canvas = Image.new("RGB", (out_w, out_h), (30, 30, 30))
    for i in range(slices):
        y0 = i * slice_h
        y1 = min(y0 + slice_h, ih)
        strip = image.crop((0, y0, iw, y1)).convert("RGB")
        strip = strip.resize((iw, slice_h), Image.LANCZOS)
        col = i % cols
        row = i // cols
        canvas.paste(strip, (col * iw, row * slice_h))
    return canvas


# ── Contact sheet ──────────────────────────────────────────────────────────────

def make_contact_sheet(
    images: list[tuple[Image.Image, str]],
    cols: int = 4,
    thumb_size: tuple[int, int] = (200, 150),
    padding: int = 10,
    bg_color: tuple[int, int, int] = (255, 255, 255),
) -> Image.Image:
    """Arrange *images* (PIL image + label) in a grid contact sheet.

    Returns a single RGB image with filename labels below each thumbnail.
    """
    from PIL import ImageDraw, ImageFont
    if not images:
        return Image.new("RGB", (200, 100), bg_color)

    rows = (len(images) + cols - 1) // cols
    label_h = 18
    cell_w = thumb_size[0] + padding * 2
    cell_h = thumb_size[1] + padding * 2 + label_h
    out_w = cell_w * cols
    out_h = cell_h * rows

    sheet = Image.new("RGB", (out_w, out_h), bg_color)
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("arial.ttf", 11)
    except OSError:
        font = ImageFont.load_default()

    for idx, (img, label) in enumerate(images):
        row = idx // cols
        col = idx % cols
        x = col * cell_w + padding
        y = row * cell_h + padding

        thumb = img.copy()
        thumb.thumbnail(thumb_size, Image.LANCZOS)
        tw, th = thumb.size
        off_x = (thumb_size[0] - tw) // 2
        off_y = (thumb_size[1] - th) // 2
        sheet.paste(thumb, (x + off_x, y + off_y))

        short = label if len(label) <= 22 else label[:19] + "…"
        draw.text((x, y + thumb_size[1] + 3), short, fill=(50, 50, 50), font=font)

    return sheet


# ── Splitter ───────────────────────────────────────────────────────────────────

def split_image_tiles(
    image: Image.Image, cols: int, rows: int
) -> list[tuple[Image.Image, int, int]]:
    """Split *image* into *cols* × *rows* tiles.

    Returns list of (tile_image, col_index, row_index).
    """
    iw, ih = image.size
    tile_w = iw // cols
    tile_h = ih // rows
    tiles: list[tuple[Image.Image, int, int]] = []
    for r in range(rows):
        for c in range(cols):
            x0 = c * tile_w
            y0 = r * tile_h
            x1 = x0 + tile_w if c < cols - 1 else iw
            y1 = y0 + tile_h if r < rows - 1 else ih
            tiles.append((image.crop((x0, y0, x1, y1)), c, r))
    return tiles
