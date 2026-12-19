# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-19

### Added
- Hong Kong bus arrival tracking toward Hong Kong Island for routes **113**, **182**, **N182**, **103**, and **170** departing **Oi Man Estate** and **Ho Man Tin Hill Road** (Wylie Road).
- Estimated arrival times for **Causeway Bay** and **Pacific Place 3** based on configurable cross-harbour travel times in `config.py`.
- Public API clients for **KMB** (`data.etabus.gov.hk`), **Citybus** (`rt.data.gov.hk`), and **Green Minibus (GMB)** (`data.etagmb.gov.hk`), distinguishing `LIVE` GPS data from scheduled/estimated (`EST`) arrivals.
- Retry handling and browser `User-Agent` header in `core/http_client.py` to handle intermittent HTTP 403/5xx responses from transit APIs.
- Extensible `DisplayView` architecture and lazy `VIEW_REGISTRY` with three views:
  - `hdmi`: 1280×720 high-contrast colour `tkinter` window (fullscreen toggle with `F11`).
  - `epaper`: 800×480 1-bit monochrome `Pillow` view for Waveshare 4.26" e-Paper HAT on Raspberry Pi 3 B+ (plus desktop preview window and `epaper_preview.png`).
  - `pico_epaper`: 800×480 1-bit framebuffer view using a pure-Python 5×7 bitmap font for Raspberry Pi Pico 2 W (MicroPython) with desktop preview support.
- Unified CPython + MicroPython codebase via `core/compat.py`, pre-resolved stop IDs in `config.py` (`DEFAULT_RESOLVED_STOPS`), Wi-Fi/NTP helper (`drivers/pico_wifi.py`), and SSD1677 SPI driver (`drivers/epd4in26_mpy.py`).
- Offline `unittest` suite including static MicroPython AST compatibility checks.
- Initial Semantic Versioning 2.0.0 support (`APP_VERSION = "0.1.0"` and `main.py --version`).
