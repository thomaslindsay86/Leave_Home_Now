"""Platform compatibility layer shared by CPython and MicroPython (Pico 2)."""

import gc
import os
import sys
import time

from shared_ui_lib.core.formatting import format_hhmm, format_hms, unix_epoch_offset

IS_MICROPYTHON = sys.implementation.name == "micropython"
HK_UTC_OFFSET_SECONDS = 8 * 3600

if not IS_MICROPYTHON:
    import logging


def _days_from_civil(year: int, month: int, day: int) -> int:
    """Return days since 1970-01-01 using Howard Hinnant's civil calendar algorithm."""
    adj_year = year - (1 if month <= 2 else 0)
    era = adj_year // 400
    year_of_era = adj_year - era * 400
    shifted_month = month + (-3 if month > 2 else 9)
    day_of_year = (153 * shifted_month + 2) // 5 + day - 1
    day_of_era = (
        year_of_era * 365
        + year_of_era // 4
        - year_of_era // 100
        + day_of_year
    )
    return era * 146097 + day_of_era - 719468


def _civil_from_days(days_since_epoch: int) -> tuple:
    """Return (year, month, day) from days since 1970-01-01."""
    z = days_since_epoch + 719468
    era = z // 146097
    day_of_era = z - era * 146097
    year_of_era = (
        day_of_era
        - day_of_era // 1460
        + day_of_era // 36524
        - day_of_era // 146096
    ) // 365
    year = year_of_era + era * 400
    day_of_year = day_of_era - (
        365 * year_of_era + year_of_era // 4 - year_of_era // 100
    )
    mp = (5 * day_of_year + 2) // 153
    day = day_of_year - (153 * mp + 2) // 5 + 1
    month = mp + (3 if mp < 10 else -9)
    year = year + (1 if month <= 2 else 0)
    return year, month, day


def _epoch_offset_seconds() -> int:
    """Return offset to convert time.time() on this runtime to 1970 Unix epoch."""
    return unix_epoch_offset()


class Timestamp:
    """Lightweight Hong Kong local time (UTC+8) value without datetime."""

    __slots__ = ("year", "month", "day", "hour", "minute", "second", "epoch_utc")

    def __init__(
        self,
        year: int,
        month: int,
        day: int,
        hour: int,
        minute: int,
        second: int,
        epoch_utc: int,
    ) -> None:
        self.year = year
        self.month = month
        self.day = day
        self.hour = hour
        self.minute = minute
        self.second = second
        self.epoch_utc = epoch_utc

    @classmethod
    def from_hk(
        cls,
        year: int,
        month: int,
        day: int,
        hour: int = 0,
        minute: int = 0,
        second: int = 0,
    ):
        """Build a Timestamp from Hong Kong local calendar fields (UTC+8)."""
        local_days = _days_from_civil(year, month, day)
        local_epoch = local_days * 86400 + hour * 3600 + minute * 60 + second
        return cls(
            year,
            month,
            day,
            hour,
            minute,
            second,
            local_epoch - HK_UTC_OFFSET_SECONDS,
        )

    @classmethod
    def from_unix_utc(cls, unix_utc: int):
        """Build a Hong Kong local Timestamp from integer Unix UTC seconds."""
        hk_seconds = int(unix_utc) + HK_UTC_OFFSET_SECONDS
        days = hk_seconds // 86400
        rem = hk_seconds - days * 86400
        hour = rem // 3600
        rem = rem - hour * 3600
        minute = rem // 60
        second = rem - minute * 60
        year, month, day = _civil_from_days(days)
        return cls(year, month, day, hour, minute, second, int(unix_utc))

    @classmethod
    def now_hk(cls):
        """Return the current Hong Kong local time."""
        unix_utc = int(time.time()) + _epoch_offset_seconds()
        return cls.from_unix_utc(unix_utc)

    @classmethod
    def parse_iso(cls, raw):
        """Parse an ISO-8601 timestamp string into Hong Kong local time, or None."""
        if not raw or not isinstance(raw, str):
            return None
        text = raw.strip()
        if "T" not in text:
            return None
        try:
            date_part, rest = text.split("T", 1)
            y_str, m_str, d_str = date_part.split("-")
            year, month, day = int(y_str), int(m_str), int(d_str)
            time_part, offset_seconds = _split_time_and_offset(rest)
            if "." in time_part:
                time_part = time_part.split(".", 1)[0]
            h_str, min_str, s_str = time_part.split(":")
            hour, minute, second = int(h_str), int(min_str), int(s_str)
        except (ValueError, IndexError):
            return None

        if not (1 <= month <= 12 and 1 <= day <= 31 and 0 <= hour <= 23):
            return None
        if not (0 <= minute <= 59 and 0 <= second <= 59):
            return None

        local_days = _days_from_civil(year, month, day)
        if _civil_from_days(local_days) != (year, month, day):
            return None
        wall_epoch = local_days * 86400 + hour * 3600 + minute * 60 + second
        return cls.from_unix_utc(wall_epoch - offset_seconds)

    def add_minutes(self, minutes: int):
        """Return a new Timestamp shifted forward or backward by minutes."""
        return Timestamp.from_unix_utc(self.epoch_utc + int(minutes) * 60)

    def seconds_since(self, other) -> int:
        """Return signed seconds elapsed from other until self."""
        return self.epoch_utc - other.epoch_utc

    def minute_key(self) -> int:
        """Return integer minute bucket for deduplication."""
        return self.epoch_utc // 60

    def format_hm(self) -> str:
        """Return HH:MM string."""
        return format_hhmm(self.hour, self.minute)

    def format_hms(self) -> str:
        """Return HH:MM:SS string."""
        return format_hms(self.hour, self.minute, self.second)

    def __eq__(self, other) -> bool:
        if not isinstance(other, Timestamp):
            return False
        return self.epoch_utc == other.epoch_utc

    def __lt__(self, other) -> bool:
        return self.epoch_utc < other.epoch_utc

    def __le__(self, other) -> bool:
        return self.epoch_utc <= other.epoch_utc

    def __hash__(self) -> int:
        return hash(self.epoch_utc)

    def __repr__(self) -> str:
        return "Timestamp(%04d-%02d-%02dT%02d:%02d:%02d+08:00)" % (
            self.year,
            self.month,
            self.day,
            self.hour,
            self.minute,
            self.second,
        )


def _split_time_and_offset(rest: str) -> tuple:
    """Split ISO time fragment into (time_str, utc_offset_seconds)."""
    if rest.endswith("Z") or rest.endswith("z"):
        return rest[:-1], 0
    for sign, marker in ((1, "+"), (-1, "-")):
        idx = rest.find(marker)
        if idx != -1:
            time_part = rest[:idx]
            off_part = rest[idx + 1 :]
            if ":" in off_part:
                oh_str, om_str = off_part.split(":", 1)
                return time_part, sign * (int(oh_str) * 3600 + int(om_str) * 60)
            if len(off_part) == 4:
                return time_part, sign * (int(off_part[:2]) * 3600 + int(off_part[2:]) * 60)
            return time_part, sign * int(off_part) * 3600
    # Treat naive timestamps from HK transit APIs as Hong Kong local time.
    return rest, HK_UTC_OFFSET_SECONDS


def log_info(name: str, message: str) -> None:
    """Log an informational message using logging on CPython or print on MicroPython."""
    if IS_MICROPYTHON:
        print("[INFO] %s: %s" % (name, message))
    else:
        logging.getLogger(name).info("%s", message)


def log_warning(name: str, message: str) -> None:
    """Log a warning message using logging on CPython or print on MicroPython."""
    if IS_MICROPYTHON:
        print("[WARNING] %s: %s" % (name, message))
    else:
        logging.getLogger(name).warning("%s", message)


def file_exists(path: str) -> bool:
    """Return True when path exists on disk/flash without relying on pathlib."""
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def read_text(path: str) -> str:
    """Read UTF-8 text from a file path string."""
    if IS_MICROPYTHON:
        with open(path, "r") as handle:
            return handle.read()
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def write_text(path: str, content: str) -> None:
    """Write UTF-8 text to a file path string, creating parent folders on CPython."""
    if "/" in path or "\\" in path:
        sep = "/" if path.rfind("/") >= path.rfind("\\") else "\\"
        parent = path.rsplit(sep, 1)[0]
        if parent and not file_exists(parent):
            try:
                os.mkdir(parent)
            except OSError:
                pass
    if IS_MICROPYTHON:
        with open(path, "w") as handle:
            handle.write(content)
        return
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def collect_garbage() -> None:
    """Trigger garbage collection on MicroPython to keep Pico 2 RAM free."""
    if IS_MICROPYTHON:
        gc.collect()
