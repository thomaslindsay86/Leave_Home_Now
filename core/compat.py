"""Platform compatibility bridge delegating to shared_pi_core.runtime."""

from shared_pi_core.runtime.clock import Timestamp as _BaseTimestamp
from shared_pi_core.runtime.compat import (
    IS_MICROPYTHON,
    collect_garbage,
    file_exists,
    log_info,
    log_warning,
    read_text,
    write_text,
)

HK_UTC_OFFSET_SECONDS = 8 * 3600
_HK_TZ_HOURS = 8


class Timestamp(_BaseTimestamp):
    """Hong Kong local time (UTC+8) Timestamp subclassing shared_pi_core's Timestamp."""

    __slots__ = ()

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
        base = _BaseTimestamp.from_local(
            year, month, day, hour, minute, second, tz_offset_hours=_HK_TZ_HOURS
        )
        return cls(
            base.year,
            base.month,
            base.day,
            base.hour,
            base.minute,
            base.second,
            base.epoch_utc,
            base.tz_offset_seconds,
        )

    @classmethod
    def from_unix_utc(cls, unix_utc: int, tz_offset_hours: int = _HK_TZ_HOURS):
        """Build a Hong Kong local Timestamp from integer Unix UTC seconds."""
        base = _BaseTimestamp.from_unix_utc(unix_utc, tz_offset_hours=tz_offset_hours)
        return cls(
            base.year,
            base.month,
            base.day,
            base.hour,
            base.minute,
            base.second,
            base.epoch_utc,
            base.tz_offset_seconds,
        )

    @classmethod
    def now_hk(cls):
        """Return the current Hong Kong local time."""
        base = _BaseTimestamp.now(tz_offset_hours=_HK_TZ_HOURS)
        return cls(
            base.year,
            base.month,
            base.day,
            base.hour,
            base.minute,
            base.second,
            base.epoch_utc,
            base.tz_offset_seconds,
        )

    @classmethod
    def parse_iso(cls, raw, default_tz_offset_hours: int = _HK_TZ_HOURS):
        """Parse an ISO-8601 timestamp string into Hong Kong local time, or None."""
        base = _BaseTimestamp.parse_iso(raw, default_tz_offset_hours=default_tz_offset_hours)
        if base is None:
            return None
        return cls(
            base.year,
            base.month,
            base.day,
            base.hour,
            base.minute,
            base.second,
            base.epoch_utc,
            base.tz_offset_seconds,
        )

    def add_minutes(self, minutes: int):
        """Return a new Timestamp shifted forward or backward by minutes."""
        return Timestamp.from_unix_utc(self.epoch_utc + int(minutes) * 60)

    def __repr__(self) -> str:
        return "Timestamp(%04d-%02d-%02dT%02d:%02d:%02d+08:00)" % (
            self.year,
            self.month,
            self.day,
            self.hour,
            self.minute,
            self.second,
        )
