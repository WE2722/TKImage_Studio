"""
utils/__init__.py — Makes src/utils a Python package.
"""

from src.utils.constants import (
    APP_TITLE,
    VERSION,
    WINDOW_SIZE,
    IMAGE_EXTENSIONS,
    COLOR_PALETTE,
    FONT_MONO,
    FONT_UI,
)
from src.utils.helpers import format_file_size, get_extension, truncate_path, clamp
from src.utils.validators import is_valid_image, is_valid_folder, is_supported_extension

__all__ = [
    "APP_TITLE", "VERSION", "WINDOW_SIZE", "IMAGE_EXTENSIONS",
    "COLOR_PALETTE", "FONT_MONO", "FONT_UI",
    "format_file_size", "get_extension", "truncate_path", "clamp",
    "is_valid_image", "is_valid_folder", "is_supported_extension",
]
