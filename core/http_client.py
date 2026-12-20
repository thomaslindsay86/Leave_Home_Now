"""Cross-platform HTTP JSON fetcher delegating to shared_pi_core.net.http."""

from shared_pi_core.net.http import ApiError, fetch_json as _core_fetch_json

from config import HTTP_TIMEOUT_SECONDS

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


def fetch_json(
    url: str,
    timeout: float = HTTP_TIMEOUT_SECONDS,
    retries: int = 1,
    retry_delay: float = 0.5,
) -> dict:
    """Fetch and parse a JSON object from a transit API URL with retries."""
    return _core_fetch_json(
        url,
        timeout=timeout,
        headers={"User-Agent": BROWSER_USER_AGENT},
        retries=retries,
        retry_delay=retry_delay,
        expect_type=dict,
    )
