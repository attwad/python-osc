"""Parsing and conversion of NTP dates contained in datagrams."""

import datetime
import struct
import time
from typing import NamedTuple

#: 63 zero bits followed by a one in the least significant bit, meaning "immediately."
IMMEDIATELY = struct.pack(">Q", 1)

# timetag * (1 / 2 ** 32) == l32bits + (r32bits / 1 ** 32)
_NTP_TIMESTAMP_TO_SECONDS: float = 1.0 / (1 << 32)
_SECONDS_TO_NTP_TIMESTAMP: float = float(1 << 32)

# From NTP lib.
_SYSTEM_EPOCH = datetime.date(*time.gmtime(0)[0:3])
_NTP_EPOCH = datetime.date(1900, 1, 1)
# _NTP_DELTA is 2208988800
_NTP_DELTA = (_SYSTEM_EPOCH - _NTP_EPOCH).days * 24 * 3600


class Timestamp(NamedTuple):
    seconds: int
    fraction: int


class NtpError(Exception):
    """Base class for ntp module errors."""


def parse_timestamp(timestamp: int) -> Timestamp:
    """Parse NTP timestamp as Timetag."""
    seconds = timestamp >> 32
    fraction = timestamp & 0xFFFFFFFF
    return Timestamp(seconds, fraction)


def ntp_to_system_time(timestamp: bytes) -> float:
    """Convert a NTP timestamp to system time in seconds."""
    try:
        raw_seconds, raw_fraction = struct.unpack(">II", timestamp)
    except (struct.error, TypeError) as e:
        raise NtpError(e) from e
    seconds: int = raw_seconds
    fraction: int = raw_fraction
    return (seconds - _NTP_DELTA) + fraction * _NTP_TIMESTAMP_TO_SECONDS


def system_time_to_ntp(seconds: float) -> bytes:
    """Convert a system time in seconds to NTP timestamp."""
    if isinstance(seconds, bool):
        raise NtpError(f"Expected numeric timestamp, got {seconds!r}")
    try:
        whole_seconds, fractional_seconds = divmod(seconds, 1)
        ntp_seconds = int(whole_seconds) + _NTP_DELTA
        ntp_fraction = int(fractional_seconds * _SECONDS_TO_NTP_TIMESTAMP)
        if ntp_fraction == 1 << 32:
            ntp_seconds += 1
            ntp_fraction = 0
        return struct.pack(">II", ntp_seconds, ntp_fraction)
    except (TypeError, ValueError, OverflowError, struct.error) as e:
        raise NtpError(e) from e


def ntp_time_to_system_epoch(seconds: float) -> float:
    """Convert a NTP time in seconds to system time in seconds."""
    return seconds - _NTP_DELTA


def system_time_to_ntp_epoch(seconds: float) -> float:
    """Convert a system time in seconds to NTP time in seconds."""
    return seconds + _NTP_DELTA
