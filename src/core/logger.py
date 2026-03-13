"""
logger.py — Enhanced application logging for TkImage Studio.

Sets up a RotatingFileHandler + StreamHandler and provides an in-app
Toplevel log viewer accessible via Aide → Voir les logs.
"""

from __future__ import annotations

import logging
import os
import tkinter as tk
from logging.handlers import RotatingFileHandler
from typing import Optional

from src.utils.constants import LOG_PATH, MAX_LOG_BYTES
from src.utils.helpers import get_project_root

_LEVEL_COLORS = {
    "DEBUG":    "#a6adc8",
    "INFO":     "#cdd6f4",
    "WARNING":  "#f9e2af",
    "ERROR":    "#f38ba8",
    "CRITICAL": "#ff5555",
}

_LOG_FORMAT = "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging() -> None:
    """Configure root logger with rotating file + console handlers.

    Safe to call multiple times — only configures if no handlers exist yet.
    """
    root_logger = logging.getLogger()
    if root_logger.handlers:
        return  # already configured

    root_logger.setLevel(logging.DEBUG)

    # ── File handler (DEBUG+) ─────────────────────────────────────────
    log_path = os.path.join(get_project_root(), LOG_PATH)
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=MAX_LOG_BYTES,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
    root_logger.addHandler(file_handler)

    # ── Console handler (INFO+) ────────────────────────────────────────
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
    root_logger.addHandler(console_handler)


class _StatusBarHandler(logging.Handler):
    """A logging.Handler that forwards WARNING/ERROR messages to a Tkinter StringVar."""

    def __init__(self, status_var: tk.StringVar) -> None:
        super().__init__(level=logging.WARNING)
        self._var = status_var

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level_prefix = "⚠️ " if record.levelno == logging.WARNING else "❌ "
            msg = f"{level_prefix}{record.getMessage()}"
            self._var.set(msg)
        except Exception:  # noqa: BLE001
            self.handleError(record)


def attach_status_bar_handler(status_var: tk.StringVar) -> None:
    """Route WARNING and ERROR log messages to *status_var* (Tkinter StringVar)."""
    handler = _StatusBarHandler(status_var)
    logging.getLogger().addHandler(handler)


class LogViewerDialog(tk.Toplevel):
    """Scrollable in-app log viewer.

    Opened via Aide → Voir les logs.
    Shows the current log file with colour-coding per level.
    Auto-refreshes every 2 s while open.
    """

    _REFRESH_MS: int = 2000

    def __init__(
        self,
        parent: tk.Tk,
        color_palette: Optional[dict] = None,
    ) -> None:
        super().__init__(parent)
        self._cp = color_palette or {}
        self._log_path = os.path.join(get_project_root(), LOG_PATH)
        self._after_id: Optional[str] = None
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._load_log()
        self._schedule_refresh()
        self.title("Journal d'application — TkImage Studio")
        self.geometry("900x500")
        self._center()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        cp = self._cp
        bg = cp.get("bg_dark", "#1e1e2e")
        fg = cp.get("text_primary", "#cdd6f4")
        self.configure(bg=bg)

        # Top controls
        bar = tk.Frame(self, bg=bg)
        bar.pack(fill="x", padx=8, pady=(8, 4))

        tk.Label(bar, text="Journal d'application", bg=bg, fg=fg,
                 font=("Segoe UI", 11, "bold")).pack(side="left")

        tk.Button(
            bar, text="🔄 Actualiser", bg=cp.get("bg_medium", "#2a2a3e"),
            fg=fg, relief="flat", padx=8, command=self._load_log,
        ).pack(side="right", padx=4)

        tk.Button(
            bar, text="🗑️ Effacer", bg=cp.get("error", "#f38ba8"),
            fg="#fff", relief="flat", padx=8, command=self._clear_log,
        ).pack(side="right", padx=4)

        # Filter bar
        fbar = tk.Frame(self, bg=bg)
        fbar.pack(fill="x", padx=8, pady=(0, 4))
        tk.Label(fbar, text="Niveau min :", bg=bg, fg=fg,
                 font=("Segoe UI", 9)).pack(side="left")
        levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        self._level_var = tk.StringVar(value="DEBUG")
        level_combo = tk.OptionMenu(fbar, self._level_var, *levels,
                                    command=lambda _: self._load_log())
        level_combo.configure(bg=cp.get("bg_medium", "#2a2a3e"), fg=fg,
                               relief="flat", highlightthickness=0)
        level_combo.pack(side="left", padx=4)

        # Scrollable text widget
        frame = tk.Frame(self, bg=bg)
        frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self._text = tk.Text(
            frame, bg=cp.get("bg_panel", "#252535"), fg=fg,
            font=("Courier New", 9), state="disabled",
            wrap="none", relief="flat", bd=0,
        )
        vsb = tk.Scrollbar(frame, orient="vertical", command=self._text.yview,
                           bg=cp.get("bg_medium", "#2a2a3e"))
        hsb = tk.Scrollbar(frame, orient="horizontal", command=self._text.xview,
                           bg=cp.get("bg_medium", "#2a2a3e"))
        self._text.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        vsb.pack(side="right", fill="y")
        hsb.pack(side="bottom", fill="x")
        self._text.pack(fill="both", expand=True)

        # Configure colour tags
        for level, color in _LEVEL_COLORS.items():
            self._text.tag_configure(level, foreground=color)

    # ------------------------------------------------------------------
    # Log loading
    # ------------------------------------------------------------------

    def _load_log(self) -> None:
        if not os.path.isfile(self._log_path):
            self._set_text("(Aucun fichier journal trouvé)")
            return

        min_level_name = self._level_var.get() if hasattr(self, "_level_var") else "DEBUG"
        min_level = getattr(logging, min_level_name, logging.DEBUG)

        try:
            with open(self._log_path, encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        except OSError as exc:
            self._set_text(f"Erreur de lecture du journal : {exc}")
            return

        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        for line in lines:
            tag = self._classify_line(line, min_level)
            if tag is not None:
                self._text.insert("end", line, tag)
        self._text.configure(state="disabled")
        self._text.see("end")

    def _classify_line(self, line: str, min_level: int) -> Optional[str]:
        """Return tag name for this log line, or None to skip."""
        for level_name in ("CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"):
            if f"[{level_name}" in line:
                level_num = getattr(logging, level_name, 0)
                if level_num < min_level:
                    return None
                return level_name
        return "DEBUG"  # unrecognised lines shown as DEBUG

    def _set_text(self, msg: str) -> None:
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.insert("end", msg)
        self._text.configure(state="disabled")

    def _clear_log(self) -> None:
        try:
            with open(self._log_path, "w", encoding="utf-8"):
                pass
        except OSError:
            pass
        self._load_log()

    # ------------------------------------------------------------------
    # Auto-refresh
    # ------------------------------------------------------------------

    def _schedule_refresh(self) -> None:
        self._after_id = self.after(self._REFRESH_MS, self._auto_refresh)

    def _auto_refresh(self) -> None:
        if self.winfo_exists():
            self._load_log()
            self._schedule_refresh()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _on_close(self) -> None:
        if self._after_id:
            self.after_cancel(self._after_id)
        self.destroy()

    def _center(self) -> None:
        self.update_idletasks()
        pw = self.master.winfo_width()
        ph = self.master.winfo_height()
        px = self.master.winfo_x()
        py = self.master.winfo_y()
        w = self.winfo_reqwidth() or 900
        h = self.winfo_reqheight() or 500
        x = px + (pw - w) // 2
        y = py + (ph - h) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
