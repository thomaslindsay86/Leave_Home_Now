"""HDMI colour display implemented with Python's built-in tkinter library."""

import threading
import tkinter as tk
from typing import Callable

from config import (
    HDMI_WINDOW_HEIGHT,
    HDMI_WINDOW_WIDTH,
    MAX_BUSES_TO_DISPLAY,
)
from core.compat import Timestamp
from core.models import ArrivalBoard
from views.base import DisplayView, FormattedRow, format_arrival_row

BG_DARK = "#0F172A"
BG_PANEL = "#1E293B"
BG_ALT_ROW = "#162032"
BORDER_COLOR = "#334155"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
TEXT_SOON = "#38BDF8"
LIVE_BG = "#15803D"
EST_BG = "#B45309"

OPERATOR_STYLE: dict[str, tuple[str, str]] = {
    "KMB": ("#DC2626", "#FFFFFF"),
    "CTB": ("#F59E0B", "#0F172A"),
    "GMB": ("#16A34A", "#FFFFFF"),
}


class HDMIView(DisplayView):
    """High-contrast colour departure board for an HDMI monitor or TV."""

    def __init__(
        self,
        width: int = HDMI_WINDOW_WIDTH,
        height: int = HDMI_WINDOW_HEIGHT,
        fullscreen: bool = False,
        once: bool = False,
    ) -> None:
        self._width = width
        self._height = height
        self._fullscreen = fullscreen
        self._once = once
        self._root: tk.Tk | None = None
        self._clock_label: tk.Label | None = None
        self._updated_label: tk.Label | None = None
        self._footer_label: tk.Label | None = None
        self._row_widgets: list[dict[str, tk.Label]] = []
        self._fetch_in_flight = False
        self._closed = False

    def _ensure_window(self) -> tk.Tk:
        if self._root is not None:
            return self._root

        root = tk.Tk()
        root.title("Leave Home Now — HK Island Buses")
        root.geometry(f"{self._width}x{self._height}")
        root.configure(bg=BG_DARK)
        root.minsize(960, 560)
        if self._fullscreen:
            root.attributes("-fullscreen", True)

        root.bind("<F11>", self._toggle_fullscreen)
        root.bind("<Escape>", self._exit_fullscreen)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self._build_layout(root)
        self._root = root
        return root

    def _build_layout(self, root: tk.Tk) -> None:
        self._build_header(root)
        self._build_table_headers(root)
        self._build_rows(root)
        self._build_footer(root)

    def _build_header(self, root: tk.Tk) -> None:
        header = tk.Frame(root, bg="#020617", padx=28, pady=16)
        header.pack(fill=tk.X)

        tk.Label(
            header,
            text="HK ISLAND BUSES",
            font=("Segoe UI", 28, "bold"),
            fg=TEXT_PRIMARY,
            bg="#020617",
        ).pack(side=tk.LEFT)

        right = tk.Frame(header, bg="#020617")
        right.pack(side=tk.RIGHT)

        self._clock_label = tk.Label(
            right,
            text="--:--:-- HKT",
            font=("Segoe UI", 24, "bold"),
            fg=TEXT_SOON,
            bg="#020617",
        )
        self._clock_label.pack(anchor="e")

        self._updated_label = tk.Label(
            right,
            text="Updated --:--",
            font=("Segoe UI", 12),
            fg=TEXT_MUTED,
            bg="#020617",
        )
        self._updated_label.pack(anchor="e")

    def _build_table_headers(self, root: tk.Tk) -> None:
        col_bar = tk.Frame(root, bg=BG_DARK, padx=28, pady=10)
        col_bar.pack(fill=tk.X)
        columns = [
            ("ROUTE", 2, "w"),
            ("BOARDING STOP", 3, "w"),
            ("DEPARTS", 2, "w"),
            ("CAUSEWAY BAY", 2, "center"),
            ("PACIFIC PLACE 3", 2, "center"),
            ("STATUS", 1, "center"),
        ]
        for col_idx, (title, weight, anchor) in enumerate(columns):
            col_bar.grid_columnconfigure(col_idx, weight=weight, uniform="bus_cols")
            tk.Label(
                col_bar,
                text=title,
                font=("Segoe UI", 13, "bold"),
                fg=TEXT_MUTED,
                bg=BG_DARK,
                anchor=anchor,
            ).grid(row=0, column=col_idx, sticky="ew", padx=6)

    def _build_rows(self, root: tk.Tk) -> None:
        container = tk.Frame(root, bg=BG_DARK, padx=24)
        container.pack(fill=tk.BOTH, expand=True)

        self._row_widgets.clear()
        for row_idx in range(MAX_BUSES_TO_DISPLAY):
            row_bg = BG_PANEL if row_idx % 2 == 0 else BG_ALT_ROW
            card = tk.Frame(
                container,
                bg=row_bg,
                highlightbackground=BORDER_COLOR,
                highlightthickness=1,
                padx=8,
                pady=10,
            )
            card.pack(fill=tk.BOTH, expand=True, pady=5)
            for col_idx, weight in enumerate((2, 3, 2, 2, 2, 1)):
                card.grid_columnconfigure(col_idx, weight=weight, uniform="bus_cols")

            badge_frame = tk.Frame(card, bg=row_bg)
            badge_frame.grid(row=0, column=0, sticky="w", padx=6)
            route_lbl = tk.Label(
                badge_frame,
                text="",
                font=("Segoe UI", 24, "bold"),
                width=5,
                pady=4,
            )
            route_lbl.pack(side=tk.LEFT)
            op_lbl = tk.Label(
                badge_frame,
                text="",
                font=("Segoe UI", 12, "bold"),
                fg=TEXT_MUTED,
                bg=row_bg,
                padx=8,
            )
            op_lbl.pack(side=tk.LEFT)

            stop_lbl = tk.Label(
                card,
                text="",
                font=("Segoe UI", 18, "bold"),
                fg=TEXT_PRIMARY,
                bg=row_bg,
                anchor="w",
            )
            stop_lbl.grid(row=0, column=1, sticky="ew", padx=6)

            dep_frame = tk.Frame(card, bg=row_bg)
            dep_frame.grid(row=0, column=2, sticky="w", padx=6)
            countdown_lbl = tk.Label(
                dep_frame,
                text="",
                font=("Segoe UI", 24, "bold"),
                fg=TEXT_PRIMARY,
                bg=row_bg,
            )
            countdown_lbl.pack(side=tk.LEFT)
            dep_clock_lbl = tk.Label(
                dep_frame,
                text="",
                font=("Segoe UI", 14),
                fg=TEXT_MUTED,
                bg=row_bg,
                padx=8,
            )
            dep_clock_lbl.pack(side=tk.LEFT)

            cwb_lbl = tk.Label(
                card,
                text="",
                font=("Segoe UI", 21, "bold"),
                fg=TEXT_PRIMARY,
                bg=row_bg,
                anchor="center",
            )
            cwb_lbl.grid(row=0, column=3, sticky="ew", padx=6)

            pp3_lbl = tk.Label(
                card,
                text="",
                font=("Segoe UI", 21, "bold"),
                fg=TEXT_PRIMARY,
                bg=row_bg,
                anchor="center",
            )
            pp3_lbl.grid(row=0, column=4, sticky="ew", padx=6)

            status_lbl = tk.Label(
                card,
                text="",
                font=("Segoe UI", 13, "bold"),
                fg=TEXT_PRIMARY,
                bg=row_bg,
                width=8,
                pady=5,
            )
            status_lbl.grid(row=0, column=5, padx=6)

            self._row_widgets.append(
                {
                    "route": route_lbl,
                    "operator": op_lbl,
                    "stop": stop_lbl,
                    "countdown": countdown_lbl,
                    "dep_clock": dep_clock_lbl,
                    "cwb": cwb_lbl,
                    "pp3": pp3_lbl,
                    "status": status_lbl,
                    "row_bg": row_bg,  # type: ignore[dict-item]
                }
            )

    def _build_footer(self, root: tk.Tk) -> None:
        footer = tk.Frame(root, bg="#020617", padx=28, pady=10)
        footer.pack(fill=tk.X)
        self._footer_label = tk.Label(
            footer,
            text="F11: Fullscreen  |  Esc: Windowed  |  ● LIVE = GPS   ○ EST = Estimated",
            font=("Segoe UI", 12),
            fg=TEXT_MUTED,
            bg="#020617",
            anchor="w",
        )
        self._footer_label.pack(fill=tk.X)

    def render(self, board: ArrivalBoard) -> None:
        """Render the ArrivalBoard onto the Tkinter window."""
        self._ensure_window()
        if self._updated_label is not None:
            self._updated_label.config(
                text=f"Updated {board.generated_at.format_hms()}"
            )

        rows = [format_arrival_row(item) for item in board.arrivals[:MAX_BUSES_TO_DISPLAY]]
        for idx, widgets in enumerate(self._row_widgets):
            if idx < len(rows):
                self._apply_row(widgets, rows[idx])
            else:
                self._clear_row(widgets)

        if self._footer_label is not None:
            if board.warnings:
                self._footer_label.config(
                    text="Notice: " + " | ".join(board.warnings[:2]),
                    fg="#FBBF24",
                )
            else:
                self._footer_label.config(
                    text="F11: Fullscreen  |  Esc: Windowed  |  ● LIVE = GPS   ○ EST = Estimated",
                    fg=TEXT_MUTED,
                )

    def _apply_row(self, widgets: dict[str, tk.Label], row: FormattedRow) -> None:
        badge_bg, badge_fg = OPERATOR_STYLE.get(row.operator, ("#475569", TEXT_PRIMARY))
        widgets["route"].config(text=row.route, bg=badge_bg, fg=badge_fg)
        widgets["operator"].config(text=row.operator)
        widgets["stop"].config(text=row.stop_label)
        widgets["countdown"].config(
            text=row.countdown,
            fg=TEXT_SOON if row.is_soon else TEXT_PRIMARY,
        )
        widgets["dep_clock"].config(text=row.departure_clock)
        widgets["cwb"].config(text=row.cwb_clock)
        widgets["pp3"].config(text=row.pp3_clock)
        widgets["status"].config(
            text=f"● {row.status_label}" if row.is_live else f"○ {row.status_label}",
            bg=LIVE_BG if row.is_live else EST_BG,
            fg=TEXT_PRIMARY,
        )

    def _clear_row(self, widgets: dict[str, tk.Label]) -> None:
        row_bg = str(widgets["row_bg"])
        for key in ("route", "operator", "stop", "countdown", "dep_clock", "cwb", "pp3", "status"):
            widgets[key].config(text="", bg=row_bg)

    def run(
        self,
        fetch_board: Callable[[], ArrivalBoard],
        refresh_seconds: int,
    ) -> None:
        """Start the Tkinter event loop with periodic background data fetches."""
        root = self._ensure_window()
        self._tick_clock()
        if self._once:
            board = fetch_board()
            self.render(board)
            root.update_idletasks()
            root.after(1500, self.close)
            root.mainloop()
            return

        self._schedule_refresh(fetch_board, refresh_seconds)
        root.mainloop()

    def _tick_clock(self) -> None:
        if self._closed or self._root is None:
            return
        if self._clock_label is not None:
            self._clock_label.config(text=f"{Timestamp.now_hk().format_hms()} HKT")
        self._root.after(1000, self._tick_clock)

    def _schedule_refresh(
        self,
        fetch_board: Callable[[], ArrivalBoard],
        refresh_seconds: int,
    ) -> None:
        if self._closed or self._root is None:
            return
        if not self._fetch_in_flight:
            self._fetch_in_flight = True
            worker = threading.Thread(
                target=self._background_fetch,
                args=(fetch_board,),
                daemon=True,
            )
            worker.start()
        self._root.after(
            refresh_seconds * 1000,
            lambda: self._schedule_refresh(fetch_board, refresh_seconds),
        )

    def _background_fetch(self, fetch_board: Callable[[], ArrivalBoard]) -> None:
        try:
            board = fetch_board()
        finally:
            self._fetch_in_flight = False
        if not self._closed and self._root is not None:
            self._root.after(0, lambda: self.render(board))

    def _toggle_fullscreen(self, _event: tk.Event) -> None:  # type: ignore[type-arg]
        if self._root is None:
            return
        self._fullscreen = not self._fullscreen
        self._root.attributes("-fullscreen", self._fullscreen)

    def _exit_fullscreen(self, _event: tk.Event) -> None:  # type: ignore[type-arg]
        if self._root is None:
            return
        self._fullscreen = False
        self._root.attributes("-fullscreen", False)

    def close(self) -> None:
        """Destroy the Tkinter window cleanly."""
        self._closed = True
        if self._root is not None:
            try:
                self._root.destroy()
            except tk.TclError:
                pass
            self._root = None
