"""Cached stop ID resolution with built-in defaults for Pico 2 MicroPython."""

import json

from config import DEFAULT_RESOLVED_STOPS, STOP_CACHE_PATH
from core.compat import (
    IS_MICROPYTHON,
    file_exists,
    log_warning,
    read_text,
    write_text,
)
from core.http_client import ApiError
from core.models import ResolvedStop
from core.providers import KMBProvider

_LOG_NAME = "core.stop_resolver"


def _cache_key(operator: str, route: str, stop_keyword: str) -> str:
    return "%s:%s:%s" % (operator, route, stop_keyword.upper())


class StopResolver:
    """Resolves operator stop IDs using cache, config defaults, then live APIs."""

    def __init__(
        self,
        providers: dict,
        cache_path: str = STOP_CACHE_PATH,
        defaults=None,
    ) -> None:
        self._providers = providers
        self._cache_path = str(cache_path)
        self._defaults = DEFAULT_RESOLVED_STOPS if defaults is None else defaults
        self._cache = self._load_cache()

    def resolve_all(self, routes) -> tuple:
        """Resolve all configured (route, operator) pairs, returning items and warnings."""
        resolved_pairs = []
        warnings = []
        kmb_stop_map = None
        cache_dirty = False

        for route_cfg in routes:
            for operator in route_cfg.operators:
                key = _cache_key(operator, route_cfg.route, route_cfg.stop_keyword)
                cached = self._cache.get(key)
                if cached is not None:
                    resolved_pairs.append((route_cfg, cached))
                    continue

                default_stop = self._defaults.get(key)
                if default_stop is not None:
                    self._cache[key] = default_stop
                    resolved_pairs.append((route_cfg, default_stop))
                    continue

                provider = self._providers.get(operator)
                if provider is None:
                    warnings.append("No provider registered for %s." % operator)
                    continue

                if IS_MICROPYTHON and isinstance(provider, KMBProvider):
                    warnings.append(
                        "KMB %s stop not in DEFAULT_RESOLVED_STOPS (skipped on Pico)."
                        % route_cfg.route
                    )
                    continue

                try:
                    if isinstance(provider, KMBProvider):
                        if kmb_stop_map is None:
                            kmb_stop_map = provider.fetch_stop_name_map()
                        resolved = provider.resolve_stop(route_cfg, kmb_stop_map)
                    else:
                        resolved = provider.resolve_stop(route_cfg)
                except ApiError as exc:
                    log_warning(
                        _LOG_NAME,
                        "Stop resolution failed for %s %s: %s"
                        % (operator, route_cfg.route, exc),
                    )
                    warnings.append(
                        "%s %s stop lookup failed." % (operator, route_cfg.route)
                    )
                    continue

                if resolved is None:
                    warnings.append(
                        "%s %s stop '%s' not found."
                        % (operator, route_cfg.route, route_cfg.stop_label)
                    )
                    continue

                self._cache[key] = resolved
                resolved_pairs.append((route_cfg, resolved))
                cache_dirty = True

        if cache_dirty:
            self._save_cache()

        return resolved_pairs, warnings

    def _load_cache(self) -> dict:
        if not file_exists(self._cache_path):
            return {}
        try:
            raw = json.loads(read_text(self._cache_path))
        except (OSError, ValueError) as exc:
            log_warning(
                _LOG_NAME,
                "Ignoring corrupt stop cache %s: %s" % (self._cache_path, exc),
            )
            return {}

        if not isinstance(raw, dict):
            return {}

        loaded = {}
        for key, item in raw.items():
            if not isinstance(item, dict):
                continue
            try:
                loaded[str(key)] = ResolvedStop.from_dict(item)
            except (KeyError, TypeError, ValueError):
                continue
        return loaded

    def _save_cache(self) -> None:
        serializable = {key: stop.to_dict() for key, stop in self._cache.items()}
        try:
            if IS_MICROPYTHON:
                content = json.dumps(serializable)
            else:
                content = json.dumps(serializable, indent=2, sort_keys=True)
            write_text(self._cache_path, content)
        except OSError as exc:
            log_warning(
                _LOG_NAME,
                "Could not write stop cache %s: %s" % (self._cache_path, exc),
            )
