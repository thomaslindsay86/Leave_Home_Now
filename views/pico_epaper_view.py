"""Framebuffer-based 800x480 B&W e-Paper view for Pico 2 (and desktop preview)."""

import time

from config import EPAPER_HEIGHT, EPAPER_WIDTH, MAX_BUSES_TO_DISPLAY, PICO_PREVIEW_PATH
from core.compat import IS_MICROPYTHON, collect_garbage, log_info, log_warning
from core.models import ArrivalBoard
from views.base import (
    COL_CWB_CENTER_X,
    COL_DATA_CENTER_X,
    COL_PP3_CENTER_X,
    COL_ROUTE_X,
    COL_STOP_X,
    EPAPER_COL_HEADER_Y,
    EPAPER_FOOTER_LINE_Y,
    EPAPER_FOOTER_Y,
    EPAPER_HEADER_H,
    EPAPER_HEADER_LINE_Y,
    EPAPER_ROW_HEIGHT,
    EPAPER_ROW_TOP,
    DisplayView,
    FormattedRow,
    format_arrival_row,
    format_epaper_footer,
)
from views.bitmap_font import draw_text, text_height, text_width

BLACK = 0
WHITE = 1
_LOG_NAME = "views.pico_epaper_view"


class MonoCanvas:
    """1-bit MONO_HLSB canvas backed by MicroPython framebuf or pure Python bytes."""

    def __init__(self, width: int = EPAPER_WIDTH, height: int = EPAPER_HEIGHT) -> None:
        self.width = width
        self.height = height
        self._row_bytes = (width + 7) // 8
        self.buffer = bytearray(self._row_bytes * height)
        self._fb = None
        if IS_MICROPYTHON:
            import framebuf

            self._fb = framebuf.FrameBuffer(
                self.buffer, width, height, framebuf.MONO_HLSB
            )

    def fill(self, color: int) -> None:
        """Fill the entire canvas with BLACK (0) or WHITE (1)."""
        if self._fb is not None:
            self._fb.fill(color)
            return
        fill_byte = 0xFF if color else 0x00
        for idx in range(len(self.buffer)):
            self.buffer[idx] = fill_byte

    def fill_rect(self, x: int, y: int, w: int, h: int, color: int) -> None:
        """Draw a filled rectangle clipped to canvas boundaries."""
        if self._fb is not None:
            self._fb.fill_rect(x, y, w, h, color)
            return
        x0 = max(0, int(x))
        y0 = max(0, int(y))
        x1 = min(self.width, int(x) + int(w))
        y1 = min(self.height, int(y) + int(h))
        if x0 >= x1 or y0 >= y1:
            return
        buf = self.buffer
        row_bytes = self._row_bytes
        for py in range(y0, y1):
            row_offset = py * row_bytes
            for px in range(x0, x1):
                byte_idx = row_offset + (px >> 3)
                mask = 0x80 >> (px & 7)
                if color:
                    buf[byte_idx] |= mask
                else:
                    buf[byte_idx] &= ~mask

    def rect(self, x: int, y: int, w: int, h: int, color: int, thickness: int = 1) -> None:
        """Draw a rectangle outline."""
        self.fill_rect(x, y, w, thickness, color)
        self.fill_rect(x, y + h - thickness, w, thickness, color)
        self.fill_rect(x, y, thickness, h, color)
        self.fill_rect(x + w - thickness, y, thickness, h, color)

    def hline(self, x: int, y: int, w: int, color: int, thickness: int = 1) -> None:
        """Draw a horizontal line."""
        self.fill_rect(x, y, w, thickness, color)


def _compact_stop_label(label: str) -> str:
    """Shorten long stop labels so scale=2 bitmap text fits cleanly before DEPARTS."""
    if len(label) <= 14:
        return label
    return label.replace("Ho Man Tin", "HMT").replace("Estate", "Est.")[:14]


def _draw_centered_text(
    canvas: MonoCanvas,
    center_x: int,
    center_y: int,
    text: str,
    color: int,
    scale: int,
) -> None:
    w = text_width(text, scale)
    h = text_height(scale)
    draw_text(canvas, center_x - w // 2, center_y - h // 2, text, color, scale)


def _draw_left_text(
    canvas: MonoCanvas,
    x: int,
    center_y: int,
    text: str,
    color: int,
    scale: int,
) -> None:
    h = text_height(scale)
    draw_text(canvas, x, center_y - h // 2, text, color, scale)


class PicoEPaperView(DisplayView):
    """800x480 1-bit monochrome view running on Pico 2 SPI or CPython preview."""

    def __init__(
        self,
        width: int = EPAPER_WIDTH,
        height: int = EPAPER_HEIGHT,
        preview_only: bool = False,
        show_window: bool = False,
        preview_path: str = PICO_PREVIEW_PATH,
        once: bool = False,
        driver=None,
    ) -> None:
        self._width = width
        self._height = height
        self._preview_only = preview_only
        self._show_window = show_window
        self._preview_path = str(preview_path)
        self._once = once
        self._driver = driver
        # Allocate one reusable 48 KB buffer to avoid heap fragmentation on Pico 2.
        self._canvas = MonoCanvas(width, height)
        self._preview_window = None

    def render_buffer(self, board: ArrivalBoard) -> bytearray:
        """Render the ArrivalBoard into the reusable 48,000-byte MONO_HLSB buffer."""
        canvas = self._canvas
        canvas.fill(WHITE)

        self._draw_header(canvas, board)
        self._draw_column_headers(canvas)

        rows = [format_arrival_row(item) for item in board.arrivals[:MAX_BUSES_TO_DISPLAY]]
        if not rows:
            _draw_centered_text(
                canvas,
                self._width // 2,
                260,
                "No upcoming buses",
                BLACK,
                3,
            )
        else:
            for idx, row in enumerate(rows):
                self._draw_row(
                    canvas, EPAPER_ROW_TOP + idx * EPAPER_ROW_HEIGHT, EPAPER_ROW_HEIGHT, row
                )

        self._draw_footer(canvas, board)
        return canvas.buffer

    def _draw_header(self, canvas: MonoCanvas, board: ArrivalBoard) -> None:
        canvas.fill_rect(0, 0, self._width, EPAPER_HEADER_H, BLACK)
        mid_y = EPAPER_HEADER_H // 2
        _draw_left_text(canvas, COL_ROUTE_X, mid_y, "HK ISLAND BUSES", WHITE, 3)
        clock_text = "%s HKT" % board.generated_at.format_hm()
        clock_w = text_width(clock_text, 3)
        _draw_left_text(canvas, self._width - clock_w - COL_ROUTE_X, mid_y, clock_text, WHITE, 3)

    def _draw_column_headers(self, canvas: MonoCanvas) -> None:
        _draw_left_text(canvas, COL_ROUTE_X, EPAPER_COL_HEADER_Y, "ROUTE", BLACK, 2)
        _draw_left_text(canvas, COL_STOP_X, EPAPER_COL_HEADER_Y, "BOARDING", BLACK, 2)
        _draw_left_text(canvas, 336, EPAPER_COL_HEADER_Y, "DEPARTS", BLACK, 2)
        _draw_centered_text(canvas, COL_CWB_CENTER_X, EPAPER_COL_HEADER_Y, "CWB", BLACK, 2)
        _draw_centered_text(canvas, COL_PP3_CENTER_X, EPAPER_COL_HEADER_Y, "PP3", BLACK, 2)
        _draw_centered_text(canvas, COL_DATA_CENTER_X, EPAPER_COL_HEADER_Y, "DATA", BLACK, 2)
        canvas.hline(0, EPAPER_HEADER_LINE_Y, self._width, BLACK, thickness=2)

    def _draw_row(
        self,
        canvas: MonoCanvas,
        y_top: int,
        height: int,
        row: FormattedRow,
    ) -> None:
        center_y = y_top + height // 2

        canvas.fill_rect(12, y_top + 7, 106, height - 14, BLACK)
        _draw_centered_text(canvas, 65, y_top + 23, row.route, WHITE, 3)
        _draw_centered_text(canvas, 65, y_top + 43, row.operator, WHITE, 1)

        _draw_left_text(
            canvas, COL_STOP_X, center_y, _compact_stop_label(row.stop_label), BLACK, 2
        )

        _draw_left_text(canvas, 336, y_top + 22, row.countdown, BLACK, 3)
        _draw_left_text(canvas, 336, y_top + 45, "Dep %s" % row.departure_clock, BLACK, 1)

        _draw_centered_text(canvas, COL_CWB_CENTER_X, center_y, row.cwb_clock, BLACK, 3)
        _draw_centered_text(canvas, COL_PP3_CENTER_X, center_y, row.pp3_clock, BLACK, 3)

        if row.is_live:
            canvas.fill_rect(698, y_top + 13, 84, height - 26, BLACK)
            _draw_centered_text(canvas, COL_DATA_CENTER_X, center_y, "LIVE", WHITE, 2)
        else:
            canvas.rect(698, y_top + 13, 84, height - 26, BLACK, thickness=2)
            _draw_centered_text(canvas, COL_DATA_CENTER_X, center_y, "EST", BLACK, 2)

        canvas.hline(12, y_top + height - 1, self._width - 24, BLACK, thickness=1)

    def _draw_footer(self, canvas: MonoCanvas, board: ArrivalBoard) -> None:
        canvas.hline(0, EPAPER_FOOTER_LINE_Y, self._width, BLACK, thickness=2)
        _draw_left_text(
            canvas,
            COL_ROUTE_X,
            EPAPER_FOOTER_Y,
            format_epaper_footer(board, max_len=62),
            BLACK,
            2,
        )

    def render(self, board: ArrivalBoard) -> None:
        """Push the 800x480 buffer to Pico 2 SPI hardware or desktop preview PNG."""
        buffer = self.render_buffer(board)
        if IS_MICROPYTHON and not self._preview_only:
            self._push_to_hardware(buffer)
            collect_garbage()
            return
        self._save_desktop_preview(buffer)

    def _push_to_hardware(self, buffer: bytearray) -> None:
        if self._driver is None:
            from drivers.epd4in26_mpy import EPD4in26

            self._driver = EPD4in26()
        self._driver.init()
        self._driver.display(buffer)
        self._driver.sleep()

    def _save_desktop_preview(self, buffer: bytearray) -> None:
        if IS_MICROPYTHON:
            log_warning(_LOG_NAME, "Preview PNG saving is only available on CPython.")
            return
        from PIL import Image

        image = Image.frombytes("1", (self._width, self._height), bytes(buffer))
        image.save(self._preview_path)
        log_info(_LOG_NAME, "Saved Pico e-Paper preview to %s" % self._preview_path)
        if self._preview_window is not None:
            self._preview_window.update(image)

    def run(self, fetch_board, refresh_seconds: int) -> None:
        """Poll APIs and refresh the Pico e-Paper display or desktop preview window."""
        if not IS_MICROPYTHON and self._show_window:
            from views.tk_helpers import TkImagePreviewWindow

            self._preview_window = TkImagePreviewWindow(
                self._width,
                self._height,
                "Leave Home Now - Pico 2 e-Paper Preview (800x480 B&W)",
            )
            if self._preview_window.run(fetch_board, self.render, refresh_seconds, self._once):
                return
            self._preview_window = None
            self.render(fetch_board())
            return

        try:
            while True:
                self.render(fetch_board())
                if self._once:
                    break
                time.sleep(refresh_seconds)
        except KeyboardInterrupt:
            log_info(_LOG_NAME, "Stopping Pico e-Paper display loop.")

    def close(self) -> None:
        """Release preview window or hardware SPI resources."""
        if self._preview_window is not None:
            self._preview_window.close()
            self._preview_window = None
        if self._driver is not None and hasattr(self._driver, "close"):
            self._driver.close()
