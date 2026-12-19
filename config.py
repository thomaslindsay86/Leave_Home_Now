"""Shared configuration for Windows desktop, Raspberry Pi 3 B+, and Pico 2."""

import os

from core.models import ResolvedStop, RouteConfig

# Semantic Versioning 2.0.0 (MAJOR.MINOR.PATCH)
APP_VERSION = "0.1.1"


def _join_path(base: str, filename: str) -> str:
    """Join a directory string and filename without requiring pathlib."""
    if not base:
        return filename
    if "\\" in base and "/" not in base:
        sep = "\\"
    else:
        sep = "/"
    return base.rstrip("/\\") + sep + filename


def _detect_base_dir() -> str:
    """Return the folder containing config.py, falling back to cwd on MicroPython."""
    file_path = globals().get("__file__", "")
    if "/" in file_path:
        return file_path.rsplit("/", 1)[0] or os.getcwd()
    if "\\" in file_path:
        return file_path.rsplit("\\", 1)[0] or os.getcwd()
    return os.getcwd()


BASE_DIR = _detect_base_dir()

STOP_CACHE_PATH = _join_path(BASE_DIR, "stop_cache.json")
EPAPER_PREVIEW_PATH = _join_path(BASE_DIR, "epaper_preview.png")
PICO_PREVIEW_PATH = _join_path(BASE_DIR, "pico_epaper_preview.png")

DEFAULT_DISPLAY_MODE = "hdmi"
MIN_BUSES_TO_DISPLAY = 5
MAX_BUSES_TO_DISPLAY = 6

HDMI_REFRESH_SECONDS = 30
EPAPER_REFRESH_SECONDS = 60
HTTP_TIMEOUT_SECONDS = 8.0

HDMI_WINDOW_WIDTH = 1280
HDMI_WINDOW_HEIGHT = 720
EPAPER_WIDTH = 800
EPAPER_HEIGHT = 480

KMB_API_BASE = "https://data.etabus.gov.hk/v1/transport/kmb"
CITYBUS_API_BASE = "https://rt.data.gov.hk/v2/transport/citybus"
GMB_API_BASE = "https://data.etagmb.gov.hk"

HK_ISLAND_KEYWORDS = (
    "KENNEDY TOWN",
    "CENTRAL",
    "MACAU",
    "MACAO",
    "POKFIELD",
    "WAH FU",
    "BELCHER",
    "HONG KONG",
)

DESTINATION_CWB = "Causeway Bay"
DESTINATION_PP3 = "Pacific Place 3"

TRACKED_ROUTES = (
    RouteConfig(
        route="113",
        operators=("KMB", "CTB"),
        stop_label="Oi Man Estate",
        stop_keyword="OI MAN",
        destinations={DESTINATION_PP3: 17},
        service_hours=(6, 24),
        fallback_headway_min=15,
    ),
    RouteConfig(
        route="182",
        operators=("KMB", "CTB"),
        stop_label="Oi Man Estate",
        stop_keyword="OI MAN",
        destinations={DESTINATION_CWB: 10, DESTINATION_PP3: 17},
        service_hours=(6, 24),
        fallback_headway_min=15,
    ),
    RouteConfig(
        route="N182",
        operators=("KMB", "CTB"),
        stop_label="Oi Man Estate",
        stop_keyword="OI MAN",
        destinations={DESTINATION_CWB: 10, DESTINATION_PP3: 16},
        service_hours=(0, 6),
        fallback_headway_min=30,
    ),
    RouteConfig(
        route="103",
        operators=("KMB", "CTB"),
        stop_label="Ho Man Tin Hill Rd",
        stop_keyword="HO MAN TIN HILL",
        destinations={DESTINATION_CWB: 11, DESTINATION_PP3: 19},
        service_hours=(6, 24),
        fallback_headway_min=20,
    ),
    RouteConfig(
        route="170",
        operators=("KMB", "CTB"),
        stop_label="Oi Man Estate",
        stop_keyword="OI MAN",
        destinations={DESTINATION_CWB: 10},
        service_hours=(6, 24),
        fallback_headway_min=20,
    ),
)

# Pre-resolved stop IDs so Pico 2 skips downloading KMB's large /stop catalogue.
_CTB_OI_MAN_ID = "001581"
_CTB_OI_MAN_NAME = "Oi Man Estate, Princess Margaret Road"
_KMB_OI_MAN_ID = "7CD8F96A087CDDF2"
_KMB_OI_MAN_NAME = "OI MAN ESTATE"

DEFAULT_RESOLVED_STOPS = {
    "CTB:103:HO MAN TIN HILL": ResolvedStop(
        "CTB", "103", "I", "001633", "Ho Man Tin Hill Road, Wylie Road"
    ),
    "CTB:113:OI MAN": ResolvedStop("CTB", "113", "I", _CTB_OI_MAN_ID, _CTB_OI_MAN_NAME),
    "CTB:170:OI MAN": ResolvedStop("CTB", "170", "I", _CTB_OI_MAN_ID, _CTB_OI_MAN_NAME),
    "CTB:182:OI MAN": ResolvedStop("CTB", "182", "I", _CTB_OI_MAN_ID, _CTB_OI_MAN_NAME),
    "CTB:N182:OI MAN": ResolvedStop("CTB", "N182", "I", _CTB_OI_MAN_ID, _CTB_OI_MAN_NAME),
    "KMB:103:HO MAN TIN HILL": ResolvedStop(
        "KMB", "103", "O", "6878FAB7D0006FEF", "HO MAN TIN HILL ROAD"
    ),
    "KMB:113:OI MAN": ResolvedStop("KMB", "113", "O", _KMB_OI_MAN_ID, _KMB_OI_MAN_NAME),
    "KMB:170:OI MAN": ResolvedStop("KMB", "170", "O", _KMB_OI_MAN_ID, _KMB_OI_MAN_NAME),
    "KMB:182:OI MAN": ResolvedStop("KMB", "182", "O", _KMB_OI_MAN_ID, _KMB_OI_MAN_NAME),
    "KMB:N182:OI MAN": ResolvedStop("KMB", "N182", "O", _KMB_OI_MAN_ID, _KMB_OI_MAN_NAME),
}

# Raspberry Pi Pico 2 (SPI0) wiring for Waveshare 4.26" e-Paper HAT.
PICO_SPI_ID = 0
PICO_SPI_BAUDRATE = 4000000
PICO_PIN_SCK = 18
PICO_PIN_MOSI = 19
PICO_PIN_CS = 9
PICO_PIN_DC = 8
PICO_PIN_RST = 15
PICO_PIN_BUSY = 13

# Optional defaults for Pico 2 W; prefer putting real values in wifi_secrets.py.
WIFI_SSID = ""
WIFI_PASSWORD = ""
