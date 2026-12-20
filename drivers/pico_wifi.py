"""Wi-Fi connection and NTP clock sync helpers delegating to shared_pi_core.net.wifi."""

from shared_pi_core.net.wifi import (
    connect_wifi as _core_connect_wifi,
    load_wifi_credentials as _core_load_wifi_credentials,
    sync_ntp_clock,
)

import config


def load_wifi_credentials() -> tuple:
    """Load (ssid, password) from wifi_secrets.py/secrets.py if present, else config.py."""
    return _core_load_wifi_credentials(
        config_module=config,
        secret_modules=("wifi_secrets", "secrets"),
    )


def connect_wifi(timeout_seconds: int = 15) -> bool:
    """Connect Pico 2 W to Wi-Fi; returns False cleanly if unavailable."""
    ssid, password = load_wifi_credentials()
    return _core_connect_wifi(
        ssid=ssid,
        password=password,
        timeout_s=timeout_seconds,
        config_module=config,
    )
