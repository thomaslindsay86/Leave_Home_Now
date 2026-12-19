"""Lightweight domain models compatible with both CPython and MicroPython."""


class RouteConfig:
    """Static configuration for a tracked bus route and boarding stop."""

    __slots__ = (
        "route",
        "operators",
        "stop_label",
        "stop_keyword",
        "destinations",
        "service_hours",
        "fallback_headway_min",
        "gmb_region",
    )

    def __init__(
        self,
        route: str,
        operators: tuple,
        stop_label: str,
        stop_keyword: str,
        destinations: dict,
        service_hours: tuple,
        fallback_headway_min: int,
        gmb_region: str = "",
    ) -> None:
        self.route = route
        self.operators = operators
        self.stop_label = stop_label
        self.stop_keyword = stop_keyword
        self.destinations = destinations
        self.service_hours = service_hours
        self.fallback_headway_min = fallback_headway_min
        self.gmb_region = gmb_region


class ResolvedStop:
    """Resolved operator-specific stop ID and direction toward Hong Kong Island."""

    __slots__ = (
        "operator",
        "route",
        "direction",
        "stop_id",
        "stop_name",
        "route_id",
        "stop_seq",
    )

    def __init__(
        self,
        operator: str,
        route: str,
        direction: str,
        stop_id: str,
        stop_name: str,
        route_id: str = "",
        stop_seq: int = 0,
    ) -> None:
        self.operator = operator
        self.route = route
        self.direction = direction
        self.stop_id = stop_id
        self.stop_name = stop_name
        self.route_id = route_id
        self.stop_seq = stop_seq

    def to_dict(self) -> dict:
        """Convert to a plain JSON-serializable dictionary."""
        return {
            "operator": self.operator,
            "route": self.route,
            "direction": self.direction,
            "stop_id": self.stop_id,
            "stop_name": self.stop_name,
            "route_id": self.route_id,
            "stop_seq": self.stop_seq,
        }

    @classmethod
    def from_dict(cls, data: dict):
        """Build a ResolvedStop from a dictionary."""
        return cls(
            operator=str(data["operator"]),
            route=str(data["route"]),
            direction=str(data["direction"]),
            stop_id=str(data["stop_id"]),
            stop_name=str(data["stop_name"]),
            route_id=str(data.get("route_id", "")),
            stop_seq=int(data.get("stop_seq", 0)),
        )


class DestinationEta:
    """Estimated arrival time at a Hong Kong Island destination."""

    __slots__ = ("name", "arrival_time")

    def __init__(self, name: str, arrival_time) -> None:
        self.name = name
        self.arrival_time = arrival_time


class BusArrival:
    """Single upcoming bus departure with live/estimated status and island ETAs."""

    __slots__ = (
        "route",
        "operator",
        "stop_label",
        "departure_time",
        "minutes_until",
        "is_live",
        "remark",
        "destination_etas",
    )

    def __init__(
        self,
        route: str,
        operator: str,
        stop_label: str,
        departure_time,
        minutes_until: int,
        is_live: bool,
        remark: str,
        destination_etas: tuple,
    ) -> None:
        self.route = route
        self.operator = operator
        self.stop_label = stop_label
        self.departure_time = departure_time
        self.minutes_until = minutes_until
        self.is_live = is_live
        self.remark = remark
        self.destination_etas = destination_etas

    def eta_for(self, destination_name: str):
        """Return the estimated arrival Timestamp for a destination, or None."""
        for dest in self.destination_etas:
            if dest.name == destination_name:
                return dest.arrival_time
        return None


class ArrivalBoard:
    """Snapshot of upcoming buses and any non-fatal API warnings."""

    __slots__ = ("generated_at", "arrivals", "warnings")

    def __init__(
        self,
        generated_at,
        arrivals: tuple,
        warnings: tuple = (),
    ) -> None:
        self.generated_at = generated_at
        self.arrivals = arrivals
        self.warnings = warnings
