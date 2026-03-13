"""
constants.py — Application-wide constants for TkImage Studio v2.0.
All magic values, UI dimensions, color palettes, and supported formats are defined here.
No magic numbers anywhere else in the codebase — import from here.
"""

APP_TITLE: str = "TkImage Studio"
VERSION: str = "2.0.0"
WINDOW_SIZE: str = "1400x900"
WINDOW_MIN_W: int = 960
WINDOW_MIN_H: int = 620

LEFT_TOOLBAR_WIDTH: int = 62
RIGHT_PANEL_WIDTH: int = 300
THUMBNAIL_SIZE: tuple[int, int] = (80, 60)
THUMBNAIL_STRIP_HEIGHT: int = 90
SLOT_TABS_HEIGHT: int = 36

UNDO_STACK_MAX: int = 20
LRU_CACHE_MAX: int = 50
API_TIMEOUT: int = 10
MAX_SLOTS: int = 6
AUTOSAVE_DEBOUNCE_MS: int = 1500
MAX_RECENT_FILES: int = 10
MAX_LOG_BYTES: int = 5 * 1024 * 1024   # 5 MB
MEMORY_GUARD_MB: int = 500
MAX_DISPLAY_MB: int = 50

ZOOM_STEP_DEFAULT: float = 1.2
ZOOM_MIN: float = 0.05
ZOOM_MAX: float = 16.0

# Layout mode identifiers
LAYOUT_SINGLE: str = "single"
LAYOUT_2X1: str = "2x1"
LAYOUT_2X2: str = "2x2"
LAYOUT_3X2: str = "3x2"
LAYOUT_COMPARE: str = "compare"

# Theme identifiers
THEME_DARK: str = "dark"
THEME_LIGHT: str = "light"

IMAGE_EXTENSIONS: tuple[str, ...] = (
    ".jpg", ".jpeg", ".png", ".bmp",
    ".gif", ".tiff", ".tif", ".webp",
    ".ico", ".ppm", ".pgm",
)

FONT_MONO: tuple  = ("Courier New", 10)
FONT_UI: tuple    = ("Segoe UI", 10)
FONT_SMALL: tuple = ("Segoe UI", 9)
FONT_BOLD: tuple  = ("Segoe UI", 10, "bold")
FONT_TITLE: tuple = ("Segoe UI", 12, "bold")

# Dark theme (default)
COLOR_PALETTE: dict[str, str] = {
    "bg_dark":        "#1e1e2e",
    "bg_medium":      "#2a2a3e",
    "bg_light":       "#313145",
    "bg_panel":       "#252535",
    "accent":         "#7c6af7",
    "accent_hover":   "#9b8df9",
    "text_primary":   "#cdd6f4",
    "text_secondary": "#a6adc8",
    "text_muted":     "#6c7086",
    "success":        "#a6e3a1",
    "warning":        "#f9e2af",
    "error":          "#f38ba8",
    "border":         "#45475a",
    "crop_rect":      "#ff5555",
    "thumbnail_bg":   "#181825",
    "thumbnail_sel":  "#7c6af7",
    "canvas_bg":      "#11111b",
    "toolbar_bg":     "#1e1e2e",
    "status_bg":      "#181825",
    "slot_active":    "#7c6af7",
    "slot_modified":  "#f9e2af",
    "slot_normal":    "#313145",
    "histbar_r":      "#f38ba8",
    "histbar_g":      "#a6e3a1",
    "histbar_b":      "#89b4fa",
    "histbar_gray":   "#a6adc8",
    "checker_a":      "#555566",
    "checker_b":      "#666677",
    "tabs_bg":        "#181825",
    "tab_active":     "#7c6af7",
    "tab_normal":     "#252535",
    "tab_modified":   "#f9e2af",
}

# Light theme
LIGHT_PALETTE: dict[str, str] = {
    "bg_dark":        "#f0f0f5",
    "bg_medium":      "#e8e8f0",
    "bg_light":       "#dcdcec",
    "bg_panel":       "#e8e8f4",
    "accent":         "#5a4fcb",
    "accent_hover":   "#7265d8",
    "text_primary":   "#1a1a2e",
    "text_secondary": "#3a3a5c",
    "text_muted":     "#7a7a9a",
    "success":        "#2d7a3f",
    "warning":        "#a86400",
    "error":          "#c0392b",
    "border":         "#c0c0d8",
    "crop_rect":      "#cc0000",
    "thumbnail_bg":   "#d8d8e8",
    "thumbnail_sel":  "#5a4fcb",
    "canvas_bg":      "#ffffff",
    "toolbar_bg":     "#e0e0f0",
    "status_bg":      "#d4d4e4",
    "slot_active":    "#5a4fcb",
    "slot_modified":  "#c8501a",
    "slot_normal":    "#dcdcec",
    "histbar_r":      "#c0392b",
    "histbar_g":      "#27ae60",
    "histbar_b":      "#2980b9",
    "histbar_gray":   "#7f8c8d",
    "checker_a":      "#cccccc",
    "checker_b":      "#dddddd",
    "tabs_bg":        "#d4d4e4",
    "tab_active":     "#5a4fcb",
    "tab_normal":     "#e0e0f0",
    "tab_modified":   "#c8501a",
}

# Persistent file paths (relative to project root)
SESSION_ANNOTATIONS_PATH: str  = "data/annotations/session.json"
SESSION_LABELS_PATH: str        = "data/labels/session_labels.json"
API_CONFIG_PATH: str            = "models/api_config.json"
CONFIG_PATH: str                = "data/cache/config.json"
LOG_PATH: str                   = "data/cache/app.log"
SESSION_STATE_PATH: str         = "data/cache/session_state.json"
ANNOTATION_TEMPLATES_PATH: str  = "data/annotations/templates.json"
ERROR_LOG_PATH: str             = "data/cache/session_errors.log"

# Phase 3 / ML paths
PIPELINES_PATH: str             = "data/pipelines/"
PIPELINE_RUN_STATE_PATH: str    = "data/cache/pipeline_run_state.json"
REVIEW_SESSIONS_PATH: str       = "data/cache/review_sessions/"
SAM_MODEL_DIR: str              = "models/sam/"
GDINO_MODEL_DIR: str            = "models/gdino/"
CLIP_MODEL_DIR: str             = "models/clip/"
EXPORT_DIR: str                 = "data/exports/"
DATASET_SPLITS_PATH: str        = "data/splits/"
QUALITY_REPORT_PATH: str        = "data/cache/quality_report.json"
