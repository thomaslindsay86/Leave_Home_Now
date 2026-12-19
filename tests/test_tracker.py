"""Unit tests for BusTracker merging, deduplication, and fallback estimates."""

from pathlib import Path
import tempfile
import unittest

from config import (
    DESTINATION_CWB,
    DESTINATION_PP3,
    MIN_BUSES_TO_DISPLAY,
    TRACKED_ROUTES,
)
from core.compat import Timestamp
from core.http_client import ApiError
from core.models import BusArrival, DestinationEta, ResolvedStop, RouteConfig
from core.providers import BusProvider
from core.stop_resolver import StopResolver
from core.tracker import BusTracker, is_in_service_hours


class FakeProvider(BusProvider):
    """Configurable in-memory BusProvider for testing BusTracker."""

    def __init__(
        self,
        operator: str,
        arrivals_by_route: dict[str, list[BusArrival]] | None = None,
        fail_routes: set[str] | None = None,
    ) -> None:
        super().__init__(fetcher=lambda _u: {})
        self.operator = operator
        self._arrivals_by_route = arrivals_by_route or {}
        self._fail_routes = fail_routes or set()

    def resolve_stop(self, route_cfg: RouteConfig) -> ResolvedStop | None:
        if route_cfg.route in self._fail_routes:
            raise ApiError(f"{self.operator} resolve failed")
        return ResolvedStop(
            operator=self.operator,
            route=route_cfg.route,
            direction="O",
            stop_id=f"{self.operator}_{route_cfg.route}",
            stop_name=route_cfg.stop_label,
        )

    def fetch_etas(
        self,
        resolved: ResolvedStop,
        route_cfg: RouteConfig,
        now: Timestamp,
    ) -> list[BusArrival]:
        if route_cfg.route in self._fail_routes:
            raise ApiError(f"{self.operator} eta failed")
        return list(self._arrivals_by_route.get(route_cfg.route, []))


def _make_arrival(
    route: str,
    operator: str,
    stop_label: str,
    now: Timestamp,
    minutes: int,
    is_live: bool = True,
) -> BusArrival:
    dep = Timestamp.from_unix_utc((now.epoch_utc // 60) * 60).add_minutes(minutes)
    dests = (
        DestinationEta(DESTINATION_CWB, dep.add_minutes(10)),
        DestinationEta(DESTINATION_PP3, dep.add_minutes(17)),
    )
    return BusArrival(
        route=route,
        operator=operator,
        stop_label=stop_label,
        departure_time=dep,
        minutes_until=minutes,
        is_live=is_live,
        remark="" if is_live else "Scheduled Bus",
        destination_etas=dests,
    )


class TestBusTracker(unittest.TestCase):
    """Happy path and edge-case tests for BusTracker."""

    def test_merges_and_sorts_chronologically_with_at_least_five_buses(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 14, 0, 0)
        kmb = FakeProvider(
            "KMB",
            {
                "113": [_make_arrival("113", "KMB", "Oi Man Estate", now, 8)],
                "182": [_make_arrival("182", "KMB", "Oi Man Estate", now, 2)],
                "103": [_make_arrival("103", "KMB", "Ho Man Tin Hill Rd", now, 12)],
            },
        )
        ctb = FakeProvider(
            "CTB",
            {
                "170": [_make_arrival("170", "CTB", "Oi Man Estate", now, 5)],
                "182": [_make_arrival("182", "CTB", "Oi Man Estate", now, 10)],
                "103": [_make_arrival("103", "CTB", "Ho Man Tin Hill Rd", now, 1)],
            },
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            resolver = StopResolver(
                {"KMB": kmb, "CTB": ctb},
                cache_path=str(Path(tmp_dir) / "cache.json"),
                defaults={},
            )
            tracker = BusTracker(TRACKED_ROUTES, {"KMB": kmb, "CTB": ctb}, resolver)
            board = tracker.get_arrival_board(now=now)

        self.assertGreaterEqual(len(board.arrivals), MIN_BUSES_TO_DISPLAY)
        times = [item.departure_time for item in board.arrivals]
        self.assertEqual(times, sorted(times))
        self.assertEqual(board.arrivals[0].route, "103")
        self.assertEqual(board.arrivals[0].operator, "CTB")
        self.assertEqual(board.arrivals[1].route, "182")
        self.assertEqual(board.arrivals[1].operator, "KMB")

    def test_deduplicates_same_operator_minute_preferring_live(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 14, 0, 0)
        kmb = FakeProvider(
            "KMB",
            {
                "113": [
                    _make_arrival("113", "KMB", "Oi Man Estate", now, 6, is_live=False),
                    _make_arrival("113", "KMB", "Oi Man Estate", now, 6, is_live=True),
                    _make_arrival("113", "KMB", "Oi Man Estate", now, 21, is_live=True),
                ],
                "182": [_make_arrival("182", "KMB", "Oi Man Estate", now, 4, is_live=True)],
                "103": [_make_arrival("103", "KMB", "Ho Man Tin Hill Rd", now, 9, is_live=True)],
                "170": [_make_arrival("170", "KMB", "Oi Man Estate", now, 11, is_live=True)],
            },
        )
        ctb = FakeProvider("CTB", {})

        with tempfile.TemporaryDirectory() as tmp_dir:
            resolver = StopResolver(
                {"KMB": kmb, "CTB": ctb},
                cache_path=str(Path(tmp_dir) / "cache.json"),
                defaults={},
            )
            tracker = BusTracker(TRACKED_ROUTES, {"KMB": kmb, "CTB": ctb}, resolver)
            board = tracker.get_arrival_board(now=now)

        route_113_at_6 = [
            item
            for item in board.arrivals
            if item.route == "113" and item.minutes_until == 6
        ]
        self.assertEqual(len(route_113_at_6), 1)
        self.assertTrue(route_113_at_6[0].is_live)

    def test_full_api_outage_falls_back_to_five_plus_estimates_and_warnings(self) -> None:
        daytime = Timestamp.from_hk(2026, 12, 16, 14, 5, 0)
        failing_routes = {"113", "182", "N182", "103", "170"}
        kmb = FakeProvider("KMB", fail_routes=failing_routes)
        ctb = FakeProvider("CTB", fail_routes=failing_routes)

        with tempfile.TemporaryDirectory() as tmp_dir:
            resolver = StopResolver(
                {"KMB": kmb, "CTB": ctb},
                cache_path=str(Path(tmp_dir) / "cache.json"),
                defaults={},
            )
            tracker = BusTracker(TRACKED_ROUTES, {"KMB": kmb, "CTB": ctb}, resolver)
            board = tracker.get_arrival_board(now=daytime)

        self.assertGreaterEqual(len(board.arrivals), MIN_BUSES_TO_DISPLAY)
        self.assertTrue(all(not item.is_live for item in board.arrivals))
        self.assertTrue(len(board.warnings) > 0)
        self.assertNotIn("N182", {item.route for item in board.arrivals})

    def test_overnight_service_hours_include_n182_at_2am_and_exclude_daytime_routes(self) -> None:
        two_am = Timestamp.from_hk(2026, 12, 16, 2, 10, 0)
        daytime = Timestamp.from_hk(2026, 12, 16, 14, 10, 0)

        n182_cfg = next(cfg for cfg in TRACKED_ROUTES if cfg.route == "N182")
        r113_cfg = next(cfg for cfg in TRACKED_ROUTES if cfg.route == "113")

        self.assertTrue(is_in_service_hours(n182_cfg, two_am))
        self.assertFalse(is_in_service_hours(n182_cfg, daytime))
        self.assertFalse(is_in_service_hours(r113_cfg, two_am))
        self.assertTrue(is_in_service_hours(r113_cfg, daytime))

        kmb = FakeProvider("KMB", {})
        ctb = FakeProvider("CTB", {})
        with tempfile.TemporaryDirectory() as tmp_dir:
            resolver = StopResolver(
                {"KMB": kmb, "CTB": ctb},
                cache_path=str(Path(tmp_dir) / "cache.json"),
                defaults={},
            )
            tracker = BusTracker(TRACKED_ROUTES, {"KMB": kmb, "CTB": ctb}, resolver)
            board = tracker.get_arrival_board(now=two_am)

        self.assertGreaterEqual(len(board.arrivals), MIN_BUSES_TO_DISPLAY)
        self.assertTrue(all(item.route == "N182" for item in board.arrivals))

    def test_partial_outage_keeps_live_data_and_records_warning(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 14, 0, 0)
        kmb = FakeProvider(
            "KMB",
            {
                "113": [_make_arrival("113", "KMB", "Oi Man Estate", now, 3, is_live=True)],
                "182": [_make_arrival("182", "KMB", "Oi Man Estate", now, 7, is_live=True)],
            },
        )
        ctb = FakeProvider("CTB", fail_routes={"113", "182", "103", "170", "N182"})

        with tempfile.TemporaryDirectory() as tmp_dir:
            resolver = StopResolver(
                {"KMB": kmb, "CTB": ctb},
                cache_path=str(Path(tmp_dir) / "cache.json"),
                defaults={},
            )
            tracker = BusTracker(TRACKED_ROUTES, {"KMB": kmb, "CTB": ctb}, resolver)
            board = tracker.get_arrival_board(now=now)

        self.assertGreaterEqual(len(board.arrivals), MIN_BUSES_TO_DISPLAY)
        self.assertTrue(any(item.is_live and item.operator == "KMB" for item in board.arrivals))
        self.assertTrue(any("CTB" in warning for warning in board.warnings))


if __name__ == "__main__":
    unittest.main()
