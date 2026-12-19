"""Unit tests for display formatting, view registry, e-Paper, Pico, and HDMI views."""

from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from config import DESTINATION_CWB, DESTINATION_PP3, EPAPER_HEIGHT, EPAPER_WIDTH
from core.compat import Timestamp
from core.models import ArrivalBoard, BusArrival, DestinationEta
from views import create_view
from views.base import format_arrival_row, format_clock, format_countdown
from views.epaper_view import EPaperView
from views.hdmi_view import HDMIView
from views.pico_epaper_view import PicoEPaperView


def _sample_board(now: Timestamp) -> ArrivalBoard:
    arrivals = (
        BusArrival(
            route="103",
            operator="CTB",
            stop_label="Ho Man Tin Hill Rd",
            departure_time=now,
            minutes_until=0,
            is_live=True,
            remark="",
            destination_etas=(
                DestinationEta(DESTINATION_CWB, now.add_minutes(11)),
                DestinationEta(DESTINATION_PP3, now.add_minutes(19)),
            ),
        ),
        BusArrival(
            route="113",
            operator="KMB",
            stop_label="Oi Man Estate",
            departure_time=now.add_minutes(4),
            minutes_until=4,
            is_live=True,
            remark="",
            destination_etas=(
                DestinationEta(DESTINATION_PP3, now.add_minutes(21)),
            ),
        ),
        BusArrival(
            route="170",
            operator="KMB",
            stop_label="Oi Man Estate",
            departure_time=now.add_minutes(9),
            minutes_until=9,
            is_live=False,
            remark="Scheduled Bus",
            destination_etas=(
                DestinationEta(DESTINATION_CWB, now.add_minutes(19)),
            ),
        ),
        BusArrival(
            route="182",
            operator="CTB",
            stop_label="Oi Man Estate",
            departure_time=now.add_minutes(12),
            minutes_until=12,
            is_live=True,
            remark="",
            destination_etas=(
                DestinationEta(DESTINATION_CWB, now.add_minutes(22)),
                DestinationEta(DESTINATION_PP3, now.add_minutes(29)),
            ),
        ),
        BusArrival(
            route="N182",
            operator="KMB",
            stop_label="Oi Man Estate",
            departure_time=now.add_minutes(20),
            minutes_until=20,
            is_live=False,
            remark="Estimated schedule",
            destination_etas=(
                DestinationEta(DESTINATION_CWB, now.add_minutes(30)),
                DestinationEta(DESTINATION_PP3, now.add_minutes(36)),
            ),
        ),
    )
    return ArrivalBoard(generated_at=now, arrivals=arrivals)


class TestViews(unittest.TestCase):
    """Tests for view factory, formatting helpers, e-Paper, Pico, and HDMI rendering."""

    def test_view_factory_and_unknown_mode(self) -> None:
        self.assertIsInstance(create_view("hdmi"), HDMIView)
        self.assertIsInstance(create_view("epaper", preview_only=True), EPaperView)
        self.assertIsInstance(create_view("pico_epaper", preview_only=True), PicoEPaperView)
        with self.assertRaises(ValueError):
            create_view("eink_unknown")

    def test_formatting_helpers_and_missing_destination(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 30, 0)
        self.assertEqual(format_countdown(0), "DUE")
        self.assertEqual(format_countdown(7), "7 min")
        self.assertEqual(format_clock(None), "\u2014")
        self.assertEqual(format_clock(now), "20:30")

        board = _sample_board(now)
        row_113 = format_arrival_row(board.arrivals[1])
        self.assertEqual(row_113.cwb_clock, "\u2014")
        self.assertEqual(row_113.pp3_clock, "20:51")
        self.assertEqual(row_113.status_label, "LIVE")
        self.assertTrue(row_113.is_soon)

        row_170 = format_arrival_row(board.arrivals[2])
        self.assertEqual(row_170.cwb_clock, "20:49")
        self.assertEqual(row_170.pp3_clock, "\u2014")
        self.assertEqual(row_170.status_label, "EST")
        self.assertFalse(row_170.is_soon)

    def test_epaper_render_image_dimensions_mode_and_preview_file(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 30, 0)
        board = _sample_board(now)

        with tempfile.TemporaryDirectory() as tmp_dir:
            preview_path = Path(tmp_dir) / "preview.png"
            view = EPaperView(preview_only=True, preview_path=preview_path)
            image = view.render_image(board)

            self.assertEqual(image.size, (EPAPER_WIDTH, EPAPER_HEIGHT))
            self.assertEqual(image.mode, "1")
            pixels = set(image.getdata())
            self.assertEqual(pixels, {0, 255} if 255 in pixels else {0, 1})

            with self.assertLogs("views.epaper_view", level="INFO") as logs:
                view.render(board)
            self.assertTrue(any("Saved e-Paper preview image" in msg for msg in logs.output))
            self.assertTrue(preview_path.exists())
            self.assertGreater(preview_path.stat().st_size, 0)

            empty_board = ArrivalBoard(
                generated_at=now,
                arrivals=(),
                warnings=("KMB live feed unavailable.",),
            )
            empty_img = view.render_image(empty_board)
            self.assertEqual(empty_img.size, (EPAPER_WIDTH, EPAPER_HEIGHT))

    def test_epaper_preview_window_falls_back_to_png_on_tcl_error(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 30, 0)
        board = _sample_board(now)
        with tempfile.TemporaryDirectory() as tmp_dir:
            preview_path = Path(tmp_dir) / "fallback_preview.png"
            view = EPaperView(
                preview_only=True,
                show_window=True,
                once=True,
                preview_path=preview_path,
            )
            with patch("views.tk_helpers.tk.Tk", side_effect=tk.TclError("no display")):
                view.run(lambda: board, refresh_seconds=60)
            self.assertTrue(preview_path.exists())
            view.close()

    def test_pico_epaper_buffer_size_pixels_and_preview_png(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 30, 0)
        board = _sample_board(now)
        expected_bytes = (EPAPER_WIDTH * EPAPER_HEIGHT) // 8

        with tempfile.TemporaryDirectory() as tmp_dir:
            preview_path = str(Path(tmp_dir) / "pico_preview.png")
            view = PicoEPaperView(preview_only=True, preview_path=preview_path)
            buf = view.render_buffer(board)
            self.assertEqual(len(buf), expected_bytes)
            # Must contain both black (0) and white (1) pixel bits.
            self.assertTrue(any(b != 0xFF for b in buf))
            self.assertTrue(any(b != 0x00 for b in buf))

            with self.assertLogs("views.pico_epaper_view", level="INFO") as logs:
                view.render(board)
            self.assertTrue(any("Saved Pico e-Paper preview" in msg for msg in logs.output))
            self.assertTrue(Path(preview_path).exists())

            empty_board = ArrivalBoard(
                generated_at=now,
                arrivals=(),
                warnings=("Offline estimates active.",),
            )
            self.assertEqual(len(view.render_buffer(empty_board)), expected_bytes)

    def test_pico_epaper_preview_window_falls_back_to_png_on_tcl_error(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 30, 0)
        board = _sample_board(now)
        with tempfile.TemporaryDirectory() as tmp_dir:
            preview_path = str(Path(tmp_dir) / "pico_fallback.png")
            view = PicoEPaperView(
                preview_only=True,
                show_window=True,
                once=True,
                preview_path=preview_path,
            )
            with patch("views.tk_helpers.tk.Tk", side_effect=tk.TclError("no display")):
                view.run(lambda: board, refresh_seconds=60)
            self.assertTrue(Path(preview_path).exists())
            view.close()

    def test_hdmi_view_renders_board_without_error(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 30, 0)
        view = HDMIView()
        try:
            view.render(_sample_board(now))
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable in this environment: {exc}")
        finally:
            view.close()


if __name__ == "__main__":
    unittest.main()
