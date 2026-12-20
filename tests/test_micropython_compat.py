"""MicroPython compatibility, Timestamp, default stops, and SSD1677 driver tests."""

import ast
from pathlib import Path
import re
import tempfile
import unittest

from shared_pi_core.boards.mpy_bus import MpySpiBus
from shared_pi_core.displays.epd_ssd16xx import SSD16xxAdapter
from shared_pi_core.displays.profiles import get_display_profile

from config import (
    APP_VERSION,
    DEFAULT_RESOLVED_STOPS,
    EPAPER_HEIGHT,
    EPAPER_WIDTH,
    TRACKED_ROUTES,
)
from core.compat import Timestamp
from core.stop_resolver import StopResolver

PROJECT_ROOT = Path(__file__).resolve().parent.parent

CPYTHON_ONLY_MODULES = frozenset(
    {
        "dataclasses",
        "abc",
        "typing",
        "datetime",
        "pathlib",
        "urllib",
        "concurrent",
        "logging",
        "argparse",
        "tkinter",
        "PIL",
        "shared_ui_lib",
    }
)

SHARED_MICROPYTHON_FILES = (
    "config.py",
    "main.py",
    "core/__init__.py",
    "core/compat.py",
    "core/models.py",
    "core/http_client.py",
    "core/providers.py",
    "core/stop_resolver.py",
    "core/tracker.py",
    "drivers/__init__.py",
    "drivers/pico_wifi.py",
    "views/__init__.py",
    "views/base.py",
    "views/pico_epaper_view.py",
)

BUILTIN_GENERICS = frozenset({"list", "dict", "tuple", "set", "frozenset"})


def _check_annotation_node(node: ast.AST, rel_path: str, violations: list[str]) -> None:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        violations.append(f"{rel_path}:{node.lineno}: PEP 604 '|' union in annotation")
    elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        if node.value.id in BUILTIN_GENERICS:
            violations.append(
                f"{rel_path}:{node.lineno}: subscripted generic '{node.value.id}[...]' in annotation"
            )
    for child in ast.iter_child_nodes(node):
        _check_annotation_node(child, rel_path, violations)


class TestMicroPythonCompat(unittest.TestCase):
    """Static AST and runtime checks ensuring Pico 2 MicroPython compatibility."""

    def test_shared_files_have_no_cpython_only_top_level_imports_or_annotations(self) -> None:
        violations: list[str] = []

        for rel_path in SHARED_MICROPYTHON_FILES:
            full_path = PROJECT_ROOT / rel_path
            source = full_path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel_path)

            for stmt in tree.body:
                if isinstance(stmt, ast.Import):
                    for alias in stmt.names:
                        top = alias.name.split(".", 1)[0]
                        if top in CPYTHON_ONLY_MODULES:
                            violations.append(f"{rel_path}:{stmt.lineno}: import {alias.name}")
                elif isinstance(stmt, ast.ImportFrom):
                    if stmt.module == "__future__":
                        violations.append(f"{rel_path}:{stmt.lineno}: from __future__ import")
                    elif stmt.module:
                        top = stmt.module.split(".", 1)[0]
                        if top in CPYTHON_ONLY_MODULES:
                            violations.append(f"{rel_path}:{stmt.lineno}: from {stmt.module}")

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.returns is not None:
                        _check_annotation_node(node.returns, rel_path, violations)
                    for arg in node.args.args + node.args.kwonlyargs:
                        if arg.annotation is not None:
                            _check_annotation_node(arg.annotation, rel_path, violations)
                elif isinstance(node, ast.AnnAssign) and node.annotation is not None:
                    _check_annotation_node(node.annotation, rel_path, violations)

        self.assertEqual(violations, [], msg="\n".join(violations))

    def test_timestamp_calendar_leap_years_and_rollover(self) -> None:
        # Leap day round-trip
        leap = Timestamp.from_hk(2024, 2, 29, 23, 50, 0)
        next_day = leap.add_minutes(20)
        self.assertEqual((next_day.year, next_day.month, next_day.day), (2024, 3, 1))
        self.assertEqual((next_day.hour, next_day.minute), (0, 10))
        self.assertEqual(next_day.seconds_since(leap), 1200)

        # Year rollover
        nye = Timestamp.from_hk(2026, 12, 31, 23, 55, 0)
        new_year = nye.add_minutes(10)
        self.assertEqual((new_year.year, new_year.month, new_year.day), (2027, 1, 1))
        self.assertEqual(new_year.format_hm(), "00:05")

        # ISO-8601 parsing with Z, +08:00, and fractional seconds
        z_ts = Timestamp.parse_iso("2026-12-16T12:04:05Z")
        hk_ts = Timestamp.parse_iso("2026-12-16T20:04:05.000+08:00")
        self.assertEqual(z_ts, hk_ts)
        assert hk_ts is not None
        self.assertEqual(hk_ts.format_hms(), "20:04:05")

        self.assertIsNone(Timestamp.parse_iso(""))
        self.assertIsNone(Timestamp.parse_iso("2026-99-99T00:00:00Z"))
        self.assertIsNone(Timestamp.parse_iso("2026-02-31T10:00:00+08:00"))

    def test_pico_epaper_reuses_single_framebuffer_across_renders(self) -> None:
        from core.models import ArrivalBoard
        from views.pico_epaper_view import PicoEPaperView

        now = Timestamp.from_hk(2026, 12, 16, 20, 30, 0)
        board = ArrivalBoard(generated_at=now, arrivals=())
        view = PicoEPaperView(preview_only=True)
        buf1 = view.render_buffer(board)
        buf2 = view.render_buffer(board)
        self.assertIs(buf1, buf2)

    def test_default_resolved_stops_cover_all_routes_without_http(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            resolver = StopResolver(
                providers={},
                cache_path=str(Path(tmp_dir) / "empty_cache.json"),
                defaults=DEFAULT_RESOLVED_STOPS,
            )
            resolved_pairs, warnings = resolver.resolve_all(TRACKED_ROUTES)
        self.assertEqual(warnings, [])
        expected_count = sum(len(cfg.operators) for cfg in TRACKED_ROUTES)
        self.assertEqual(len(resolved_pairs), expected_count)

    def test_epd4in26_driver_sends_ssd1677_init_ram_refresh_and_sleep(self) -> None:
        class FakePin:
            def __init__(self, initial: int = 0) -> None:
                self.val = initial
                self.history: list[int] = []

            def value(self, val=None):
                if val is None:
                    return self.val
                self.val = val
                self.history.append(val)
                return None

        class FakeSPI:
            def __init__(self, dc_pin: FakePin) -> None:
                self.dc_pin = dc_pin
                self.commands: list[int] = []
                self.data_bytes = 0

            def write(self, payload: bytes) -> None:
                if self.dc_pin.val == 0:
                    self.commands.extend(payload)
                else:
                    self.data_bytes += len(payload)

        cs = FakePin(1)
        dc = FakePin(0)
        rst = FakePin(1)
        busy = FakePin(0)
        spi = FakeSPI(dc)

        bus = MpySpiBus(spi=spi, cs=cs, dc=dc, rst=rst, busy=busy)
        epd = SSD16xxAdapter(bus, get_display_profile("4in26"), auto_sleep=True)
        epd.clear()
        epd.show()

        # Verify critical SSD1677 command sequence.
        for cmd in (0x12, 0x18, 0x0C, 0x01, 0x3C, 0x11, 0x44, 0x45, 0x4E, 0x4F, 0x24, 0x22, 0x20, 0x10):
            self.assertIn(cmd, spi.commands)
        # Ensure full 48,000-byte RAM buffer was transmitted (plus reference RAM & config/sleep bytes).
        expected_bytes = (EPAPER_WIDTH * EPAPER_HEIGHT) // 8
        self.assertGreaterEqual(spi.data_bytes, expected_bytes)
        self.assertEqual(spi.commands[-1], 0x10)

    def test_app_version_follows_semver_2_0_0(self) -> None:
        semver_pattern = (
            r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
            r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
            r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
            r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
        )
        self.assertRegex(APP_VERSION, semver_pattern)
        self.assertEqual(APP_VERSION, "0.1.1")


if __name__ == "__main__":
    unittest.main()
