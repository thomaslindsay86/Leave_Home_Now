"""Waveshare 4.26-inch e-Paper HAT (800x480 B&W) renderer and SPI output."""

import logging
from pathlib import Path
import time
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFont

from config import (
    EPAPER_HEIGHT,
    EPAPER_PREVIEW_PATH,
    EPAPER_WIDTH,
    MAX_BUSES_TO_DISPLAY,
)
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
from views.tk_helpers import TkImagePreviewWindow

logger = logging.getLogger(__name__)

# 1-bit Pillow mode: 0 is black ink, 1 is white paper.
BLACK = 0
WHITE = 1

BOLD_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
)
REGULAR_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
)


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    """Load a scalable TrueType font for Pi/Windows, falling back to default."""
    candidates = BOLD_FONT_CANDIDATES if bold else REGULAR_FONT_CANDIDATES
    for candidate in candidates:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    center_y: int,
    text: str,
    font: ImageFont.ImageFont,
    fill: int,
) -> None:
    """Draw text centered around (center_x, center_y) using textbbox."""
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    width = right - left
    height = bottom - top
    draw.text(
        (center_x - width / 2 - left, center_y - height / 2 - top),
        text,
        font=font,
        fill=fill,
    )


def _draw_left_text(
    draw: ImageDraw.ImageDraw,
    x: int,
    center_y: int,
    text: str,
    font: ImageFont.ImageFont,
    fill: int,
) -> None:
    """Draw text vertically centered at center_y, left-aligned at x."""
    _, top, _, bottom = draw.textbbox((0, 0), text, font=font)
    height = bottom - top
    draw.text((x, center_y - height / 2 - top), text, font=font, fill=fill)


class EPaperView(DisplayView):
    """800x480 1-bit monochrome view for Waveshare 4.26\" e-Paper HAT on Pi 3 B+."""

    def __init__(
        self,
        width: int = EPAPER_WIDTH,
        height: int = EPAPER_HEIGHT,
        preview_only: bool = False,
        show_window: bool = False,
        preview_path: str | Path = EPAPER_PREVIEW_PATH,
        once: bool = False,
    ) -> None:
        self._width = width
        self._height = height
        self._preview_only = preview_only
        self._show_window = show_window
        self._preview_path = Path(preview_path)
        self._once = once
        self._font_header = _load_font(26, bold=True)
        self._font_col = _load_font(15, bold=True)
        self._font_route = _load_font(26, bold=True)
        self._font_stop = _load_font(19, bold=True)
        self._font_time = _load_font(24, bold=True)
        self._font_sub = _load_font(14, bold=False)
        self._font_badge = _load_font(15, bold=True)
        self._epd: Any = None
        self._epd_config: Any = None
        self._preview_window: TkImagePreviewWindow | None = None

    def render_image(self, board: ArrivalBoard) -> Image.Image:
        """Render the ArrivalBoard into an 800x480 1-bit ('1') Pillow image."""
        image = Image.new("1", (self._width, self._height), WHITE)
        draw = ImageDraw.Draw(image)

        self._draw_header(draw, board)
        self._draw_column_headers(draw)

        rows = [format_arrival_row(item) for item in board.arrivals[:MAX_BUSES_TO_DISPLAY]]
        if not rows:
            _draw_centered_text(
                draw,
                self._width // 2,
                260,
                "No upcoming buses available",
                self._font_header,
                BLACK,
            )
        else:
            for idx, row in enumerate(rows):
                self._draw_row(
                    draw, EPAPER_ROW_TOP + idx * EPAPER_ROW_HEIGHT, EPAPER_ROW_HEIGHT, row
                )

        self._draw_footer(draw, board)
        return image

    def _draw_header(self, draw: ImageDraw.ImageDraw, board: ArrivalBoard) -> None:
        draw.rectangle((0, 0, self._width, EPAPER_HEADER_H), fill=BLACK)
        mid_y = EPAPER_HEADER_H // 2
        _draw_left_text(draw, COL_ROUTE_X, mid_y, "HK ISLAND BUSES", self._font_header, WHITE)
        clock_text = f"{board.generated_at.format_hm()} HKT"
        left, _, right, _ = draw.textbbox((0, 0), clock_text, font=self._font_header)
        _draw_left_text(
            draw,
            self._width - (right - left) - COL_ROUTE_X,
            mid_y,
            clock_text,
            self._font_header,
            WHITE,
        )

    def _draw_column_headers(self, draw: ImageDraw.ImageDraw) -> None:
        headers = (
            (COL_ROUTE_X, "ROUTE", False),
            (COL_STOP_X, "BOARDING", False),
            (325, "DEPARTS", False),
            (COL_CWB_CENTER_X, "CWB", True),
            (COL_PP3_CENTER_X, "PP3", True),
            (COL_DATA_CENTER_X, "DATA", True),
        )
        for x_pos, title, centered in headers:
            if centered:
                _draw_centered_text(draw, x_pos, EPAPER_COL_HEADER_Y, title, self._font_col, BLACK)
            else:
                _draw_left_text(draw, x_pos, EPAPER_COL_HEADER_Y, title, self._font_col, BLACK)
        draw.line((0, EPAPER_HEADER_LINE_Y, self._width, EPAPER_HEADER_LINE_Y), fill=BLACK, width=2)

    def _draw_row(
        self,
        draw: ImageDraw.ImageDraw,
        y_top: int,
        height: int,
        row: FormattedRow,
    ) -> None:
        center_y = y_top + height // 2

        draw.rectangle((12, y_top + 7, 118, y_top + height - 7), fill=BLACK)
        _draw_centered_text(draw, 65, y_top + 22, row.route, self._font_route, WHITE)
        _draw_centered_text(draw, 65, y_top + 44, row.operator, self._font_sub, WHITE)

        _draw_left_text(draw, COL_STOP_X, center_y, row.stop_label, self._font_stop, BLACK)
        _draw_left_text(draw, 325, y_top + 22, row.countdown, self._font_time, BLACK)
        _draw_left_text(draw, 325, y_top + 45, f"Dep {row.departure_clock}", self._font_sub, BLACK)

        _draw_centered_text(draw, COL_CWB_CENTER_X, center_y, row.cwb_clock, self._font_time, BLACK)
        _draw_centered_text(draw, COL_PP3_CENTER_X, center_y, row.pp3_clock, self._font_time, BLACK)

        badge_box = (698, y_top + 13, 782, y_top + height - 13)
        if row.is_live:
            draw.rectangle(badge_box, fill=BLACK)
            _draw_centered_text(draw, COL_DATA_CENTER_X, center_y, "LIVE", self._font_badge, WHITE)
        else:
            draw.rectangle(badge_box, outline=BLACK, width=2, fill=WHITE)
            _draw_centered_text(draw, COL_DATA_CENTER_X, center_y, "EST", self._font_badge, BLACK)

        draw.line(
            (12, y_top + height - 1, self._width - 12, y_top + height - 1),
            fill=BLACK,
            width=1,
        )

    def _draw_footer(self, draw: ImageDraw.ImageDraw, board: ArrivalBoard) -> None:
        draw.line((0, EPAPER_FOOTER_LINE_Y, self._width, EPAPER_FOOTER_LINE_Y), fill=BLACK, width=2)
        _draw_left_text(
            draw, COL_ROUTE_X, EPAPER_FOOTER_Y, format_epaper_footer(board), self._font_sub, BLACK
        )

    def render(self, board: ArrivalBoard) -> None:
        """Render image and send to Waveshare 4.26\" e-Paper HAT or preview output."""
        image = self.render_image(board)
        if self._preview_only or not self._ensure_epd():
            self._save_preview(image)
            if self._preview_window is not None:
                self._preview_window.update(image)
            return

        self._epd.init()
        self._epd.display(self._epd.getbuffer(image))
        self._epd.sleep()

    def _ensure_epd(self) -> bool:
        """Lazily initialize and reuse one Waveshare EPD instance to avoid GPIO leaks."""
        if self._epd is not None:
            return True
        try:
            from waveshare_epd import epd4in26, epdconfig  # type: ignore[import-not-found]
        except ImportError:
            logger.info("waveshare_epd driver not installed; falling back to preview PNG.")
            return False
        self._epd = epd4in26.EPD()
        self._epd_config = epdconfig
        return True

    def _save_preview(self, image: Image.Image) -> None:
        self._preview_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(self._preview_path)
        logger.info("Saved e-Paper preview image to %s", self._preview_path)

    def run(
        self,
        fetch_board: Callable[[], ArrivalBoard],
        refresh_seconds: int,
    ) -> None:
        """Run either the on-screen 800x480 preview window or headless SPI refresh loop."""
        if self._preview_only and self._show_window:
            self._preview_window = TkImagePreviewWindow(
                self._width,
                self._height,
                'Leave Home Now — e-Paper 4.26" Preview (800x480 B&W)',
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
            logger.info("Stopping e-Paper display loop.")

    def close(self) -> None:
        """Close the preview window and release Raspberry Pi GPIO/SPI resources."""
        if self._preview_window is not None:
            self._preview_window.close()
            self._preview_window = None
        if self._epd_config is not None:
            self._epd_config.module_exit()
            self._epd = None
            self._epd_config = None
