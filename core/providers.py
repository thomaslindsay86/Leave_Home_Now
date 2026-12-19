"""Transit API providers for KMB, Citybus, and Hong Kong Green Minibus (GMB)."""

from config import (
    CITYBUS_API_BASE,
    GMB_API_BASE,
    HK_ISLAND_KEYWORDS,
    KMB_API_BASE,
)
from core.compat import Timestamp, collect_garbage
from core.http_client import fetch_json
from core.models import BusArrival, DestinationEta, ResolvedStop, RouteConfig


def parse_hk_timestamp(raw):
    """Parse an ISO-8601 timestamp string into Hong Kong local Timestamp (UTC+8)."""
    return Timestamp.parse_iso(raw)


def is_scheduled_remark(rmk_en: str, rmk_tc: str) -> bool:
    """Return True when API remarks indicate a timetable estimate instead of live GPS."""
    return "scheduled" in rmk_en.lower() or "原定" in rmk_tc


def is_hk_island_destination(dest_en: str) -> bool:
    """Return True when an English destination name points to Hong Kong Island."""
    upper_dest = dest_en.upper()
    for keyword in HK_ISLAND_KEYWORDS:
        if keyword in upper_dest:
            return True
    return False


def compute_minutes_until(departure_time: Timestamp, now: Timestamp) -> int:
    """Return whole minutes until departure, clamping -59s..0s to 0 ('DUE')."""
    seconds = departure_time.seconds_since(now)
    if -60 < seconds <= 0:
        return 0
    if seconds <= -60:
        return -1
    return seconds // 60


def build_destination_etas(
    departure_time: Timestamp,
    route_cfg: RouteConfig,
) -> tuple:
    """Compute estimated arrival times at configured Hong Kong Island destinations."""
    return tuple(
        DestinationEta(dest_name, departure_time.add_minutes(travel_min))
        for dest_name, travel_min in route_cfg.destinations.items()
    )


class BusProvider:
    """Base interface for a Hong Kong bus or minibus real-time ETA provider."""

    operator = ""

    def __init__(self, fetcher=None) -> None:
        self._fetcher = fetcher if fetcher is not None else fetch_json

    def resolve_stop(self, route_cfg: RouteConfig):
        """Resolve the operator-specific stop ID and direction for a route."""
        raise NotImplementedError("Subclasses must implement resolve_stop()")

    def fetch_etas(
        self,
        resolved: ResolvedStop,
        route_cfg: RouteConfig,
        now: Timestamp,
    ) -> list:
        """Fetch and normalize upcoming bus arrivals for a resolved stop."""
        raise NotImplementedError("Subclasses must implement fetch_etas()")


class KMBProvider(BusProvider):
    """KMB (Kowloon Motor Bus) Open Data API v1 provider."""

    operator = "KMB"

    def fetch_stop_name_map(self) -> dict:
        """Fetch KMB's full stop list mapping stop_id -> English stop name."""
        payload = self._fetcher("%s/stop" % KMB_API_BASE)
        stops = payload.get("data", [])
        return {
            str(item["stop"]): str(item.get("name_en", ""))
            for item in stops
            if isinstance(item, dict) and "stop" in item
        }

    def resolve_stop(self, route_cfg: RouteConfig, kmb_stop_map=None):
        """Find KMB's HK-Island direction and matching stop ID for route_cfg."""
        direction_pair = self._find_hk_island_direction(route_cfg.route)
        if direction_pair is None:
            return None
        direction_word, direction_code = direction_pair

        stop_map = kmb_stop_map if kmb_stop_map is not None else self.fetch_stop_name_map()
        route_stops = self._fetcher(
            "%s/route-stop/%s/%s/1" % (KMB_API_BASE, route_cfg.route, direction_word)
        ).get("data", [])

        keyword = route_cfg.stop_keyword.upper()
        for entry in route_stops:
            stop_id = str(entry.get("stop", ""))
            stop_name = stop_map.get(stop_id, "")
            if keyword in stop_name.upper():
                return ResolvedStop(
                    operator=self.operator,
                    route=route_cfg.route,
                    direction=direction_code,
                    stop_id=stop_id,
                    stop_name=stop_name,
                )
        return None

    def _find_hk_island_direction(self, route: str):
        """Return ('outbound', 'O') or ('inbound', 'I') heading to HK Island."""
        for word, code in (("outbound", "O"), ("inbound", "I")):
            url = "%s/route/%s/%s/1" % (KMB_API_BASE, route, word)
            data = self._fetcher(url).get("data", {})
            if isinstance(data, dict) and is_hk_island_destination(
                str(data.get("dest_en", ""))
            ):
                return word, code
        return None

    def fetch_etas(
        self,
        resolved: ResolvedStop,
        route_cfg: RouteConfig,
        now: Timestamp,
    ) -> list:
        """Fetch KMB real-time or scheduled ETAs for the resolved stop and direction."""
        url = "%s/eta/%s/%s/1" % (KMB_API_BASE, resolved.stop_id, route_cfg.route)
        payload = self._fetcher(url)
        arrivals = _parse_kmb_or_ctb_etas(
            payload.get("data", []), resolved, route_cfg, self.operator, now
        )
        collect_garbage()
        return arrivals


class CitybusProvider(BusProvider):
    """Citybus (CTB) Open Data API v2 provider."""

    operator = "CTB"

    def resolve_stop(self, route_cfg: RouteConfig):
        """Find Citybus's HK-Island direction and matching stop ID for route_cfg."""
        direction_pair = self._find_hk_island_direction(route_cfg.route)
        if direction_pair is None:
            return None
        direction_word, direction_code = direction_pair

        url = "%s/route-stop/CTB/%s/%s" % (
            CITYBUS_API_BASE,
            route_cfg.route,
            direction_word,
        )
        route_stops = self._fetcher(url).get("data", [])

        keyword = route_cfg.stop_keyword.upper()
        for entry in route_stops:
            stop_id = str(entry.get("stop", ""))
            if not stop_id:
                continue
            stop_data = self._fetcher("%s/stop/%s" % (CITYBUS_API_BASE, stop_id)).get(
                "data", {}
            )
            stop_name = str(stop_data.get("name_en", "")) if isinstance(stop_data, dict) else ""
            if keyword in stop_name.upper():
                return ResolvedStop(
                    operator=self.operator,
                    route=route_cfg.route,
                    direction=direction_code,
                    stop_id=stop_id,
                    stop_name=stop_name,
                )
        return None

    def _find_hk_island_direction(self, route: str):
        """Determine HK-Island direction from Citybus /route/CTB/{route}."""
        data = self._fetcher("%s/route/CTB/%s" % (CITYBUS_API_BASE, route)).get(
            "data", {}
        )
        if not isinstance(data, dict):
            return None
        if is_hk_island_destination(str(data.get("dest_en", ""))):
            return "outbound", "O"
        if is_hk_island_destination(str(data.get("orig_en", ""))):
            return "inbound", "I"
        return None

    def fetch_etas(
        self,
        resolved: ResolvedStop,
        route_cfg: RouteConfig,
        now: Timestamp,
    ) -> list:
        """Fetch Citybus real-time or scheduled ETAs for the resolved stop."""
        url = "%s/eta/CTB/%s/%s" % (
            CITYBUS_API_BASE,
            resolved.stop_id,
            route_cfg.route,
        )
        payload = self._fetcher(url)
        arrivals = _parse_kmb_or_ctb_etas(
            payload.get("data", []), resolved, route_cfg, self.operator, now
        )
        collect_garbage()
        return arrivals


class GMBProvider(BusProvider):
    """Hong Kong Green Minibus (GMB) ETA API v1 provider."""

    operator = "GMB"

    def resolve_stop(self, route_cfg: RouteConfig):
        """Resolve a Green Minibus route_id, route_seq, and stop_seq."""
        if not route_cfg.gmb_region:
            return None
        url = "%s/route/%s/%s" % (GMB_API_BASE, route_cfg.gmb_region, route_cfg.route)
        routes = self._fetcher(url).get("data", [])
        if not isinstance(routes, list) or not routes:
            return None

        route_info = routes[0]
        route_id = str(route_info.get("route_id", ""))
        route_seq = self._pick_hk_island_seq(route_info.get("directions", []))
        if not route_id or route_seq is None:
            return None

        stops_data = self._fetcher(
            "%s/route-stop/%s/%s" % (GMB_API_BASE, route_id, route_seq)
        ).get("data", {})
        route_stops = stops_data.get("route_stops", []) if isinstance(stops_data, dict) else []
        keyword = route_cfg.stop_keyword.upper()
        for stop_item in route_stops:
            stop_name = str(stop_item.get("name_en", ""))
            if keyword in stop_name.upper():
                return ResolvedStop(
                    operator=self.operator,
                    route=route_cfg.route,
                    direction=str(route_seq),
                    stop_id=str(stop_item.get("stop_id", "")),
                    stop_name=stop_name,
                    route_id=route_id,
                    stop_seq=int(stop_item.get("stop_seq", 0)),
                )
        return None

    @staticmethod
    def _pick_hk_island_seq(directions: list):
        for direction in directions:
            if is_hk_island_destination(str(direction.get("dest_en", ""))):
                seq = direction.get("route_seq")
                if seq is not None:
                    return int(seq)
        return None

    def fetch_etas(
        self,
        resolved: ResolvedStop,
        route_cfg: RouteConfig,
        now: Timestamp,
    ) -> list:
        """Fetch Green Minibus ETAs for a resolved route-stop sequence."""
        if not resolved.route_id or resolved.stop_seq <= 0:
            return []
        url = "%s/eta/route-stop/%s/%s/%s" % (
            GMB_API_BASE,
            resolved.route_id,
            resolved.direction,
            resolved.stop_seq,
        )
        data = self._fetcher(url).get("data", {})
        if not isinstance(data, dict) or data.get("enabled") is False:
            return []

        arrivals = []
        for entry in data.get("eta", []):
            arrival = _build_gmb_arrival(entry, route_cfg, self.operator, now)
            if arrival is not None:
                arrivals.append(arrival)
        collect_garbage()
        return arrivals


def _parse_kmb_or_ctb_etas(
    entries,
    resolved: ResolvedStop,
    route_cfg: RouteConfig,
    operator: str,
    now: Timestamp,
) -> list:
    """Parse KMB or Citybus ETA JSON entries into normalized BusArrival objects."""
    if not isinstance(entries, list):
        return []
    arrivals = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("dir", "")) != resolved.direction:
            continue
        departure_time = parse_hk_timestamp(entry.get("eta"))
        if departure_time is None:
            continue
        minutes_until = compute_minutes_until(departure_time, now)
        if minutes_until < 0:
            continue
        rmk_en = str(entry.get("rmk_en") or "").strip()
        rmk_tc = str(entry.get("rmk_tc") or "").strip()
        arrivals.append(
            BusArrival(
                route=route_cfg.route,
                operator=operator,
                stop_label=route_cfg.stop_label,
                departure_time=departure_time,
                minutes_until=minutes_until,
                is_live=not is_scheduled_remark(rmk_en, rmk_tc),
                remark=rmk_en,
                destination_etas=build_destination_etas(departure_time, route_cfg),
            )
        )
    return arrivals


def _build_gmb_arrival(
    entry,
    route_cfg: RouteConfig,
    operator: str,
    now: Timestamp,
):
    """Parse one GMB ETA entry into a BusArrival, or return None if unusable."""
    if not isinstance(entry, dict):
        return None
    departure_time = parse_hk_timestamp(entry.get("timestamp"))
    if departure_time is None and entry.get("diff") is not None:
        departure_time = now.add_minutes(int(entry["diff"]))
    if departure_time is None:
        return None
    minutes_until = compute_minutes_until(departure_time, now)
    if minutes_until < 0:
        return None
    rmk_en = str(entry.get("remarks_en") or "").strip()
    rmk_tc = str(entry.get("remarks_tc") or "").strip()
    return BusArrival(
        route=route_cfg.route,
        operator=operator,
        stop_label=route_cfg.stop_label,
        departure_time=departure_time,
        minutes_until=minutes_until,
        is_live=not is_scheduled_remark(rmk_en, rmk_tc),
        remark=rmk_en,
        destination_etas=build_destination_etas(departure_time, route_cfg),
    )
