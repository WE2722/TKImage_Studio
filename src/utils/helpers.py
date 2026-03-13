"""
helpers.py — General-purpose utility functions for TkImage Studio.
Pure functions with no side effects used across the application.
"""

import os
from pathlib import Path


def format_file_size(num_bytes: int) -> str:
    """Convert a byte count to a human-readable string (B, KB, MB, GB)."""
    if num_bytes < 0:
        return "0 B"
    n: float = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024.0:
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} PB"


def get_extension(path: str) -> str:
    """Return the lowercase file extension including the dot, e.g. '.jpg'."""
    return Path(path).suffix.lower()


def truncate_path(path: str, max_len: int = 40) -> str:
    """Shorten a path for display by keeping the tail when it is too long."""
    if len(path) <= max_len:
        return path
    sep = os.sep
    parts = path.replace("/", sep).split(sep)
    result = parts[-1]
    for part in reversed(parts[:-1]):
        candidate = part + sep + result
        if len(candidate) + 4 > max_len:
            result = "..." + sep + result
            break
        result = candidate
    return result


def clamp(value: float, low: float, high: float) -> float:
    """Return *value* clamped to the range [low, high]."""
    return max(low, min(high, value))


def base_filename(path: str) -> str:
    """Return just the filename (with extension) from a path."""
    return os.path.basename(path)


def stem(path: str) -> str:
    """Return the filename without extension."""
    return Path(path).stem


def get_project_root() -> str:
    """Return the tkimage_studio project root directory.

    Resolves from this file's location:
      helpers.py lives at  <root>/src/utils/helpers.py
      so root = dirname(dirname(dirname(__file__)))
    """
    utils_dir = os.path.dirname(os.path.abspath(__file__))  # src/utils/
    src_dir   = os.path.dirname(utils_dir)                   # src/
    return os.path.dirname(src_dir)                          # tkimage_studio/


def short_name(path: str, max_chars: int = 20) -> str:
    """Return a display-friendly short name, truncated with ellipsis."""
    name = os.path.basename(path)
    if len(name) <= max_chars:
        return name
    stem_, ext = os.path.splitext(name)
    keep = max_chars - len(ext) - 3
    if keep < 1:
        return name[:max_chars]
    return stem_[:keep] + "…" + ext


def center_window(win, parent=None) -> None:
    """Centre a Toplevel window on *parent* (or on screen if parent is None)."""
    win.update_idletasks()
    w = win.winfo_width()
    h = win.winfo_height()
    if parent is not None:
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        x = px + (pw - w) // 2
        y = py + (ph - h) // 2
    else:
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
    win.geometry(f"+{max(0, x)}+{max(0, y)}")
