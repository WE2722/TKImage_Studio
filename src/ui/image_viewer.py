"""
image_viewer.py — Central image display canvas for TkImage Studio v2.0.
Phase 2.1 upgrades:
  - Zoom indicator overlay (e.g. "142%") in the top-right of the canvas.
  - Real-time crop rectangle with pixel dimensions shown during drag.
  - Double-click → fit to window.
  - Middle-click drag for pan (in addition to left-click drag).
  - Checkerboard background for images with alpha channel.
  - zoom_original() → 1:1 (100%) zoom.
  - _on_canvas_resize now keeps current zoom instead of calling fit_to_window.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from PIL import Image, ImageTk

from src.utils.constants import (
    COLOR_PALETTE,
    THUMBNAIL_SIZE,
    THUMBNAIL_STRIP_HEIGHT,
    ZOOM_STEP_DEFAULT,
    ZOOM_MIN,
    ZOOM_MAX,
)
from src.utils.helpers import clamp, base_filename


class ImageViewer(tk.Frame):
    """Canvas-based image viewer with zoom/pan/crop capabilities.

    Parameters
    ----------
    master : tk.Widget
        Parent widget.
    on_crop_selected : Callable[[tuple], None]
        Called with (x1, y1, x2, y2) in *original image* coordinates when
        the user finishes a crop selection.
    color_palette : dict | None
        Override the default color palette (e.g. for light mode).
    """

    def __init__(
        self,
        master: tk.Widget,
        on_crop_selected: Callable[[tuple], None],
        on_pixel_hover: Optional[Callable[[int, int, tuple], None]] = None,
        color_palette: Optional[dict] = None,
    ) -> None:
        self._cp = color_palette or COLOR_PALETTE
        super().__init__(master, bg=self._cp["bg_dark"])
        self._on_crop_selected = on_crop_selected
        self._on_pixel_hover   = on_pixel_hover

        # PIL image (original, full resolution)
        self._pil_image: Optional[Image.Image] = None
        # PhotoImage displayed on canvas
        self._tk_image: Optional[ImageTk.PhotoImage] = None
        # Checkerboard background PhotoImage (alpha images only)
        self._checker_tk: Optional[ImageTk.PhotoImage] = None

        # Zoom / pan state
        self._zoom: float        = 1.0
        self._pan_x: float       = 0.0
        self._pan_y: float       = 0.0
        self._pan_start: Optional[tuple[int, int]] = None
        self._first_load: bool   = True   # trigger fit on first display

        # Crop-mode state
        self._crop_mode: bool = False
        self._crop_rect_id: Optional[int]        = None
        self._crop_start: Optional[tuple[int, int]] = None

        # Color-picker mode
        self._color_pick_mode: bool = False
        self._pick_callback: Optional[Callable[[tuple[int, int, int], int, int], None]] = None
        self._pick_history: list[tuple[int, int, int]] = []

        # Canvas item ids
        self._img_item: Optional[int]      = None
        self._checker_item: Optional[int]  = None
        self._zoom_label_id: Optional[int] = None
        self._dim_label_id: Optional[int]  = None

        # Thumbnail strip state
        self._thumb_labels: list[tk.Label]                = []
        self._thumb_images: list[ImageTk.PhotoImage]      = []
        self._thumb_paths: list[str]                      = []
        self._selected_thumb: int                         = -1
        self._on_thumbnail_click: Optional[Callable[[int], None]] = None

        self._build()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        """Build the canvas and thumbnail strip."""
        self.rowconfigure(0, weight=1)
        self.rowconfigure(1, weight=0, minsize=THUMBNAIL_STRIP_HEIGHT)
        self.columnconfigure(0, weight=1)

        self._canvas = tk.Canvas(
            self,
            bg=self._cp["canvas_bg"],
            highlightthickness=0,
            cursor="crosshair",
        )
        self._canvas.grid(row=0, column=0, sticky="nsew")

        # Thumbnail strip
        strip_outer = tk.Frame(
            self,
            bg=self._cp["thumbnail_bg"],
            height=THUMBNAIL_STRIP_HEIGHT,
        )
        strip_outer.grid(row=1, column=0, sticky="ew")
        strip_outer.grid_propagate(False)

        self._strip_canvas = tk.Canvas(
            strip_outer,
            bg=self._cp["thumbnail_bg"],
            height=THUMBNAIL_STRIP_HEIGHT,
            highlightthickness=0,
        )
        self._strip_scrollbar = tk.Scrollbar(
            strip_outer, orient="horizontal",
            command=self._strip_canvas.xview,
        )
        self._strip_canvas.configure(xscrollcommand=self._strip_scrollbar.set)
        self._strip_scrollbar.pack(side="bottom", fill="x")
        self._strip_canvas.pack(side="left", fill="both", expand=True)

        self._strip_frame = tk.Frame(
            self._strip_canvas, bg=self._cp["thumbnail_bg"]
        )
        self._strip_frame_id = self._strip_canvas.create_window(
            (0, 0), window=self._strip_frame, anchor="nw"
        )
        self._strip_frame.bind(
            "<Configure>",
            lambda e: self._strip_canvas.configure(
                scrollregion=self._strip_canvas.bbox("all")
            ),
        )

        # Bindings
        self._canvas.bind("<Configure>",           self._on_canvas_resize)
        self._canvas.bind("<MouseWheel>",           self._on_mousewheel)
        self._canvas.bind("<Button-4>",             lambda e: self._zoom_by(ZOOM_STEP_DEFAULT, e))
        self._canvas.bind("<Button-5>",             lambda e: self._zoom_by(1 / ZOOM_STEP_DEFAULT, e))
        self._canvas.bind("<ButtonPress-1>",        self._on_press)
        self._canvas.bind("<B1-Motion>",            self._on_drag)
        self._canvas.bind("<ButtonRelease-1>",      self._on_release)
        self._canvas.bind("<Double-Button-1>",      self._on_double_click)
        self._canvas.bind("<ButtonPress-2>",        self._on_mid_press)
        self._canvas.bind("<B2-Motion>",            self._on_mid_drag)
        self._canvas.bind("<ButtonRelease-2>",      self._on_mid_release)
        self._canvas.bind("<Motion>",               self._on_motion)

        # Placeholder text
        self._canvas.create_text(
            10, 10,
            text="Ouvrir une image (Ctrl+O) ou un dossier (Ctrl+Shift+O)",
            anchor="nw",
            fill=self._cp["text_muted"],
            font=("Segoe UI", 11),
            tags="placeholder",
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_image(self, pil_image: Image.Image) -> None:
        """Display *pil_image* centred and scaled to fit the canvas."""
        self._pil_image = pil_image
        self._canvas.delete("placeholder")
        if self._first_load:
            self.fit_to_window()
            self._first_load = False
        else:
            self._redraw()

    def clear(self) -> None:
        """Remove the current image from the canvas."""
        self._pil_image = None
        self._tk_image = None
        self._canvas.delete("all")
        self._first_load = True
        self._canvas.create_text(
            10, 10,
            text="Ouvrir une image (Ctrl+O) ou un dossier (Ctrl+Shift+O)",
            anchor="nw",
            fill=self._cp["text_muted"],
            font=("Segoe UI", 11),
            tags="placeholder",
        )

    # ------------------------------------------------------------------
    # Spinner overlay (shown during async loads)
    # ------------------------------------------------------------------

    def show_spinner(self) -> None:
        """Draw a 'Chargement…' overlay on the canvas while loading."""
        self._canvas.delete("spinner")
        cx = self._canvas.winfo_width() // 2 or 200
        cy = self._canvas.winfo_height() // 2 or 150
        self._canvas.create_rectangle(
            cx - 90, cy - 22, cx + 90, cy + 22,
            fill=self._cp.get("bg_dark", "#1e1e1e"),
            outline=self._cp.get("border", "#444"),
            tags="spinner",
        )
        self._canvas.create_text(
            cx, cy,
            text="⏳  Chargement…",
            fill=self._cp.get("accent", "#61afef"),
            font=("Segoe UI", 12),
            tags="spinner",
        )

    def hide_spinner(self) -> None:
        """Remove the spinner overlay."""
        self._canvas.delete("spinner")

    def zoom_in(self) -> None:
        """Zoom in by one step, centred on the canvas."""
        self._zoom_by(ZOOM_STEP_DEFAULT)

    def zoom_out(self) -> None:
        """Zoom out by one step, centred on the canvas."""
        self._zoom_by(1 / ZOOM_STEP_DEFAULT)

    def zoom_original(self) -> None:
        """Set zoom to 1:1 (100%), centred on the canvas."""
        if self._pil_image is None:
            return
        cw = self._canvas.winfo_width() or 800
        ch = self._canvas.winfo_height() or 600
        iw, ih = self._pil_image.size
        self._zoom  = 1.0
        self._pan_x = (cw - iw) / 2
        self._pan_y = (ch - ih) / 2
        self._redraw()

    def fit_to_window(self) -> None:
        """Scale image so it fits entirely within the canvas."""
        if self._pil_image is None:
            return
        cw = max(1, self._canvas.winfo_width()  or 800)
        ch = max(1, self._canvas.winfo_height() or 600)
        iw, ih = self._pil_image.size
        self._zoom  = min(cw / iw, ch / ih)
        self._pan_x = (cw - iw * self._zoom) / 2
        self._pan_y = (ch - ih * self._zoom) / 2
        self._redraw()

    def enable_crop_mode(self, enable: bool = True) -> None:
        """Enter or exit crop-selection mode."""
        self._crop_mode      = enable
        self._color_pick_mode = False
        cursor = "crosshair" if enable else ("fleur" if self._pil_image else "crosshair")
        self._canvas.configure(cursor=cursor)
        if not enable and self._crop_rect_id:
            self._canvas.delete(self._crop_rect_id)
            self._crop_rect_id = None
        if not enable and self._dim_label_id:
            self._canvas.delete(self._dim_label_id)
            self._dim_label_id = None

    def enable_color_pick_mode(
        self,
        enable: bool = True,
        callback: Optional[Callable[[tuple[int, int, int], int, int], None]] = None,
    ) -> None:
        """Enter or exit colour-picker mode."""
        self._color_pick_mode = enable
        self._pick_callback   = callback
        self._crop_mode       = False
        cursor = "tcross" if enable else ("fleur" if self._pil_image else "crosshair")
        self._canvas.configure(cursor=cursor)

    def get_pick_history(self) -> list[tuple[int, int, int]]:
        """Return the last 10 picked colours."""
        return list(self._pick_history[-10:])

    def get_current_box(self) -> Optional[tuple[int, int, int, int]]:
        """Return the crop box in *original image* pixel coordinates."""
        if self._crop_start is None or self._crop_rect_id is None:
            return None
        coords = self._canvas.coords(self._crop_rect_id)
        if len(coords) < 4:
            return None
        return self._canvas_to_image_box(
            int(coords[0]), int(coords[1]),
            int(coords[2]), int(coords[3]),
        )

    def update_thumbnails(
        self,
        image_paths: list[str],
        on_click: Optional[Callable[[int], None]] = None,
    ) -> None:
        """Populate the thumbnail strip with small previews."""
        self._on_thumbnail_click = on_click
        for lbl in self._thumb_labels:
            lbl.master.destroy()   # destroy container frame
        self._thumb_labels.clear()
        self._thumb_images.clear()
        self._thumb_paths = list(image_paths)

        for idx, path in enumerate(image_paths):
            try:
                img = Image.open(path)
                img.thumbnail(THUMBNAIL_SIZE, Image.LANCZOS)
                tk_img = ImageTk.PhotoImage(img)
            except Exception:
                placeholder = Image.new("RGB", THUMBNAIL_SIZE, (80, 80, 80))
                tk_img = ImageTk.PhotoImage(placeholder)

            self._thumb_images.append(tk_img)
            container = tk.Frame(
                self._strip_frame,
                bg=self._cp["thumbnail_bg"],
                padx=2, pady=2,
            )
            container.pack(side="left", padx=2, pady=4)

            lbl = tk.Label(
                container,
                image=tk_img,
                bg=self._cp["thumbnail_bg"],
                cursor="hand2",
                relief="flat",
                borderwidth=2,
            )
            lbl.pack()
            name_lbl = tk.Label(
                container,
                text=base_filename(path)[:12],
                bg=self._cp["thumbnail_bg"],
                fg=self._cp["text_secondary"],
                font=("Segoe UI", 7),
            )
            name_lbl.pack()

            lbl.bind("<Button-1>",      lambda e, i=idx: self._thumb_clicked(i))
            name_lbl.bind("<Button-1>", lambda e, i=idx: self._thumb_clicked(i))
            self._thumb_labels.append(lbl)

    def select_thumbnail(self, index: int) -> None:
        """Highlight the thumbnail at *index*."""
        for i, lbl in enumerate(self._thumb_labels):
            if i == index:
                lbl.configure(bg=self._cp["thumbnail_sel"], relief="solid")
            else:
                lbl.configure(bg=self._cp["thumbnail_bg"], relief="flat")
        self._selected_thumb = index

    def update_palette(self, palette: dict) -> None:
        """Swap the color palette (for theme switching)."""
        self._cp = palette
        self._canvas.configure(bg=palette["canvas_bg"])

    # ------------------------------------------------------------------
    # Private rendering
    # ------------------------------------------------------------------

    def _redraw(self) -> None:
        """Re-render the PIL image onto the canvas at current zoom/pan."""
        if self._pil_image is None:
            return
        iw, ih = self._pil_image.size
        disp_w = max(1, int(iw * self._zoom))
        disp_h = max(1, int(ih * self._zoom))

        try:
            resized = self._pil_image.resize((disp_w, disp_h), Image.LANCZOS)
            # Checkerboard composite if image has alpha
            if "A" in self._pil_image.getbands():
                resized = self._composite_over_checker(resized, disp_w, disp_h)
            self._tk_image = ImageTk.PhotoImage(resized)
        except Exception:
            return

        self._canvas.delete("image_item")
        self._canvas.delete("checker_item")
        self._img_item = self._canvas.create_image(
            int(self._pan_x),
            int(self._pan_y),
            anchor="nw",
            image=self._tk_image,
            tags="image_item",
        )
        self._canvas.tag_lower("image_item")
        self._update_zoom_label()

    def _composite_over_checker(
        self, resized: Image.Image, w: int, h: int
    ) -> Image.Image:
        """Composite *resized* (RGBA) over a checkerboard background."""
        import numpy as np
        xs = np.arange(w) // 8
        ys = np.arange(h) // 8
        pattern = (xs[np.newaxis, :] + ys[:, np.newaxis]) % 2
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        ca = tuple(int(x, 16) for x in (
            self._cp["checker_a"][1:3],
            self._cp["checker_a"][3:5],
            self._cp["checker_a"][5:7],
        ))
        cb = tuple(int(x, 16) for x in (
            self._cp["checker_b"][1:3],
            self._cp["checker_b"][3:5],
            self._cp["checker_b"][5:7],
        ))
        arr[pattern == 0] = ca
        arr[pattern == 1] = cb
        bg = Image.fromarray(arr, "RGB")
        if resized.mode == "RGBA":
            bg.paste(resized, mask=resized.split()[3])
        else:
            rgba = resized.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[3])
        return bg

    def _update_zoom_label(self) -> None:
        """Draw or update the zoom % indicator in the top-right corner."""
        cw = self._canvas.winfo_width() or 800
        pct = f"{int(round(self._zoom * 100))}%"
        if self._zoom_label_id is not None:
            self._canvas.delete(self._zoom_label_id)
        self._zoom_label_id = self._canvas.create_text(
            cw - 8, 8,
            text=pct,
            anchor="ne",
            fill=self._cp["text_primary"],
            font=("Segoe UI", 9, "bold"),
            tags="zoom_label",
        )

    # ------------------------------------------------------------------
    # Zoom
    # ------------------------------------------------------------------

    def _zoom_by(
        self, factor: float, event: Optional[tk.Event] = None
    ) -> None:
        """Multiply zoom by *factor*, keeping the cursor position fixed."""
        new_zoom = clamp(self._zoom * factor, ZOOM_MIN, ZOOM_MAX)
        if abs(new_zoom - self._zoom) < 1e-9:
            return

        if event:
            cx, cy = event.x, event.y
        else:
            cw = self._canvas.winfo_width()
            ch = self._canvas.winfo_height()
            cx, cy = cw / 2, ch / 2

        self._pan_x = cx - (cx - self._pan_x) * (new_zoom / self._zoom)
        self._pan_y = cy - (cy - self._pan_y) * (new_zoom / self._zoom)
        self._zoom  = new_zoom
        self._redraw()

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_mousewheel(self, event: tk.Event) -> None:
        """Handle mouse-wheel zoom (Windows/macOS: event.delta ±120)."""
        if event.delta > 0:
            self._zoom_by(ZOOM_STEP_DEFAULT, event)
        else:
            self._zoom_by(1 / ZOOM_STEP_DEFAULT, event)

    def _on_canvas_resize(self, _event: tk.Event) -> None:
        """On resize: redraw at current zoom (do NOT auto-fit)."""
        if self._pil_image is not None and not self._first_load:
            self._redraw()
        elif self._pil_image is not None and self._first_load:
            self.fit_to_window()
            self._first_load = False

    def _on_double_click(self, event: tk.Event) -> None:
        """Double-click → fit image to window."""
        if not self._crop_mode and self._pil_image is not None:
            self.fit_to_window()

    def _on_press(self, event: tk.Event) -> None:
        if self._color_pick_mode:
            self._do_color_pick(event.x, event.y)
            return
        if self._crop_mode:
            self._crop_start = (event.x, event.y)
            if self._crop_rect_id:
                self._canvas.delete(self._crop_rect_id)
                self._crop_rect_id = None
        else:
            self._pan_start = (event.x, event.y)

    def _on_drag(self, event: tk.Event) -> None:
        if self._crop_mode and self._crop_start:
            x0, y0 = self._crop_start
            if self._crop_rect_id:
                self._canvas.delete(self._crop_rect_id)
            self._crop_rect_id = self._canvas.create_rectangle(
                x0, y0, event.x, event.y,
                outline=self._cp["crop_rect"],
                width=2,
                tags="crop_rect",
            )
            self._update_dim_label(x0, y0, event.x, event.y)
        elif self._pan_start:
            dx = event.x - self._pan_start[0]
            dy = event.y - self._pan_start[1]
            self._pan_x += dx
            self._pan_y += dy
            self._pan_start = (event.x, event.y)
            self._redraw()

    def _on_release(self, event: tk.Event) -> None:
        if self._crop_mode and self._crop_start:
            x0, y0 = self._crop_start
            x1, y1 = event.x, event.y
            x0, x1 = min(x0, x1), max(x0, x1)
            y0, y1 = min(y0, y1), max(y0, y1)
            if (x1 - x0) > 4 and (y1 - y0) > 4:
                box = self._canvas_to_image_box(x0, y0, x1, y1)
                if box:
                    self._on_crop_selected(box)
            self._crop_start = None
            if self._dim_label_id:
                self._canvas.delete(self._dim_label_id)
                self._dim_label_id = None
        else:
            self._pan_start = None

    # Middle-click pan (Button-2)
    def _on_mid_press(self, event: tk.Event) -> None:
        self._pan_start = (event.x, event.y)

    def _on_mid_drag(self, event: tk.Event) -> None:
        if self._pan_start:
            self._pan_x += event.x - self._pan_start[0]
            self._pan_y += event.y - self._pan_start[1]
            self._pan_start = (event.x, event.y)
            self._redraw()

    def _on_mid_release(self, _event: tk.Event) -> None:
        self._pan_start = None

    def _on_motion(self, event: tk.Event) -> None:
        """Update crop dimension label in real time and pixel hover callback."""
        if self._crop_mode and self._crop_start and self._crop_rect_id:
            self._update_dim_label(
                self._crop_start[0], self._crop_start[1],
                event.x, event.y,
            )
        # Pixel hover: report image-space coordinates + colour
        if self._pil_image is not None and self._on_pixel_hover is not None:
            ix = int((event.x - self._pan_x) / self._zoom)
            iy = int((event.y - self._pan_y) / self._zoom)
            iw, ih = self._pil_image.size
            if 0 <= ix < iw and 0 <= iy < ih:
                try:
                    pixel = self._pil_image.convert("RGB").getpixel((ix, iy))
                    self._on_pixel_hover(ix, iy, pixel)
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Crop dimension overlay
    # ------------------------------------------------------------------

    def _update_dim_label(
        self, cx0: int, cy0: int, cx1: int, cy1: int
    ) -> None:
        """Show crop region pixel dimensions over the canvas."""
        box = self._canvas_to_image_box(
            min(cx0, cx1), min(cy0, cy1),
            max(cx0, cx1), max(cy0, cy1),
        )
        if box is None:
            return
        w = box[2] - box[0]
        h = box[3] - box[1]
        lx = min(cx0, cx1) + 4
        ly = min(cy0, cy1) - 16
        if self._dim_label_id:
            self._canvas.delete(self._dim_label_id)
        self._dim_label_id = self._canvas.create_text(
            lx, ly,
            text=f"{w} × {h} px",
            anchor="nw",
            fill=self._cp["warning"],
            font=("Segoe UI", 9, "bold"),
            tags="dim_label",
        )

    # ------------------------------------------------------------------
    # Colour picker
    # ------------------------------------------------------------------

    def _do_color_pick(self, cx: int, cy: int) -> None:
        """Pick the colour at canvas coordinate (cx, cy) in original image."""
        if self._pil_image is None:
            return
        ix = int((cx - self._pan_x) / self._zoom)
        iy = int((cy - self._pan_y) / self._zoom)
        iw, ih = self._pil_image.size
        ix = max(0, min(ix, iw - 1))
        iy = max(0, min(iy, ih - 1))
        try:
            pixel = self._pil_image.convert("RGB").getpixel((ix, iy))
            rgb: tuple[int, int, int] = (int(pixel[0]), int(pixel[1]), int(pixel[2]))
            self._pick_history.append(rgb)
            if len(self._pick_history) > 10:
                self._pick_history.pop(0)
            if self._pick_callback:
                self._pick_callback(rgb, ix, iy)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------
    # Coordinate transform helpers
    # ------------------------------------------------------------------

    def _canvas_to_image_box(
        self, cx0: int, cy0: int, cx1: int, cy1: int
    ) -> Optional[tuple[int, int, int, int]]:
        """Convert canvas pixel rectangle to original-image pixel rectangle."""
        if self._pil_image is None:
            return None
        iw, ih = self._pil_image.size

        def to_img(cx: int, cy: int) -> tuple[int, int]:
            ix = int((cx - self._pan_x) / self._zoom)
            iy = int((cy - self._pan_y) / self._zoom)
            return (int(clamp(ix, 0, iw)), int(clamp(iy, 0, ih)))

        ix0, iy0 = to_img(cx0, cy0)
        ix1, iy1 = to_img(cx1, cy1)
        if ix1 <= ix0 or iy1 <= iy0:
            return None
        return (ix0, iy0, ix1, iy1)

    # ------------------------------------------------------------------
    # Thumbnail helpers
    # ------------------------------------------------------------------

    def _thumb_clicked(self, index: int) -> None:
        self.select_thumbnail(index)
        if self._on_thumbnail_click:
            self._on_thumbnail_click(index)
