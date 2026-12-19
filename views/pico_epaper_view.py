"""Framebuffer-based 800x480 B&W e-Paper view for Pico 2 (and desktop preview).

Uses shared_ui_lib's MONO_HMSB MonoBufferDisplayAdapter (fixing the previous
framebuf MONO_HLSB mismatch on real Pico 2 hardware), FONT_5X7, and SSD16xxAdapter.
"""

import time

from shared_ui_lib.assets.font_5x7 import FONT_5X7
from shared_ui_lib.core.palette import BG, FG
from shared_ui_lib.drivers.base import MonoBufferDisplayAdapter

from config import (
    EPAPER_HEIGHT,
    EPAPER_WIDTH,
    MAX_BUSES_TO_DISPLAY,
    PICO_PIN_BUSY,
    PICO_PIN_CS,
    PICO_PIN_DC,
    PICO_PIN_MOSI,
    PICO_PIN_RST,
    PICO_PIN_SCK,
    PICO_SPI_BAUDRATE,
    PICO_SPI_ID,
    PICO_PREVIEW_PATH,
)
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

BLACK = 0
WHITE = 1
_LOG_NAME = "views.pico_epaper_view"


def _compact_stop_label(label: str) -> str:
    """Shorten long stop labels so scale=2 bitmap text fits cleanly before DEPARTS."""
    if len(label) <= 14:
        return label
    return label.replace("Ho Man Tin", "HMT").replace("Estate", "Est.")[:14]


def _draw_centered_text(display, center_x: int, center_y: int, text: str, color, scale: int) -> None:
    w = FONT_5X7.measure(text, scale=scale)
    h = FONT_5X7.line_height(scale=scale)
    display.draw_text(text, center_x - w // 2, center_y - h // 2, font=FONT_5X7, color=color, scale=scale)


def _draw_left_text(display, x: int, center_y: int, text: str, color, scale: int) -> None:
    h = FONT_5X7.line_height(scale=scale)
    display.draw_text(text, x, center_y - h // 2, font=FONT_5X7, color=color, scale=scale)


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

        fb_backend = None
        if IS_MICROPYTHON:
            from shared_ui_lib.drivers.mpy_framebuf import make_mpy_mono_fb

            fb_backend = make_mpy_mono_fb

        if driver is not None and hasattr(driver, "clear") and hasattr(driver, "show"):
            self._display = driver
        else:
            # Allocate one reusable 48 KB buffer to avoid heap fragmentation on Pico 2.
            self._display = MonoBufferDisplayAdapter(width, height, fb_backend=fb_backend)

        self._preview_window = None

    def render_buffer(self, board: ArrivalBoard) -> bytearray:
        """Render the ArrivalBoard into the reusable 48,000-byte MONO_HMSB buffer."""
        display = self._display
        display.clear(BG)

        self._draw_header(display, board)
        self._draw_column_headers(display)

        rows = [format_arrival_row(item) for item in board.arrivals[:MAX_BUSES_TO_DISPLAY]]
        if not rows:
            _draw_centered_text(display, self._width // 2, 260, "No upcoming buses", FG, 3)
        else:
            for idx, row in enumerate(rows):
                self._draw_row(
                    display, EPAPER_ROW_TOP + idx * EPAPER_ROW_HEIGHT, EPAPER_ROW_HEIGHT, row
                )

        self._draw_footer(display, board)
        return display.buffer

    def _draw_header(self, display, board: ArrivalBoard) -> None:
        display.draw_rect(0, 0, self._width, EPAPER_HEADER_H, color=FG, fill=True)
        mid_y = EPAPER_HEADER_H // 2
        _draw_left_text(display, COL_ROUTE_X, mid_y, "HK ISLAND BUSES", BG, 3)
        clock_text = "%s HKT" % board.generated_at.format_hm()
        clock_w = FONT_5X7.measure(clock_text, scale=3)
        _draw_left_text(display, self._width - clock_w - COL_ROUTE_X, mid_y, clock_text, BG, 3)

    def _draw_column_headers(self, display) -> None:
        _draw_left_text(display, COL_ROUTE_X, EPAPER_COL_HEADER_Y, "ROUTE", FG, 2)
        _draw_left_text(display, COL_STOP_X, EPAPER_COL_HEADER_Y, "BOARDING", FG, 2)
        _draw_left_text(display, 336, EPAPER_COL_HEADER_Y, "DEPARTS", FG, 2)
        _draw_centered_text(display, COL_CWB_CENTER_X, EPAPER_COL_HEADER_Y, "CWB", FG, 2)
        _draw_centered_text(display, COL_PP3_CENTER_X, EPAPER_COL_HEADER_Y, "PP3", FG, 2)
        _draw_centered_text(display, COL_DATA_CENTER_X, EPAPER_COL_HEADER_Y, "DATA", FG, 2)
        display.draw_rect(0, EPAPER_HEADER_LINE_Y, self._width, 2, color=FG, fill=True)

    def _draw_row(self, display, y_top: int, height: int, row: FormattedRow) -> None:
        center_y = y_top + height // 2

        display.draw_rect(12, y_top + 7, 106, height - 14, color=FG, fill=True)
        _draw_centered_text(display, 65, y_top + 23, row.route, BG, 3)
        _draw_centered_text(display, 65, y_top + 43, row.operator, BG, 1)

        _draw_left_text(
            display, COL_STOP_X, center_y, _compact_stop_label(row.stop_label), FG, 2
        )

        _draw_left_text(display, 336, y_top + 22, row.countdown, FG, 3)
        _draw_left_text(display, 336, y_top + 45, "Dep %s" % row.departure_clock, FG, 1)

        _draw_centered_text(display, COL_CWB_CENTER_X, center_y, row.cwb_clock, FG, 3)
        _draw_centered_text(display, COL_PP3_CENTER_X, center_y, row.pp3_clock, FG, 3)

        if row.is_live:
            display.draw_rect(698, y_top + 13, 84, height - 26, color=FG, fill=True)
            _draw_centered_text(display, COL_DATA_CENTER_X, center_y, "LIVE", BG, 2)
        else:
            display.draw_rect(698, y_top + 13, 84, height - 26, color=FG, fill=False, thickness=2)
            _draw_centered_text(display, COL_DATA_CENTER_X, center_y, "EST", FG, 2)

        display.draw_rect(12, y_top + height - 1, self._width - 24, 1, color=FG, fill=True)

    def _draw_footer(self, display, board: ArrivalBoard) -> None:
        display.draw_rect(0, EPAPER_FOOTER_LINE_Y, self._width, 2, color=FG, fill=True)
        _draw_left_text(
            display,
            COL_ROUTE_X,
            EPAPER_FOOTER_Y,
            format_epaper_footer(board, max_len=62),
            FG,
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

    def _ensure_hardware_driver(self):
        if self._driver is not None:
            return self._driver

        from machine import Pin, SPI
        from shared_ui_lib.drivers.epd_ssd16xx import SSD16xxAdapter
        from shared_ui_lib.drivers.mpy_framebuf import MpySpiBus, make_mpy_mono_fb
        from shared_ui_lib.drivers.profiles import get_display_profile

        spi = SPI(
            PICO_SPI_ID,
            baudrate=PICO_SPI_BAUDRATE,
            polarity=0,
            phase=0,
            sck=Pin(PICO_PIN_SCK),
            mosi=Pin(PICO_PIN_MOSI),
        )
        bus = MpySpiBus(
            spi=spi,
            cs=Pin(PICO_PIN_CS, Pin.OUT, value=1),
            dc=Pin(PICO_PIN_DC, Pin.OUT, value=0),
            rst=Pin(PICO_PIN_RST, Pin.OUT, value=1),
            busy=Pin(PICO_PIN_BUSY, Pin.IN),
        )
        profile = get_display_profile("4in26")
        self._driver = SSD16xxAdapter(bus, profile, auto_sleep=True, fb_backend=make_mpy_mono_fb)
        return self._driver

    def _push_to_hardware(self, buffer: bytearray) -> None:
        driver = self._ensure_hardware_driver()
        if hasattr(driver, "show"):
            if driver is not self._display:
                driver.buffer[:] = buffer
            driver.show()
            return
        driver.init()
        driver.display(buffer)
        driver.sleep()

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
