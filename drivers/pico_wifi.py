"""Wi-Fi connection and NTP clock sync helpers for Raspberry Pi Pico 2 W."""

import time

import config
from core.compat import log_info, log_warning

_LOG_NAME = "drivers.pico_wifi"


def load_wifi_credentials() -> tuple:
    """Load (ssid, password) from wifi_secrets.py if present, else config.py."""
    try:
        import wifi_secrets

        ssid = getattr(wifi_secrets, "WIFI_SSID", "")
        password = getattr(wifi_secrets, "WIFI_PASSWORD", "")
        return str(ssid), str(password)
    except ImportError:
        return str(config.WIFI_SSID), str(config.WIFI_PASSWORD)


def connect_wifi(timeout_seconds: int = 15) -> bool:
    """Connect Pico 2 W to Wi-Fi; returns False cleanly if unavailable."""
    ssid, password = load_wifi_credentials()
    if not ssid:
        log_warning(_LOG_NAME, "No WIFI_SSID configured; running offline estimates.")
        return False

    try:
        import network
    except ImportError:
        log_warning(_LOG_NAME, "network module unavailable (Pico 2 W required for Wi-Fi).")
        return False

    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected():
        log_info(_LOG_NAME, "Wi-Fi already connected: %s" % wlan.ifconfig()[0])
        return True

    log_info(_LOG_NAME, "Connecting to Wi-Fi '%s'..." % ssid)
    wlan.connect(ssid, password)

    deadline = time.time() + timeout_seconds
    while not wlan.isconnected() and time.time() < deadline:
        time.sleep(0.5)

    if wlan.isconnected():
        log_info(_LOG_NAME, "Wi-Fi connected: %s" % wlan.ifconfig()[0])
        return True

    log_warning(_LOG_NAME, "Wi-Fi connection timed out.")
    return False


def sync_ntp_clock() -> bool:
    """Synchronize the Pico RTC via NTP so HK local timestamps are accurate."""
    try:
        import ntptime

        ntptime.settime()
        log_info(_LOG_NAME, "NTP clock synchronized.")
        return True
    except (ImportError, OSError) as exc:
        log_warning(_LOG_NAME, "NTP sync failed: %s" % exc)
        return False
