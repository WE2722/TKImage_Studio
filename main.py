"""
main.py — Entry point for TkImage Studio.
Creates the MainWindow and starts the Tkinter event loop.
"""

import logging
import logging.handlers
import os
import sys

# Ensure the project root is on sys.path so that `src.*` imports work when
# the script is launched from any working directory.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)


def _setup_logging() -> None:
    """Configure a rotating file handler plus a console handler."""
    from src.utils.constants import LOG_PATH, MAX_LOG_BYTES
    from src.utils.helpers import get_project_root

    log_path = os.path.join(get_project_root(), LOG_PATH)
    os.makedirs(os.path.dirname(log_path), exist_ok=True)

    fmt = logging.Formatter(
        "%(asctime)s  %(levelname)-8s  %(name)-30s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.handlers.RotatingFileHandler(
        log_path,
        maxBytes=MAX_LOG_BYTES,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(
        logging.Formatter("%(levelname)-8s %(name)s: %(message)s")
    )

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(file_handler)
    root.addHandler(console_handler)


from src.ui.main_window import MainWindow


def main() -> None:
    """Application entry point."""
    _setup_logging()
    app = MainWindow()
    app.mainloop()


if __name__ == "__main__":
    main()
