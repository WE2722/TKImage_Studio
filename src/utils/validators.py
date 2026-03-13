"""
validators.py — Input validation helpers for TkImage Studio.
Centralises all checks so every module can import from one place.
"""

import os
from src.utils.constants import IMAGE_EXTENSIONS
from src.utils.helpers import get_extension


def is_valid_image(path: str) -> bool:
    """Return True if *path* is an existing file with a supported image extension."""
    if not path:
        return False
    if not os.path.isfile(path):
        return False
    return is_supported_extension(path)


def is_valid_folder(path: str) -> bool:
    """Return True if *path* is an existing, readable directory."""
    if not path:
        return False
    return os.path.isdir(path)


def is_supported_extension(path: str) -> bool:
    """Return True if the file extension is in IMAGE_EXTENSIONS."""
    return get_extension(path) in IMAGE_EXTENSIONS
