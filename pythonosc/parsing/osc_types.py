"""Functions to get OSC types from datagrams and vice versa"""

import enum
import numbers
import struct
from datetime import UTC, datetime, timedelta
from typing import Final, NamedTuple

from pythonosc.parsing import ntp


class MidiPacket(NamedTuple):
    """A 4-byte OSC MIDI message ``(port_id, status, data1, data2)``."""

    port_id: int
    status: int
    data1: int
    data2: int


class Timetag(NamedTuple):
    """A 64-bit OSC timetag ``(time, fraction)``.

    ``time`` is a UTC :class:`datetime.datetime` truncated to whole seconds and
    ``fraction`` is the 32-bit NTP fractional second (``0..2**32 - 1``).
    """

    time: datetime
    fraction: int


class InfinitumType(enum.Enum):
    """Singleton type for the OSC 1.0/1.1 Infinitum / Impulse (``I``) argument."""

    INFINITUM = "INFINITUM"

    def __repr__(self) -> str:
        return "INFINITUM"

    def __str__(self) -> str:
        return "INFINITUM"


#: Sentinel representing an OSC 1.0/1.1 Infinitum / Impulse (``I``) argument.
INFINITUM: Final[InfinitumType] = InfinitumType.INFINITUM
#: Alias for :data:`INFINITUM` (OSC 1.1 refers to the ``I`` tag as Impulse).
IMPULSE: Final[InfinitumType] = INFINITUM

#: Accepted input types for :func:`write_timetag`.
TimetagValue = ntp.Timestamp | Timetag | tuple[datetime, int] | datetime | int | float

_NTP_EPOCH_DATETIME = datetime.combine(ntp._NTP_EPOCH, datetime.min.time())
_UINT32_MAX = (1 << 32) - 1


class ParseError(Exception):
    """Base exception for when a datagram parsing error occurs."""


class BuildError(Exception):
    """Base exception for when a datagram building error occurs."""


#: Constant for special NTP datagram sequences that represent an immediate time.
IMMEDIATELY = 0

# Datagram length in bytes for types that have a fixed size.
_INT_DGRAM_LEN = 4
_INT64_DGRAM_LEN = 8
_UINT64_DGRAM_LEN = 8
_FLOAT_DGRAM_LEN = 4
_DOUBLE_DGRAM_LEN = 8
_TIMETAG_DGRAM_LEN = 8
# Strings and blob dgram length is always a multiple of 4 bytes.
_STRING_DGRAM_PAD = 4
_BLOB_DGRAM_PAD = 4
_EMPTY_STR_DGRAM = b"\x00\x00\x00\x00"


def write_string(val: str) -> bytes:
    """Returns the OSC string equivalent of the given python string.

    Raises:
        BuildError: If the string could not be encoded or contains a NUL character.
    """
    try:
        dgram = val.encode("utf-8")  # Default, but better be explicit.
    except (UnicodeEncodeError, AttributeError) as e:
        raise BuildError(f"Incorrect string, could not encode {e}") from e
    if b"\x00" in dgram:
        raise BuildError("OSC strings cannot contain NUL characters")
    diff = _STRING_DGRAM_PAD - (len(dgram) % _STRING_DGRAM_PAD)
    dgram += b"\x00" * diff
    return dgram


def get_string(dgram: bytes, start_index: int) -> tuple[str, int]:
    """Get a python string from the datagram, starting at pos start_index.

    According to the specifications, a string is:
    "A sequence of non-null ASCII characters followed by a null,
    followed by 0-3 additional null characters to make the total number
    of bits a multiple of 32".

    Args:
      dgram: A datagram packet.
      start_index: An index where the string starts in the datagram.

    Returns:
      A tuple containing the string and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    if start_index < 0:
        raise ParseError("start_index < 0")
    try:
        # bytes.find scans in C, where a byte loop in Python costs ~70 ns per byte.
        end = dgram.find(0, start_index)
        if end == -1:
            raise ParseError("Datagram is too short")
        offset = end - start_index

        # OSC spec: "followed by a null, followed by 0-3 additional null characters
        # to make the total number of bits a multiple of 32"
        # This means the total length (including the first null) must be a multiple of 4.
        total_len = offset + 1
        if total_len % 4 != 0:
            total_len += 4 - (total_len % 4)

        if start_index + total_len > len(dgram):
            raise ParseError("Datagram is too short")

        data_str = dgram[start_index : start_index + offset]
        return data_str.decode("utf-8"), start_index + total_len
    except UnicodeDecodeError as error:
        raise ParseError(f"Could not decode OSC string: {error}") from error
    except (AttributeError, TypeError) as error:
        raise ParseError(f"Could not parse datagram {error}") from error


def write_int(val: int) -> bytes:
    """Returns the datagram for the given integer parameter value.

    Raises:
        BuildError: If the int could not be converted.
    """
    try:
        return struct.pack(">i", val)
    except struct.error as e:
        raise BuildError(f"Wrong argument value passed: {e}") from e


def get_int(dgram: bytes, start_index: int) -> tuple[int, int]:
    """Get a 32-bit big-endian two's complement integer from the datagram.

    Args:
      dgram: A datagram packet.
      start_index: An index where the integer starts in the datagram.

    Returns:
      A tuple containing the integer and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        if len(dgram) - start_index < _INT_DGRAM_LEN:
            raise ParseError("Datagram is too short")
        val: int = struct.unpack_from(">i", dgram, start_index)[0]
        return val, start_index + _INT_DGRAM_LEN
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e


def write_char(val: str) -> bytes:
    """Returns the datagram for the given ASCII character parameter value.

    An OSC ``c`` argument is a single ASCII character encoded in the lowest
    byte of a 32-bit big-endian integer.

    Raises:
        BuildError: If ``val`` is not a single ASCII character (``0 <= ord(val) <= 127``).
    """
    if not isinstance(val, str) or len(val) != 1 or not 0 <= ord(val) <= 127:
        raise BuildError(
            f"OSC char must be a single ASCII character (0..127), got {val!r}"
        )
    return struct.pack(">I", ord(val))


def get_char(dgram: bytes, start_index: int) -> tuple[str, int]:
    """Get an ASCII character, sent as 32 bits, from the datagram.

    The character is in the lowest byte of a 32-bit big-endian integer.

    Args:
      dgram: A datagram packet.
      start_index: An index where the character starts in the datagram.

    Returns:
      A tuple containing the character as a one-character string and the new
      end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    val, index = get_int(dgram, start_index)
    return chr(val & 0xFF), index


def write_int64(val: int) -> bytes:
    """Returns the datagram for the given 64-bit big-endian signed parameter value.

    Raises:
        BuildError: If the int64 could not be converted.
    """
    try:
        return struct.pack(">q", val)
    except struct.error as e:
        raise BuildError(f"Wrong argument value passed: {e}") from e


def get_int64(dgram: bytes, start_index: int) -> tuple[int, int]:
    """Get a 64-bit big-endian signed integer from the datagram.

    Args:
      dgram: A datagram packet.
      start_index: An index where the 64-bit integer starts in the datagram.

    Returns:
      A tuple containing the 64-bit integer and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        if len(dgram) - start_index < _INT64_DGRAM_LEN:
            raise ParseError("Datagram is too short")
        val: int = struct.unpack_from(">q", dgram, start_index)[0]
        return val, start_index + _INT64_DGRAM_LEN
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e


def get_uint64(dgram: bytes, start_index: int) -> tuple[int, int]:
    """Get a 64-bit big-endian unsigned integer from the datagram.

    Args:
      dgram: A datagram packet.
      start_index: An index where the integer starts in the datagram.

    Returns:
      A tuple containing the integer and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        if len(dgram) - start_index < _UINT64_DGRAM_LEN:
            raise ParseError("Datagram is too short")
        val: int = struct.unpack_from(">Q", dgram, start_index)[0]
        return val, start_index + _UINT64_DGRAM_LEN
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e


def write_timetag(val: TimetagValue) -> bytes:
    """Returns the 64-bit OSC timetag datagram for the given value.

    Accepts:
      - :class:`~pythonosc.parsing.ntp.Timestamp` ``(seconds, fraction)``
      - :class:`Timetag` or a ``(datetime, fraction)`` tuple as returned by
        :func:`get_timetag`
      - A :class:`datetime.datetime` (naive values are treated as UTC;
        timezone-aware values are converted to UTC)
      - A Unix timestamp ``int`` or ``float`` (or :data:`IMMEDIATELY`),
        delegating to :func:`write_date`

    Raises:
        BuildError: If ``val`` cannot be encoded as a 64-bit NTP timetag.
    """
    if isinstance(val, bool):
        raise BuildError(f"Wrong argument value passed: {val!r}")
    if isinstance(val, ntp.Timestamp):
        return write_date(val)
    if isinstance(val, tuple):
        if (
            len(val) != 2
            or not isinstance(val[0], datetime)
            or isinstance(val[1], bool)
            or not isinstance(val[1], int)
        ):
            raise BuildError(f"Timetag tuple must be (datetime, int), got {val!r}")
        dt, fraction = val
        if dt.tzinfo is not None:
            dt = dt.astimezone(UTC).replace(tzinfo=None)
        if dt.microsecond != 0:
            raise BuildError(
                "Timetag (datetime, fraction) tuple must not have non-zero "
                "datetime microseconds; pass sub-second precision in fraction"
            )
        delta = dt - _NTP_EPOCH_DATETIME
        seconds = delta.days * 86400 + delta.seconds
        if not 0 <= seconds <= _UINT32_MAX or not 0 <= fraction <= _UINT32_MAX:
            raise BuildError(f"Timetag value out of 64-bit NTP range: {val!r}")
        return struct.pack(">II", seconds, fraction)
    if isinstance(val, datetime):
        dt = val.astimezone(UTC).replace(tzinfo=None) if val.tzinfo is not None else val
        delta = dt - _NTP_EPOCH_DATETIME
        seconds = delta.days * 86400 + delta.seconds
        fraction = (delta.microseconds * (1 << 32)) // 1_000_000
        if not 0 <= seconds <= _UINT32_MAX:
            raise BuildError(f"Timetag datetime out of NTP range: {val!r}")
        return struct.pack(">II", seconds, fraction)
    if isinstance(val, (int, float)):
        return write_date(val)
    raise BuildError(f"Wrong argument value passed: {val!r}")


def get_timetag(dgram: bytes, start_index: int) -> tuple[Timetag, int]:
    """Get a 64-bit OSC time tag from the datagram.

    Args:
      dgram: A datagram packet.
      start_index: An index where the osc time tag starts in the datagram.

    Returns:
      A tuple containing the :class:`Timetag` ``(utc_datetime, fraction)`` and
      the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        if len(dgram) - start_index < _TIMETAG_DGRAM_LEN:
            raise ParseError("Datagram is too short")

        seconds: int
        fraction: int
        seconds, fraction = struct.unpack_from(">II", dgram, start_index)

        utc = _NTP_EPOCH_DATETIME + timedelta(seconds=seconds)

        return Timetag(utc, fraction), start_index + _TIMETAG_DGRAM_LEN
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e


def write_float(val: float | numbers.Real) -> bytes:
    """Returns the datagram for the given float parameter value.

    Raises:
        BuildError: If the float could not be converted.
    """
    try:
        return struct.pack(">f", val)
    except (struct.error, OverflowError) as e:
        raise BuildError(f"Wrong argument value passed: {e}") from e


def get_float(dgram: bytes, start_index: int) -> tuple[float, int]:
    """Get a 32-bit big-endian IEEE 754 floating point number from the datagram.

    Args:
      dgram: A datagram packet.
      start_index: An index where the float starts in the datagram.

    Returns:
      A tuple containing the float and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        remaining = len(dgram) - start_index
        if remaining <= 0:
            raise ParseError("Datagram is too short")
        if remaining < _FLOAT_DGRAM_LEN:
            # Noticed that Reaktor doesn't send the last bunch of \x00 needed to make
            # the float representation complete in some cases, thus we pad here to
            # account for that.
            dgram = dgram + b"\x00" * (_FLOAT_DGRAM_LEN - remaining)
        return (
            struct.unpack(">f", dgram[start_index : start_index + _FLOAT_DGRAM_LEN])[0],
            start_index + _FLOAT_DGRAM_LEN,
        )
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e


def write_double(val: float | numbers.Real) -> bytes:
    """Returns the datagram for the given double parameter value.

    Raises:
        BuildError: If the double could not be converted.
    """
    try:
        return struct.pack(">d", val)
    except struct.error as e:
        raise BuildError(f"Wrong argument value passed: {e}") from e


def get_double(dgram: bytes, start_index: int) -> tuple[float, int]:
    """Get a 64-bit big-endian IEEE 754 floating point number from the datagram.

    Args:
      dgram: A datagram packet.
      start_index: An index where the double starts in the datagram.

    Returns:
      A tuple containing the double and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        if len(dgram) - start_index < _DOUBLE_DGRAM_LEN:
            raise ParseError("Datagram is too short")
        val: float = struct.unpack_from(">d", dgram, start_index)[0]
        return val, start_index + _DOUBLE_DGRAM_LEN
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e


def get_blob(dgram: bytes, start_index: int) -> tuple[bytes, int]:
    """Get a blob from the datagram.

    According to the specifications, a blob is made of
    "an int32 size count, followed by that many 8-bit bytes of arbitrary
    binary data, followed by 0-3 additional zero bytes to make the total
    number of bits a multiple of 32".

    Args:
      dgram: A datagram packet.
      start_index: An index where the blob starts in the datagram.

    Returns:
      A tuple containing the blob and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    if start_index < 0:
        raise ParseError("start_index < 0")
    size, payload_start = get_int(dgram, start_index)
    if size < 0:
        raise ParseError("Blob length cannot be negative")

    payload_end = payload_start + size
    next_index = payload_end + (-size % _BLOB_DGRAM_PAD)
    if next_index > len(dgram):
        raise ParseError("Datagram is too short.")
    return dgram[payload_start:payload_end], next_index


def write_blob(val: bytes | bytearray | memoryview) -> bytes:
    """Returns the datagram for the given blob parameter value.

    Raises:
        BuildError: If the value is not bytes-like or if its size did not fit an OSC int.
    """
    if isinstance(val, memoryview):
        val = val.tobytes()
    if not isinstance(val, (bytes, bytearray)):
        raise BuildError("Blob value must be bytes, bytearray or memoryview")
    pad_len = -len(val) % _BLOB_DGRAM_PAD
    return b"".join((write_int(len(val)), val, b"\x00" * pad_len))


def get_date(dgram: bytes, start_index: int) -> tuple[float, int]:
    """Get a 64-bit big-endian fixed-point time tag as a date from the datagram.

    According to the specifications, a date is represented as is:
    "the first 32 bits specify the number of seconds since midnight on
    January 1, 1900, and the last 32 bits specify fractional parts of a second
    to a precision of about 200 picoseconds".

    Args:
      dgram: A datagram packet.
      start_index: An index where the date starts in the datagram.

    Returns:
      A tuple containing the system date and the new end index.
      returns osc_immediately (0) if the corresponding OSC sequence was found.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        if len(dgram) - start_index < _TIMETAG_DGRAM_LEN:
            raise ParseError("Datagram is too short")
        seconds: int
        fraction: int
        seconds, fraction = struct.unpack_from(">II", dgram, start_index)
        if seconds == 0 and fraction == 1:
            return IMMEDIATELY, start_index + _TIMETAG_DGRAM_LEN
        return (
            (seconds - ntp._NTP_DELTA) + fraction * ntp._NTP_TIMESTAMP_TO_SECONDS,
            start_index + _TIMETAG_DGRAM_LEN,
        )
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e


def write_date(system_time: int | float | ntp.Timestamp) -> bytes:
    """Returns the 64-bit OSC timetag bytes for ``system_time`` or :data:`IMMEDIATELY`.

    Args:
        system_time: System time in seconds since the Unix epoch,
            :data:`IMMEDIATELY`, or an exact 64-bit
            :class:`~pythonosc.parsing.ntp.Timestamp`.

    Raises:
        BuildError: If ``system_time`` cannot be encoded as an NTP timestamp.
    """
    if isinstance(system_time, bool):
        raise BuildError(f"Wrong argument value passed: {system_time!r}")
    if isinstance(system_time, ntp.Timestamp):
        seconds, fraction = system_time
        if (
            isinstance(seconds, bool)
            or not isinstance(seconds, int)
            or not 0 <= seconds < 2**32
            or isinstance(fraction, bool)
            or not isinstance(fraction, int)
            or not 0 <= fraction < 2**32
        ):
            raise BuildError(
                "NTP Timestamp seconds and fraction must be 32-bit unsigned "
                f"integers, got {system_time!r}"
            )
        return struct.pack(">II", seconds, fraction)

    if system_time == IMMEDIATELY:
        return ntp.IMMEDIATELY

    try:
        return ntp.system_time_to_ntp(system_time)
    except ntp.NtpError as ntpe:
        raise BuildError(ntpe) from ntpe


def write_rgba(val: int) -> bytes:
    """Returns the datagram for the given rgba32 parameter value.

    Raises:
        BuildError: If the int could not be converted.
    """
    try:
        return struct.pack(">I", val)
    except struct.error as e:
        raise BuildError(f"Wrong argument value passed: {e}") from e


def get_rgba(dgram: bytes, start_index: int) -> tuple[int, int]:
    """Get an rgba32 integer from the datagram.

    Args:
      dgram: A datagram packet.
      start_index: An index where the integer starts in the datagram.

    Returns:
      A tuple containing the integer and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        if len(dgram) - start_index < _INT_DGRAM_LEN:
            raise ParseError("Datagram is too short")
        val: int = struct.unpack_from(">I", dgram, start_index)[0]
        return val, start_index + _INT_DGRAM_LEN
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e


def write_midi(val: MidiPacket | tuple[int, int, int, int]) -> bytes:
    """Returns the datagram for the given MIDI message parameter value.

    A valid MIDI message is a :class:`MidiPacket` or 4-tuple
    ``(port_id, status_byte, data1, data2)``.

    Raises:
        BuildError: If the MIDI message could not be converted.
    """
    try:
        length = len(val)
    except TypeError as e:
        raise BuildError("MIDI message length is invalid") from e
    if length != 4:
        raise BuildError("MIDI message length is invalid")
    dgram = bytearray()
    for part in val:
        if isinstance(part, bool) or not isinstance(part, int) or not 0 <= part <= 255:
            raise BuildError(
                f"MIDI message bytes must be integers in 0..255, got {part!r}"
            )
        dgram.append(part)
    return bytes(dgram)


def get_midi(dgram: bytes, start_index: int) -> tuple[MidiPacket, int]:
    """Get a MIDI message (port id, status byte, data1, data2) from the datagram.

    Args:
      dgram: A datagram packet.
      start_index: An index where the MIDI message starts in the datagram.

    Returns:
      A tuple containing the :class:`MidiPacket` and the new end index.

    Raises:
        ParseError: If the datagram could not be parsed.
    """
    try:
        if start_index < 0:
            raise ParseError("start_index < 0")
        if len(dgram) - start_index < _INT_DGRAM_LEN:
            raise ParseError("Datagram is too short")
        port_id: int
        status: int
        data1: int
        data2: int
        port_id, status, data1, data2 = struct.unpack_from(">BBBB", dgram, start_index)
        return (
            MidiPacket(port_id, status, data1, data2),
            start_index + _INT_DGRAM_LEN,
        )
    except (struct.error, TypeError) as e:
        raise ParseError(f"Could not parse datagram {e}") from e
