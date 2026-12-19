"""Cross-platform HTTP JSON fetcher for CPython (urllib) and MicroPython (urequests)."""

import json
import time

from config import HTTP_TIMEOUT_SECONDS
from core.compat import IS_MICROPYTHON, collect_garbage

if not IS_MICROPYTHON:
    import urllib.error
    import urllib.request

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
RETRYABLE_HTTP_CODES = (403, 429, 500, 502, 503, 504)


class ApiError(Exception):
    """Raised when an external transit API request fails or returns invalid JSON."""


def fetch_json(
    url: str,
    timeout: float = HTTP_TIMEOUT_SECONDS,
    retries: int = 1,
    retry_delay: float = 0.5,
) -> dict:
    """Fetch and parse a JSON object from a transit API URL."""
    headers = {
        "User-Agent": BROWSER_USER_AGENT,
        "Accept": "application/json",
    }
    if IS_MICROPYTHON:
        return _fetch_json_micropython(url, headers, timeout, retries, retry_delay)
    return _fetch_json_cpython(url, headers, timeout, retries, retry_delay)


def _fetch_json_cpython(
    url: str,
    headers: dict,
    timeout: float,
    retries: int,
    retry_delay: float,
) -> dict:
    request = urllib.request.Request(url, headers=headers)
    attempts = max(1, retries + 1)
    raw_bytes = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw_bytes = response.read()
            break
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_HTTP_CODES and attempt < attempts - 1:
                time.sleep(retry_delay)
                continue
            raise ApiError("HTTP %d from %s" % (exc.code, url)) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ApiError("Network error contacting %s: %s" % (url, exc)) from exc

    if raw_bytes is None:
        raise ApiError("Failed to fetch %s" % url)

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ApiError("Invalid JSON from %s: %s" % (url, exc)) from exc

    if not isinstance(payload, dict):
        raise ApiError("Expected JSON object from %s" % url)
    return payload


def _fetch_json_micropython(
    url: str,
    headers: dict,
    timeout: float,
    retries: int,
    retry_delay: float,
) -> dict:
    try:
        import urequests as http_lib
    except ImportError:
        import requests as http_lib

    attempts = max(1, retries + 1)
    for attempt in range(attempts):
        response = None
        try:
            response = http_lib.get(url, headers=headers, timeout=timeout)
            status = int(response.status_code)
            if status in RETRYABLE_HTTP_CODES and attempt < attempts - 1:
                time.sleep(retry_delay)
                continue
            if status < 200 or status >= 300:
                raise ApiError("HTTP %d from %s" % (status, url))
            payload = response.json()
            if not isinstance(payload, dict):
                raise ApiError("Expected JSON object from %s" % url)
            return payload
        except ApiError:
            raise
        except (OSError, ValueError) as exc:
            raise ApiError("Network/JSON error contacting %s: %s" % (url, exc)) from exc
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
            collect_garbage()
    raise ApiError("Failed to fetch %s" % url)
