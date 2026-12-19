"""Multi-operator ETA aggregation, deduplication, and timetable fallback logic."""

from config import MAX_BUSES_TO_DISPLAY, MIN_BUSES_TO_DISPLAY
from core.compat import IS_MICROPYTHON, Timestamp, collect_garbage, log_warning
from core.http_client import ApiError
from core.models import ArrivalBoard, BusArrival, RouteConfig
from core.providers import build_destination_etas, compute_minutes_until
from core.stop_resolver import StopResolver

if not IS_MICROPYTHON:
    from concurrent.futures import ThreadPoolExecutor, as_completed

_LOG_NAME = "core.tracker"


def is_in_service_hours(route_cfg: RouteConfig, now: Timestamp) -> bool:
    """Return True if local hour falls inside the route's service window."""
    start_hour, end_hour = route_cfg.service_hours
    hour = now.hour
    if start_hour < end_hour:
        return start_hour <= hour < end_hour
    if start_hour > end_hour:
        return hour >= start_hour or hour < end_hour
    return True


def _next_aligned_departure(now: Timestamp, headway_min: int, step: int) -> Timestamp:
    """Align synthetic schedule estimates to predictable clock intervals."""
    base_unix = (now.epoch_utc // 60) * 60
    base = Timestamp.from_unix_utc(base_unix)
    minutes_past = base.minute % headway_min
    first_offset = headway_min - minutes_past if minutes_past != 0 else headway_min
    return base.add_minutes(first_offset + step * headway_min)


class BusTracker:
    """Fetches, merges, and pads upcoming bus arrivals across operators."""

    def __init__(
        self,
        routes,
        providers: dict,
        resolver: StopResolver,
        min_buses: int = MIN_BUSES_TO_DISPLAY,
        max_buses: int = MAX_BUSES_TO_DISPLAY,
    ) -> None:
        self._routes = tuple(routes)
        self._providers = providers
        self._resolver = resolver
        self._min_buses = min_buses
        self._max_buses = max(min_buses, max_buses)

    def get_arrival_board(self, now=None) -> ArrivalBoard:
        """Fetch live/scheduled ETAs across routes and return a sorted ArrivalBoard."""
        current_time = now if now is not None else Timestamp.now_hk()
        resolved_pairs, warnings = self._resolver.resolve_all(self._routes)
        fetched, fetch_warnings = self._fetch_all_etas(resolved_pairs, current_time)
        warnings.extend(fetch_warnings)

        merged = _deduplicate_arrivals(fetched)
        padded = self._fill_estimates_if_needed(merged, current_time)
        sorted_arrivals = tuple(
            sorted(
                padded,
                key=lambda item: (item.departure_time, item.route, item.operator),
            )[: self._max_buses]
        )
        unique_warnings = []
        for message in warnings:
            if message not in unique_warnings:
                unique_warnings.append(message)

        return ArrivalBoard(
            generated_at=current_time,
            arrivals=sorted_arrivals,
            warnings=tuple(unique_warnings),
        )

    def _fetch_all_etas(self, resolved_pairs: list, now: Timestamp) -> tuple:
        if not resolved_pairs:
            return [], []
        if IS_MICROPYTHON:
            return self._fetch_sequential(resolved_pairs, now)
        return self._fetch_concurrent(resolved_pairs, now)

    def _fetch_sequential(self, resolved_pairs: list, now: Timestamp) -> tuple:
        """Low-memory sequential polling for MicroPython (Pico 2)."""
        arrivals = []
        warnings = []
        for route_cfg, resolved in resolved_pairs:
            provider = self._providers.get(resolved.operator)
            if provider is None:
                continue
            try:
                arrivals.extend(provider.fetch_etas(resolved, route_cfg, now))
            except ApiError as exc:
                log_warning(
                    _LOG_NAME,
                    "ETA fetch failed for %s %s: %s"
                    % (resolved.operator, route_cfg.route, exc),
                )
                warnings.append(
                    "%s %s live feed unavailable."
                    % (resolved.operator, route_cfg.route)
                )
            collect_garbage()
        return arrivals, warnings

    def _fetch_concurrent(self, resolved_pairs: list, now: Timestamp) -> tuple:
        """Fast concurrent polling for CPython desktop and Raspberry Pi 3 B+."""
        arrivals = []
        warnings = []
        max_workers = min(8, len(resolved_pairs))

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            future_map = {
                pool.submit(
                    self._providers[resolved.operator].fetch_etas,
                    resolved,
                    route_cfg,
                    now,
                ): (route_cfg, resolved)
                for route_cfg, resolved in resolved_pairs
                if resolved.operator in self._providers
            }
            for future in as_completed(future_map):
                route_cfg, resolved = future_map[future]
                try:
                    arrivals.extend(future.result())
                except ApiError as exc:
                    log_warning(
                        _LOG_NAME,
                        "ETA fetch failed for %s %s: %s"
                        % (resolved.operator, route_cfg.route, exc),
                    )
                    warnings.append(
                        "%s %s live feed unavailable."
                        % (resolved.operator, route_cfg.route)
                    )
        return arrivals, warnings

    def _fill_estimates_if_needed(self, arrivals: list, now: Timestamp) -> list:
        """Add timetable-based estimates when an active route lacks data or < min_buses."""
        result = list(arrivals)
        covered_routes = {item.route for item in result}
        seen_slots = {
            (item.route, item.departure_time.minute_key()) for item in result
        }

        active_routes = [cfg for cfg in self._routes if is_in_service_hours(cfg, now)]
        target_routes = active_routes if active_routes else list(self._routes)

        for route_cfg in active_routes:
            if route_cfg.route not in covered_routes:
                estimate = _make_next_estimate(route_cfg, now, seen_slots, 0)
                if estimate is not None:
                    result.append(estimate)

        step = 0
        while len(result) < self._min_buses and target_routes and step < 12:
            added_any = False
            for route_cfg in target_routes:
                if len(result) >= self._min_buses:
                    break
                estimate = _make_next_estimate(route_cfg, now, seen_slots, step)
                if estimate is not None:
                    result.append(estimate)
                    added_any = True
            if not added_any:
                break
            step += 1

        return result


def _make_next_estimate(
    route_cfg: RouteConfig,
    now: Timestamp,
    seen_slots: set,
    start_step: int,
):
    """Create one fallback BusArrival for route_cfg at an unused departure slot."""
    for step in range(start_step, start_step + 6):
        departure = _next_aligned_departure(now, route_cfg.fallback_headway_min, step)
        slot_key = (route_cfg.route, departure.minute_key())
        if slot_key in seen_slots:
            continue
        seen_slots.add(slot_key)
        operator = route_cfg.operators[0] if route_cfg.operators else "EST"
        return BusArrival(
            route=route_cfg.route,
            operator=operator,
            stop_label=route_cfg.stop_label,
            departure_time=departure,
            minutes_until=max(0, compute_minutes_until(departure, now)),
            is_live=False,
            remark="Estimated schedule",
            destination_etas=build_destination_etas(departure, route_cfg),
        )
    return None


def _deduplicate_arrivals(arrivals: list) -> list:
    """Deduplicate identical (route, operator, stop, minute), preferring live data."""
    chosen = {}
    for item in arrivals:
        key = (item.route, item.operator, item.stop_label, item.departure_time.minute_key())
        existing = chosen.get(key)
        if existing is None or (item.is_live and not existing.is_live):
            chosen[key] = item
    return list(chosen.values())
