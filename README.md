# Leave Home Now — Hong Kong Bus Arrival Tracker

A **single unified Python codebase** showing the next 5–6 buses heading toward **Hong Kong Island** from **Oi Man Estate** (Princess Margaret Road) and **Ho Man Tin Hill Road** (Wylie Road).

Reusable display buffers, bitmap fonts, display profiles, SSD16xx e-Paper drivers, Pillow helpers, color palettes, and time formatting now come from [`shared_ui_lib`](../Shared_UI_Lib/API_REFERENCE.md).

It runs across all three target environments without duplicating business logic:
1. **Windows / Desktop** (CPython 3.10+) — testing with HDMI colour window, Pi e-Paper preview, or Pico 2 framebuffer preview.
2. **Raspberry Pi 3 B+** (CPython 3.10+) — HDMI monitor or Waveshare 4.26" e-Paper HAT (SPI).
3. **Raspberry Pi Pico 2 W** (MicroPython / RP2350) — Waveshare 4.26" e-Paper HAT (SPI0) using the exact same `config.py`, `core/`, and `shared_ui_lib` modules.

## Tracked Routes & Destinations

| Route | Operators | Boarding Stop | Causeway Bay | Pacific Place 3 |
| :--- | :--- | :--- | :---: | :---: |
| **113** | KMB / Citybus | Oi Man Estate | — | Est. arrival |
| **182** | KMB / Citybus | Oi Man Estate | Est. arrival | Est. arrival |
| **N182** | KMB / Citybus | Oi Man Estate | Est. arrival | Est. arrival |
| **103** | KMB / Citybus | Ho Man Tin Hill Rd | Est. arrival | Est. arrival |
| **170** | KMB / Citybus | Oi Man Estate | Est. arrival | — |

## Project Layout

```text
Leave_Home_Now/
├── main.py                  # Auto-detects MicroPython (Pico 2) vs CPython (PC / Pi)
├── config.py                # Routes, travel times, default stops, Pico SPI pins
├── requirements.txt         # shared-ui-lib @ v0.1.0 + Pillow
├── core/                    # Shared across Windows, Pi 3 B+, and Pico 2
│   ├── compat.py            # CPython/MicroPython bridge (uses shared_ui_lib.core.formatting)
│   ├── models.py            # Lightweight __slots__ domain models
│   ├── http_client.py       # urllib (CPython) / urequests (MicroPython) with retry
│   ├── providers.py         # KMB, Citybus, and GMB API clients
│   ├── stop_resolver.py     # Cache -> config defaults -> live API lookup
│   └── tracker.py           # Concurrent (CPython) / sequential (Pico) merge & fallback
├── drivers/                 # MicroPython hardware helpers (Pico 2)
│   └── pico_wifi.py         # Wi-Fi connection & NTP clock sync
├── views/
│   ├── base.py              # Shared DisplayView interface & formatters
│   ├── pico_epaper_view.py  # 800x480 1-bit MONO_HMSB view via shared_ui_lib SSD16xxAdapter
│   ├── epaper_view.py       # 800x480 Pillow view via shared_ui_lib PillowAdapter
│   ├── hdmi_view.py         # 1280x720 tkinter colour display (HEX_DARK_PALETTE)
│   ├── tk_helpers.py        # Shared CPython Tkinter refresh & preview helpers
│   └── __init__.py          # Lazy VIEW_REGISTRY and create_view()
└── tests/                   # Offline unittest suite + MicroPython AST checks
```

## Setup (Windows & Raspberry Pi)

- **Windows (local dev):**
  ```powershell
  py -m pip install -e C:\Users\txl50\OneDrive\code\Shared_UI_Lib
  ```
- **Raspberry Pi (pinned from GitHub):**
  ```bash
  pip install -r requirements.txt
  ```

## 1. Running on Windows / Desktop

```bash
py main.py --mode hdmi
py main.py --mode epaper --once --preview
py main.py --mode pico_epaper --once --preview
```

## 2. Running on Raspberry Pi 3 B+

1. Enable SPI (`sudo raspi-config` → **Interfacing Options** → **SPI** → **Yes** → Reboot).
2. Install dependencies:
   ```bash
   sudo apt-get update
   sudo apt-get install -y python3-pil python3-numpy python3-spidev python3-lgpio
   pip install -r requirements.txt
   git clone https://github.com/waveshare/e-Paper.git
   cd e-Paper/RaspberryPi_JetsonNano/python && pip3 install .
   ```
3. Run:
   ```bash
   python3 main.py --mode epaper
   # or for HDMI:
   python3 main.py --mode hdmi --fullscreen
   ```

## 3. Running on Raspberry Pi Pico 2 W (MicroPython)

> **Note:** Live API polling requires a **Pico 2 W** (for Wi-Fi). On a non-W Pico 2, the app still runs cleanly and falls back to timetable estimates (`EST`).

### Default SPI0 Wiring (`config.py`)

| e-Paper Pin | Pico 2 GPIO | Physical Pin |
| :--- | :--- | :--- |
| VCC | 3V3 (OUT) | 36 |
| GND | GND | 38 |
| CLK / SCK | GP18 | 24 |
| DIN / MOSI | GP19 | 25 |
| CS | GP9 | 12 |
| DC | GP8 | 11 |
| RST | GP15 | 20 |
| BUSY | GP13 | 17 |

### Deployment Steps
1. Flash the latest **MicroPython** firmware for Raspberry Pi Pico 2 W.
2. Create `wifi_secrets.py` on the Pico (do **not** commit credentials):
   ```python
   WIFI_SSID = "your-wifi-name"
   WIFI_PASSWORD = "your-wifi-password"
   ```
3. Copy the needed `shared_ui_lib` modules into `/lib/shared_ui_lib/`:
   - `__init__.py`
   - `core/` (`__init__.py`, `formatting.py`, `palette.py`, `scheduler.py`)
   - `assets/` (`__init__.py`, `font_5x7.py`)
   - `drivers/` (`__init__.py`, `base.py`, `profiles.py`, `epd_ssd16xx.py`, `mpy_framebuf.py`)
4. Copy these project files/folders to the Pico root (via Thonny or `mpremote`):
   - `main.py`, `config.py`, `wifi_secrets.py`
   - `core/` (`__init__.py`, `compat.py`, `models.py`, `http_client.py`, `providers.py`, `stop_resolver.py`, `tracker.py`)
   - `drivers/` (`__init__.py`, `pico_wifi.py`)
   - `views/` (`__init__.py`, `base.py`, `pico_epaper_view.py`)
5. Reset the Pico — `main.py` automatically detects MicroPython, connects Wi-Fi, syncs the clock via NTP, and refreshes the 800×480 e-Paper display every 60 seconds.

## Running Unit Tests

```bash
py -m unittest discover -s tests -v
```

## Versioning

This project follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html) (`MAJOR.MINOR.PATCH`). Current version: **`0.1.1`** (defined as `APP_VERSION` in `config.py`).
