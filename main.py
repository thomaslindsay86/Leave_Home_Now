"""Unified entry point for Windows desktop, Raspberry Pi 3 B+, and Pico 2."""

from config import (
    APP_VERSION,
    DEFAULT_DISPLAY_MODE,
    EPAPER_REFRESH_SECONDS,
    HDMI_REFRESH_SECONDS,
    TRACKED_ROUTES,
)
from core.compat import IS_MICROPYTHON
from core.providers import CitybusProvider, GMBProvider, KMBProvider
from core.stop_resolver import StopResolver
from core.tracker import BusTracker
from views import VIEW_REGISTRY, create_view


def build_tracker() -> BusTracker:
    """Create the shared providers, stop resolver, and BusTracker."""
    providers = {
        "KMB": KMBProvider(),
        "CTB": CitybusProvider(),
        "GMB": GMBProvider(),
    }
    resolver = StopResolver(providers=providers)
    return BusTracker(
        routes=TRACKED_ROUTES,
        providers=providers,
        resolver=resolver,
    )


def run_pico() -> int:
    """Run the tracker automatically on Raspberry Pi Pico 2 (MicroPython)."""
    from drivers.pico_wifi import connect_wifi, sync_ntp_clock

    if connect_wifi():
        sync_ntp_clock()

    tracker = build_tracker()
    view = create_view("pico_epaper")
    try:
        view.run(tracker.get_arrival_board, refresh_seconds=EPAPER_REFRESH_SECONDS)
    finally:
        view.close()
    return 0


def parse_args(argv=None):
    """Parse CLI options when running on CPython (Windows / Raspberry Pi 3 B+)."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Display real-time Hong Kong bus arrivals toward Hong Kong Island."
    )
    parser.add_argument(
        "--version",
        action="version",
        version="Leave Home Now %s" % APP_VERSION,
    )
    parser.add_argument(
        "--mode",
        choices=sorted(VIEW_REGISTRY),
        default=DEFAULT_DISPLAY_MODE,
        help="Output display mode (default: hdmi).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Fetch and render once, then exit.",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="In epaper/pico_epaper mode, save preview PNG and open preview window.",
    )
    parser.add_argument(
        "--fullscreen",
        action="store_true",
        help="In hdmi mode, open directly in fullscreen.",
    )
    parser.add_argument(
        "--refresh",
        type=int,
        default=None,
        help="Refresh interval in seconds.",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    """Auto-detect MicroPython vs CPython and start the appropriate display."""
    if IS_MICROPYTHON:
        return run_pico()

    import logging

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)
    tracker = build_tracker()

    if args.mode == "epaper":
        refresh_seconds = args.refresh or EPAPER_REFRESH_SECONDS
        view = create_view(
            "epaper",
            preview_only=args.preview,
            show_window=args.preview,
            once=args.once,
        )
    elif args.mode == "pico_epaper":
        refresh_seconds = args.refresh or EPAPER_REFRESH_SECONDS
        view = create_view(
            "pico_epaper",
            preview_only=True,
            show_window=args.preview,
            once=args.once,
        )
    else:
        refresh_seconds = args.refresh or HDMI_REFRESH_SECONDS
        view = create_view("hdmi", fullscreen=args.fullscreen, once=args.once)

    try:
        view.run(tracker.get_arrival_board, refresh_seconds=refresh_seconds)
    finally:
        view.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
