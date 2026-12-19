"""Shared CPython Tkinter refresh and image-preview helpers (not used on Pico 2)."""

import logging
import threading
import tkinter as tk
from typing import Callable

from PIL import Image, ImageTk

from core.models import ArrivalBoard

logger = logging.getLogger(__name__)


class TkRefreshRunner:
    """Runs periodic background fetches and safely delivers results to a Tk window."""

    def __init__(self, root: tk.Tk, on_board: Callable[[ArrivalBoard], None]) -> None:
        self._root = root
        self._on_board = on_board
        self._in_flight = False
        self._stopped = False
        self._timer_id: str | None = None

    def start(self, fetch_board: Callable[[], ArrivalBoard], refresh_seconds: int) -> None:
        """Fetch immediately in a daemon thread, then repeat every refresh_seconds."""
        self._stopped = False
        self._tick(fetch_board, refresh_seconds)

    def _tick(self, fetch_board: Callable[[], ArrivalBoard], refresh_seconds: int) -> None:
        if self._stopped:
            return
        if not self._in_flight:
            self._in_flight = True
            worker = threading.Thread(
                target=self._background_fetch,
                args=(fetch_board,),
                daemon=True,
            )
            worker.start()
        try:
            self._timer_id = self._root.after(
                refresh_seconds * 1000,
                lambda: self._tick(fetch_board, refresh_seconds),
            )
        except tk.TclError:
            self._stopped = True

    def _background_fetch(self, fetch_board: Callable[[], ArrivalBoard]) -> None:
        try:
            board = fetch_board()
        except Exception:
            logger.exception("Background bus arrival refresh failed.")
            return
        finally:
            self._in_flight = False

        if self._stopped:
            return
        try:
            self._root.after(0, lambda: self._deliver(board))
        except (tk.TclError, RuntimeError):
            self._stopped = True

    def _deliver(self, board: ArrivalBoard) -> None:
        if not self._stopped:
            self._on_board(board)

    def stop(self) -> None:
        """Cancel any scheduled refresh timer and ignore in-flight results."""
        self._stopped = True
        if self._timer_id is not None:
            try:
                self._root.after_cancel(self._timer_id)
            except tk.TclError:
                pass
            self._timer_id = None


class TkImagePreviewWindow:
    """Reusable fixed-size Tkinter window for previewing 1-bit e-Paper images."""

    def __init__(self, width: int, height: int, title: str) -> None:
        self._width = width
        self._height = height
        self._title = title
        self._root: tk.Tk | None = None
        self._label: tk.Label | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self._refresher: TkRefreshRunner | None = None

    def update(self, image: Image.Image) -> None:
        """Display a Pillow image inside the preview window if it is open."""
        if self._root is None or self._label is None:
            return
        self._photo = ImageTk.PhotoImage(image.convert("RGB"))
        self._label.config(image=self._photo)

    def run(
        self,
        fetch_board: Callable[[], ArrivalBoard],
        on_board: Callable[[ArrivalBoard], None],
        refresh_seconds: int,
        once: bool,
    ) -> bool:
        """Open the preview window and run its loop; return False if Tk is unavailable."""
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            logger.warning("Preview window unavailable (%s); saving PNG only.", exc)
            return False

        root.title(self._title)
        root.geometry(f"{self._width}x{self._height}")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _e: self.close())

        label = tk.Label(root, borderwidth=0, highlightthickness=0)
        label.pack(fill=tk.BOTH, expand=True)
        self._root = root
        self._label = label

        if once:
            on_board(fetch_board())
            root.mainloop()
            return True

        self._refresher = TkRefreshRunner(root, on_board)
        self._refresher.start(fetch_board, refresh_seconds)
        root.mainloop()
        return True

    def close(self) -> None:
        """Cancel pending refreshes and destroy the preview window cleanly."""
        if self._refresher is not None:
            self._refresher.stop()
            self._refresher = None
        if self._root is not None:
            try:
                self._root.destroy()
            except tk.TclError:
                pass
            self._root = None
            self._label = None
            self._photo = None
