"""Unit tests for KMB, Citybus, GMB providers and StopResolver."""

from email.message import Message
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

from config import (
    CITYBUS_API_BASE,
    DESTINATION_CWB,
    DESTINATION_PP3,
    GMB_API_BASE,
    KMB_API_BASE,
)
from core.compat import Timestamp
from core.http_client import BROWSER_USER_AGENT, ApiError, fetch_json
from core.models import ResolvedStop, RouteConfig
from core.providers import (
    CitybusProvider,
    GMBProvider,
    KMBProvider,
    compute_minutes_until,
    parse_hk_timestamp,
)
from core.stop_resolver import StopResolver

SAMPLE_ROUTE_182 = RouteConfig(
    route="182",
    operators=("KMB", "CTB"),
    stop_label="Oi Man Estate",
    stop_keyword="OI MAN",
    destinations={DESTINATION_CWB: 10, DESTINATION_PP3: 17},
    service_hours=(6, 24),
    fallback_headway_min=15,
)

SAMPLE_GMB_ROUTE = RouteConfig(
    route="8",
    operators=("GMB",),
    stop_label="Ho Man Tin Hill Rd",
    stop_keyword="HO MAN TIN",
    destinations={DESTINATION_PP3: 15},
    service_hours=(6, 24),
    fallback_headway_min=12,
    gmb_region="KLN",
)


class TestProviders(unittest.TestCase):
    """Tests for transit API resolution, ETA parsing, and edge cases."""

    def test_kmb_resolve_and_fetch_live_vs_scheduled(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 0, 0)
        responses = {
            f"{KMB_API_BASE}/route/182/outbound/1": {
                "data": {"dest_en": "CENTRAL (MACAU FERRY)"}
            },
            f"{KMB_API_BASE}/route-stop/182/outbound/1": {
                "data": [{"seq": 1, "stop": "STOP_A"}, {"seq": 2, "stop": "STOP_OIMAN"}]
            },
            f"{KMB_API_BASE}/eta/STOP_OIMAN/182/1": {
                "data": [
                    {
                        "dir": "O",
                        "eta": "2026-12-16T20:04:00+08:00",
                        "rmk_en": "",
                        "rmk_tc": "",
                    },
                    {
                        "dir": "O",
                        "eta": "2026-12-16T20:19:00+08:00",
                        "rmk_en": "Scheduled Bus",
                        "rmk_tc": "原定班次",
                    },
                    {
                        "dir": "I",
                        "eta": "2026-12-16T20:05:00+08:00",
                        "rmk_en": "",
                        "rmk_tc": "",
                    },
                    {
                        "dir": "O",
                        "eta": None,
                        "rmk_en": "Last bus departed",
                        "rmk_tc": "",
                    },
                ]
            },
        }

        provider = KMBProvider(fetcher=lambda url: responses[url])
        stop_map = {"STOP_A": "SOMEWHERE ELSE", "STOP_OIMAN": "OI MAN ESTATE"}
        resolved = provider.resolve_stop(SAMPLE_ROUTE_182, kmb_stop_map=stop_map)

        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.direction, "O")
        self.assertEqual(resolved.stop_id, "STOP_OIMAN")

        arrivals = provider.fetch_etas(resolved, SAMPLE_ROUTE_182, now)
        self.assertEqual(len(arrivals), 2)
        self.assertTrue(arrivals[0].is_live)
        self.assertEqual(arrivals[0].minutes_until, 4)
        self.assertEqual(
            arrivals[0].eta_for(DESTINATION_CWB),
            Timestamp.from_hk(2026, 12, 16, 20, 14, 0),
        )
        self.assertEqual(
            arrivals[0].eta_for(DESTINATION_PP3),
            Timestamp.from_hk(2026, 12, 16, 20, 21, 0),
        )
        self.assertFalse(arrivals[1].is_live)
        self.assertEqual(arrivals[1].minutes_until, 19)

    def test_kmb_resolve_picks_inbound_when_inbound_goes_to_hk_island(self) -> None:
        responses = {
            f"{KMB_API_BASE}/route/182/outbound/1": {
                "data": {"dest_en": "YU CHUI COURT"}
            },
            f"{KMB_API_BASE}/route/182/inbound/1": {
                "data": {"dest_en": "CENTRAL (MACAU FERRY)"}
            },
            f"{KMB_API_BASE}/route-stop/182/inbound/1": {
                "data": [{"seq": 1, "stop": "STOP_OIMAN"}]
            },
        }
        provider = KMBProvider(fetcher=lambda url: responses[url])
        resolved = provider.resolve_stop(
            SAMPLE_ROUTE_182, kmb_stop_map={"STOP_OIMAN": "OI MAN ESTATE"}
        )
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.direction, "I")

    def test_citybus_resolve_inbound_and_fetch_etas(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 0, 0)
        responses = {
            f"{CITYBUS_API_BASE}/route/CTB/182": {
                "data": {
                    "orig_en": "Central (Macau Ferry)",
                    "dest_en": "Yu Chui Court",
                }
            },
            f"{CITYBUS_API_BASE}/route-stop/CTB/182/inbound": {
                "data": [{"seq": 1, "stop": "001500"}, {"seq": 2, "stop": "001522"}]
            },
            f"{CITYBUS_API_BASE}/stop/001500": {"data": {"name_en": "Other Stop"}},
            f"{CITYBUS_API_BASE}/stop/001522": {
                "data": {"name_en": "Oi Man Estate, Princess Margaret Road"}
            },
            f"{CITYBUS_API_BASE}/eta/CTB/001522/182": {
                "data": [
                    {
                        "dir": "I",
                        "eta": "2026-12-16T20:07:00+08:00",
                        "rmk_en": "",
                        "rmk_tc": "",
                    },
                    {
                        "dir": "I",
                        "eta": "2026-12-16T20:22:00+08:00",
                        "rmk_en": "Scheduled",
                        "rmk_tc": "原定班次",
                    },
                ]
            },
        }
        provider = CitybusProvider(fetcher=lambda url: responses[url])
        resolved = provider.resolve_stop(SAMPLE_ROUTE_182)
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.direction, "I")
        self.assertEqual(resolved.stop_id, "001522")

        arrivals = provider.fetch_etas(resolved, SAMPLE_ROUTE_182, now)
        self.assertEqual(len(arrivals), 2)
        self.assertTrue(arrivals[0].is_live)
        self.assertFalse(arrivals[1].is_live)

    def test_gmb_resolve_fetch_and_disabled_edge_case(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 0, 0)
        responses = {
            f"{GMB_API_BASE}/route/KLN/8": {
                "data": [
                    {
                        "route_id": 200123,
                        "directions": [
                            {"route_seq": 1, "dest_en": "Ho Man Tin"},
                            {"route_seq": 2, "dest_en": "Central Ferry"},
                        ],
                    }
                ]
            },
            f"{GMB_API_BASE}/route-stop/200123/2": {
                "data": {
                    "route_stops": [
                        {"stop_id": 901, "stop_seq": 4, "name_en": "Ho Man Tin Hill Road"}
                    ]
                }
            },
            f"{GMB_API_BASE}/eta/route-stop/200123/2/4": {
                "data": {
                    "enabled": True,
                    "eta": [
                        {
                            "eta_seq": 1,
                            "diff": 5,
                            "timestamp": "2026-12-16T20:05:00+08:00",
                            "remarks_en": None,
                            "remarks_tc": None,
                        },
                        {
                            "eta_seq": 2,
                            "diff": 15,
                            "timestamp": None,
                            "remarks_en": "Scheduled",
                            "remarks_tc": "原定班次",
                        },
                    ],
                }
            },
        }
        provider = GMBProvider(fetcher=lambda url: responses[url])
        resolved = provider.resolve_stop(SAMPLE_GMB_ROUTE)
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.route_id, "200123")
        self.assertEqual(resolved.stop_seq, 4)

        arrivals = provider.fetch_etas(resolved, SAMPLE_GMB_ROUTE, now)
        self.assertEqual(len(arrivals), 2)
        self.assertTrue(arrivals[0].is_live)
        self.assertEqual(arrivals[0].minutes_until, 5)
        self.assertFalse(arrivals[1].is_live)
        self.assertEqual(arrivals[1].minutes_until, 15)

        # Disabled feed returns empty list cleanly.
        responses[f"{GMB_API_BASE}/eta/route-stop/200123/2/4"] = {
            "data": {"enabled": False, "eta": []}
        }
        self.assertEqual(provider.fetch_etas(resolved, SAMPLE_GMB_ROUTE, now), [])

    def test_parse_hk_timestamp_handles_utc_z_and_invalid(self) -> None:
        parsed_utc = parse_hk_timestamp("2026-12-16T12:00:00Z")
        self.assertEqual(parsed_utc, Timestamp.from_hk(2026, 12, 16, 20, 0, 0))
        self.assertIsNone(parse_hk_timestamp(None))
        self.assertIsNone(parse_hk_timestamp("not-a-timestamp"))

    def test_compute_minutes_until_due_and_past_edges(self) -> None:
        now = Timestamp.from_hk(2026, 12, 16, 20, 0, 30)
        self.assertEqual(compute_minutes_until(Timestamp.from_hk(2026, 12, 16, 20, 1, 0), now), 0)
        self.assertEqual(compute_minutes_until(Timestamp.from_hk(2026, 12, 16, 20, 0, 0), now), 0)
        self.assertEqual(compute_minutes_until(Timestamp.from_hk(2026, 12, 16, 19, 59, 0), now), -1)

    def test_stop_resolver_caches_and_recovers_from_corrupt_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            cache_path = Path(tmp_dir) / "stop_cache.json"
            cache_path.write_text("{corrupt json", encoding="utf-8")

            class StubKMB(KMBProvider):
                def __init__(self) -> None:
                    super().__init__(fetcher=lambda _u: {})
                    self.resolve_calls = 0

                def fetch_stop_name_map(self) -> dict[str, str]:
                    return {"STOP_1": "OI MAN ESTATE"}

                def resolve_stop(
                    self,
                    route_cfg: RouteConfig,
                    kmb_stop_map: dict[str, str] | None = None,
                ) -> ResolvedStop | None:
                    self.resolve_calls += 1
                    return ResolvedStop(
                        operator="KMB",
                        route=route_cfg.route,
                        direction="O",
                        stop_id="STOP_1",
                        stop_name="OI MAN ESTATE",
                    )

            stub_kmb = StubKMB()
            route_only_kmb = RouteConfig(
                route="113",
                operators=("KMB",),
                stop_label="Oi Man Estate",
                stop_keyword="OI MAN",
                destinations={DESTINATION_PP3: 17},
                service_hours=(6, 24),
                fallback_headway_min=15,
            )

            resolver1 = StopResolver({"KMB": stub_kmb}, cache_path=cache_path, defaults={})
            pairs1, warnings1 = resolver1.resolve_all([route_only_kmb])
            self.assertEqual(len(pairs1), 1)
            self.assertEqual(warnings1, [])
            self.assertEqual(stub_kmb.resolve_calls, 1)
            self.assertTrue(json.loads(cache_path.read_text(encoding="utf-8")))

            # Second resolver reads from cache without calling resolve_stop again.
            resolver2 = StopResolver({"KMB": stub_kmb}, cache_path=cache_path, defaults={})
            pairs2, _ = resolver2.resolve_all([route_only_kmb])
            self.assertEqual(len(pairs2), 1)
            self.assertEqual(stub_kmb.resolve_calls, 1)

    def test_api_error_propagates_from_failing_fetcher(self) -> None:
        def failing_fetcher(_url: str) -> dict:
            raise ApiError("simulated timeout")

        provider = CitybusProvider(fetcher=failing_fetcher)
        with self.assertRaises(ApiError):
            provider.resolve_stop(SAMPLE_ROUTE_182)

    def test_fetch_json_sends_browser_ua_and_retries_transient_403(self) -> None:
        captured_headers: list[dict[str, str]] = []
        calls = {"count": 0}

        class FakeResponse:
            def __init__(self, body: bytes) -> None:
                self._body = body

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

        def fake_urlopen(req, timeout=8.0):  # type: ignore[no-untyped-def]
            calls["count"] += 1
            captured_headers.append(dict(req.header_items()))
            if calls["count"] == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 403, "Forbidden", Message(), BytesIO(b"")
                )
            return FakeResponse(b'{"data": []}')

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            result = fetch_json("https://data.etabus.gov.hk/v1/transport/kmb/stop", retry_delay=0.0)

        self.assertEqual(result, {"data": []})
        self.assertEqual(calls["count"], 2)
        self.assertEqual(captured_headers[0]["User-agent"], BROWSER_USER_AGENT)

    def test_fetch_json_raises_api_error_after_403_retries_exhausted(self) -> None:
        def always_403(req, timeout=8.0):  # type: ignore[no-untyped-def]
            raise urllib.error.HTTPError(
                req.full_url, 403, "Forbidden", Message(), BytesIO(b"")
            )

        with patch("urllib.request.urlopen", side_effect=always_403):
            with self.assertRaises(ApiError) as ctx:
                fetch_json(
                    "https://data.etabus.gov.hk/v1/transport/kmb/stop",
                    retries=1,
                    retry_delay=0.0,
                )
        self.assertIn("HTTP 403", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
