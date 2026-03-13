"""
task_queue.py — Unified background-task system for TkImage Studio.

All heavy operations (image loading, model inference, batch export, …)
go through TaskQueue so the GUI never freezes.  All GUI callbacks are
dispatched via root.after() — no Tkinter widget is ever touched from
the worker thread.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import tkinter as tk
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional

logger = logging.getLogger(__name__)

# Priority constants
PRIORITY_NORMAL: int   = 10
PRIORITY_HIGH: int     = 5
PRIORITY_CRITICAL: int = 1


@dataclass(order=True)
class Task:
    """A unit of background work managed by TaskQueue."""

    # Ordering key (used by priority queue) — must be first for @dataclass(order=True)
    priority: int                                     = field(default=PRIORITY_NORMAL)

    task_id: str                                      = field(default_factory=lambda: str(uuid.uuid4()), compare=False)
    name: str                                         = field(default="Task", compare=False)
    fn: Callable[..., Any]                            = field(default=None, compare=False)  # type: ignore[assignment]
    args: tuple                                       = field(default_factory=tuple, compare=False)
    kwargs: dict                                      = field(default_factory=dict, compare=False)
    cancellable: bool                                 = field(default=True, compare=False)
    on_progress: Optional[Callable[[float, str], None]] = field(default=None, compare=False)
    on_complete: Optional[Callable[[Any], None]]      = field(default=None, compare=False)
    on_error: Optional[Callable[[Exception], None]]   = field(default=None, compare=False)
    status: Literal["pending", "running", "done", "cancelled", "error"] = field(
        default="pending", compare=False
    )


class TaskQueue:
    """Single persistent worker thread consuming a priority queue.

    All GUI callbacks are routed through ``root.after()`` so the main
    thread is never blocked and no widget is touched from the worker.
    """

    def __init__(self, root: tk.Tk) -> None:
        self._root = root
        self._queue: queue.PriorityQueue[Task] = queue.PriorityQueue()
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()
        self._current_task: Optional[Task] = None
        self._cancelled_ids: set[str] = set()
        self._thread = threading.Thread(
            target=self._worker_loop, daemon=True, name="TaskQueueWorker"
        )
        self._thread.start()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def submit(self, task: Task) -> str:
        """Enqueue *task* and return its task_id."""
        with self._lock:
            task.status = "pending"
            self._tasks[task.task_id] = task
        self._queue.put(task)
        logger.debug("TaskQueue: submitted %s [%s]", task.name, task.task_id[:8])
        return task.task_id

    def cancel(self, task_id: str) -> bool:
        """Cancel a pending or running task.  Returns True if found."""
        with self._lock:
            if task_id not in self._tasks:
                return False
            task = self._tasks[task_id]
            if not task.cancellable:
                return False
            self._cancelled_ids.add(task_id)
            task.status = "cancelled"
        logger.debug("TaskQueue: cancel requested for %s", task_id[:8])
        return True

    def cancel_all(self) -> None:
        """Cancel every pending and running task."""
        with self._lock:
            for task_id, task in self._tasks.items():
                if task.cancellable and task.status in ("pending", "running"):
                    self._cancelled_ids.add(task_id)
                    task.status = "cancelled"

    def get_status(self, task_id: str) -> Optional[Task]:
        """Return the Task object for *task_id*, or None."""
        with self._lock:
            return self._tasks.get(task_id)

    def pending_count(self) -> int:
        """Return the number of tasks currently pending."""
        with self._lock:
            return sum(
                1 for t in self._tasks.values() if t.status == "pending"
            )

    # ------------------------------------------------------------------
    # Worker thread — never touches Tkinter directly
    # ------------------------------------------------------------------

    def _is_cancelled(self, task_id: str) -> bool:
        with self._lock:
            return task_id in self._cancelled_ids

    def _worker_loop(self) -> None:
        """Runs forever in the background thread."""
        while True:
            try:
                task = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if self._is_cancelled(task.task_id):
                self._queue.task_done()
                continue

            with self._lock:
                task.status = "running"
                self._current_task = task

            try:
                def _progress(frac: float, msg: str = "", _t: Task = task) -> None:
                    """Thread-safe progress forwarder."""
                    if _t.on_progress and not self._is_cancelled(_t.task_id):
                        self._root.after(
                            0, lambda f=frac, m=msg: _t.on_progress(f, m)  # type: ignore[misc]
                        )

                result = task.fn(*task.args, **task.kwargs, _progress=_progress)

                if not self._is_cancelled(task.task_id):
                    with self._lock:
                        task.status = "done"
                    if task.on_complete:
                        self._root.after(0, lambda r=result, t=task: t.on_complete(r))  # type: ignore[misc]

            except Exception as exc:  # noqa: BLE001
                logger.exception("TaskQueue: error in task %s: %s", task.name, exc)
                with self._lock:
                    task.status = "error"
                if task.on_error:
                    self._root.after(0, lambda e=exc, t=task: t.on_error(e))  # type: ignore[misc]
            finally:
                with self._lock:
                    self._current_task = None
                self._queue.task_done()


class ProgressOverlay(tk.Frame):
    """Non-blocking overlay shown on ImageViewer during long operations.

    Displays task name, an animated progress bar, and a Cancel button.
    Automatically hides itself when no task is active.
    """

    _BAR_W = 320
    _BAR_H = 16

    def __init__(
        self,
        parent: tk.Widget,
        task_queue: TaskQueue,
        color_palette: dict,
    ) -> None:
        cp = color_palette
        super().__init__(parent, bg=cp.get("bg_dark", "#1e1e2e"), relief="solid", bd=1)
        self._tq = task_queue
        self._cp = cp
        self._current_task_id: Optional[str] = None
        self._build()
        self.place_forget()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        cp = self._cp
        bg = cp.get("bg_dark", "#1e1e2e")
        fg = cp.get("text_primary", "#cdd6f4")
        acc = cp.get("accent", "#7c6af7")
        self.configure(bg=bg, padx=12, pady=10)

        self._name_var = tk.StringVar(value="")
        self._msg_var  = tk.StringVar(value="")

        tk.Label(self, textvariable=self._name_var, bg=bg, fg=fg,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")

        # Progress bar (drawn on a Canvas)
        self._bar_canvas = tk.Canvas(
            self, width=self._BAR_W, height=self._BAR_H,
            bg=cp.get("bg_medium", "#2a2a3e"),
            highlightthickness=0,
        )
        self._bar_canvas.pack(pady=(6, 2))
        self._bar_fill = self._bar_canvas.create_rectangle(
            0, 0, 0, self._BAR_H, fill=acc, outline=""
        )

        tk.Label(self, textvariable=self._msg_var, bg=bg,
                 fg=cp.get("text_muted", "#6c7086"),
                 font=("Segoe UI", 9)).pack(anchor="w")

        self._cancel_btn = tk.Button(
            self, text="Annuler", bg=cp.get("error", "#f38ba8"),
            fg="#fff", relief="flat", padx=8, pady=2,
            command=self._on_cancel,
        )
        self._cancel_btn.pack(anchor="e", pady=(4, 0))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show(
        self,
        task_id: str,
        parent_widget: Optional[tk.Widget] = None,
    ) -> None:
        """Make overlay visible, centred on *parent_widget* if provided."""
        self._current_task_id = task_id
        task = self._tq.get_status(task_id)
        if task:
            self._name_var.set(task.name)
        self._msg_var.set("Initialisation…")
        self._set_fraction(0.0)
        if parent_widget:
            self._center_on(parent_widget)
        self.lift()

    def hide(self) -> None:
        """Hide the overlay."""
        self._current_task_id = None
        self.place_forget()

    def update_progress(self, task_name: str, fraction: float, message: str) -> None:
        """Update the visible progress (called from main thread via root.after)."""
        self._name_var.set(task_name)
        self._msg_var.set(message)
        self._set_fraction(max(0.0, min(1.0, fraction)))

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _set_fraction(self, frac: float) -> None:
        fill_w = int(frac * self._BAR_W)
        self._bar_canvas.coords(self._bar_fill, 0, 0, fill_w, self._BAR_H)

    def _on_cancel(self) -> None:
        if self._current_task_id:
            self._tq.cancel(self._current_task_id)
        self.hide()

    def _center_on(self, widget: tk.Widget) -> None:
        widget.update_idletasks()
        pw = widget.winfo_width()
        ph = widget.winfo_height()
        self.update_idletasks()
        ow = self.winfo_reqwidth() or (self._BAR_W + 30)
        oh = self.winfo_reqheight() or 100
        x = (pw - ow) // 2
        y = (ph - oh) // 2
        self.place(in_=widget, x=max(0, x), y=max(0, y))
