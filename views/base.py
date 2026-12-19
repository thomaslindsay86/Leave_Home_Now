"""Base view interface and shared display formatting helpers."""

from config import DESTINATION_CWB, DESTINATION_PP3

# Shared 800x480 e-Paper layout coordinates used by both Pi and Pico views.
EPAPER_HEADER_H = 54
EPAPER_COL_HEADER_Y = 70
EPAPER_HEADER_LINE_Y = 86
EPAPER_ROW_TOP = 88
EPAPER_ROW_HEIGHT = 60
EPAPER_FOOTER_LINE_Y = 449
EPAPER_FOOTER_Y = 464

COL_ROUTE_X = 16
COL_STOP_X = 132
COL_CWB_CENTER_X = 515
COL_PP3_CENTER_X = 625
COL_DATA_CENTER_X = 740


def format_epaper_footer(board, max_len: int = 74) -> str:
    """Return footer status text for 800x480 monochrome e-Paper displays."""
    if board.warnings:
        return ("Notice: %s" % board.warnings[0])[:max_len]
    return "Updated %s | LIVE=GPS  EST=Scheduled / Estimate" % board.generated_at.format_hm()


def format_countdown(minutes: int) -> str:
    """Format minutes until departure for large distance-readable displays."""
    return "DUE" if minutes <= 0 else "%d min" % minutes


def format_clock(ts) -> str:
    """Format a Timestamp as HH:MM, or an em-dash if not served."""
    return ts.format_hm() if ts is not None else "\u2014"


class FormattedRow:
    """Pre-formatted text values for one bus arrival row across display types."""

    __slots__ = (
        "route",
        "operator",
        "stop_label",
        "countdown",
        "departure_clock",
        "cwb_clock",
        "pp3_clock",
        "status_label",
        "is_live",
        "is_soon",
    )

    def __init__(
        self,
        route: str,
        operator: str,
        stop_label: str,
        countdown: str,
        departure_clock: str,
        cwb_clock: str,
        pp3_clock: str,
        status_label: str,
        is_live: bool,
        is_soon: bool,
    ) -> None:
        self.route = route
        self.operator = operator
        self.stop_label = stop_label
        self.countdown = countdown
        self.departure_clock = departure_clock
        self.cwb_clock = cwb_clock
        self.pp3_clock = pp3_clock
        self.status_label = status_label
        self.is_live = is_live
        self.is_soon = is_soon


def format_arrival_row(arrival) -> FormattedRow:
    """Convert a BusArrival domain object into display-ready strings."""
    return FormattedRow(
        route=arrival.route,
        operator=arrival.operator,
        stop_label=arrival.stop_label,
        countdown=format_countdown(arrival.minutes_until),
        departure_clock=format_clock(arrival.departure_time),
        cwb_clock=format_clock(arrival.eta_for(DESTINATION_CWB)),
        pp3_clock=format_clock(arrival.eta_for(DESTINATION_PP3)),
        status_label="LIVE" if arrival.is_live else "EST",
        is_live=arrival.is_live,
        is_soon=arrival.minutes_until <= 5,
    )


class DisplayView:
    """Base class for output displays (HDMI, e-Paper, Pico e-Paper, future screens)."""

    def render(self, board) -> None:
        """Draw the given ArrivalBoard onto the target display."""
        raise NotImplementedError("Subclasses must implement render()")

    def run(self, fetch_board, refresh_seconds: int) -> None:
        """Start the display refresh loop."""
        raise NotImplementedError("Subclasses must implement run()")

    def close(self) -> None:
        """Release display resources cleanly (optional override)."""
