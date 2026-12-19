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


class _RetryableHttpError(Exception):
    """Internal signal for a transient HTTP status that can be retried."""

    def __init__(self, code: int) -> None:
        super().__init__(str(code))
        self.code = code


def fetch_json(
    url: str,
    timeout: float = HTTP_TIMEOUT_SECONDS,
    retries: int = 1,
    retry_delay: float = 0.5,
) -> dict:
    """Fetch and parse a JSON object from a transit API URL with retries."""
    headers = {
        "User-Agent": BROWSER_USER_AGENT,
        "Accept": "application/json",
    }
    fetcher = _get_micropython if IS_MICROPYTHON else _get_cpython
    attempts = max(1, retries + 1)

    for attempt in range(attempts):
        try:
            payload = fetcher(url, headers, timeout)
            return _validate_json_dict(payload, url)
        except _RetryableHttpError as exc:
            if attempt < attempts - 1:
                time.sleep(retry_delay)
                continue
            raise ApiError("HTTP %d from %s" % (exc.code, url)) from exc

    raise ApiError("Failed to fetch %s" % url)


def _validate_json_dict(payload, url: str) -> dict:
    if not isinstance(payload, dict):
        raise ApiError("Expected JSON object from %s" % url)
    return payload


def _get_cpython(url: str, headers: dict, timeout: float):
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_bytes = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code in RETRYABLE_HTTP_CODES:
            raise _RetryableHttpError(exc.code) from exc
        raise ApiError("HTTP %d from %s" % (exc.code, url)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ApiError("Network error contacting %s: %s" % (url, exc)) from exc

    try:
        return json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ApiError("Invalid JSON from %s: %s" % (url, exc)) from exc


def _get_micropython(url: str, headers: dict, timeout: float):
    try:
        import urequests as http_lib
    except ImportError:
        import requests as http_lib

    response = None
    try:
        response = http_lib.get(url, headers=headers, timeout=timeout)
        status = int(response.status_code)
        if status in RETRYABLE_HTTP_CODES:
            raise _RetryableHttpError(status)
        if status < 200 or status >= 300:
            raise ApiError("HTTP %d from %s" % (status, url))
        return response.json()
    except (ApiError, _RetryableHttpError):
        raise
    except (OSError, ValueError) as exc:
        raise ApiError("Network/JSON error contacting %s: %s" % (url, exc)) from exc
    finally:
        if response is not None:
            try:
                response.close()
            except OSError:
                pass
        collect_garbage()
