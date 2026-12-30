"""Build OSC messages for client applications."""

import numbers
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from pythonosc import osc_message
from pythonosc.parsing import ntp, osc_types

#: Sentinel representing an OSC 1.0/1.1 Infinitum / Impulse (``I``) argument.
INFINITUM = osc_types.INFINITUM
#: Alias for :data:`INFINITUM` (OSC 1.1 refers to the ``I`` tag as Impulse).
IMPULSE = osc_types.IMPULSE
# Re-export OSC value types for convenience (documented in osc_types).
MidiPacket = osc_types.MidiPacket
Timetag = osc_types.Timetag

# Represents a single OSC argument value.
# Can be a primitive type, a timetag, Infinitum, a MIDI packet, or a list/tuple for nested OSC arrays.
ArgValue = (
    str
    | bytes
    | bytearray
    | memoryview
    | bool
    | int
    | float
    | numbers.Real
    | datetime
    | ntp.Timestamp
    | osc_types.Timetag
    | osc_types.MidiPacket
    | osc_types.InfinitumType
    | list[Any]
    | tuple[Any, ...]
    | None
)


class BuildError(Exception):
    """Error raised when an incomplete message is trying to be built."""


class OscMessageBuilder:
    """Builds arbitrary OscMessage instances."""

    ARG_TYPE_FLOAT = "f"
    ARG_TYPE_DOUBLE = "d"
    ARG_TYPE_INT = "i"
    ARG_TYPE_INT64 = "h"
    ARG_TYPE_STRING = "s"
    ARG_TYPE_SYMBOL = "S"
    ARG_TYPE_CHAR = "c"
    ARG_TYPE_BLOB = "b"
    ARG_TYPE_RGBA = "r"
    ARG_TYPE_MIDI = "m"
    ARG_TYPE_TIMETAG = "t"
    ARG_TYPE_TRUE = "T"
    ARG_TYPE_FALSE = "F"
    ARG_TYPE_NIL = "N"
    ARG_TYPE_INFINITUM = "I"
    ARG_TYPE_IMPULSE = "I"

    ARG_TYPE_ARRAY_START = "["
    ARG_TYPE_ARRAY_STOP = "]"

    _SUPPORTED_ARG_TYPES = (
        ARG_TYPE_FLOAT,
        ARG_TYPE_DOUBLE,
        ARG_TYPE_INT,
        ARG_TYPE_INT64,
        ARG_TYPE_BLOB,
        ARG_TYPE_STRING,
        ARG_TYPE_SYMBOL,
        ARG_TYPE_CHAR,
        ARG_TYPE_RGBA,
        ARG_TYPE_MIDI,
        ARG_TYPE_TIMETAG,
        ARG_TYPE_TRUE,
        ARG_TYPE_FALSE,
        ARG_TYPE_NIL,
        ARG_TYPE_INFINITUM,
    )

    def __init__(self, address: str | None = None) -> None:
        """Initialize a new builder for a message.

        Args:
            address: The OSC address to send this message to.
        """
        self._address = address
        self._args: list[tuple[str, ArgValue | None]] = []

    @property
    def address(self) -> str | None:
        """Returns the OSC address this message will be sent to."""
        return self._address

    @address.setter
    def address(self, value: str) -> None:
        """Sets the OSC address this message will be sent to."""
        self._address = value

    @property
    def args(self) -> list[tuple[str, ArgValue | None]]:
        """Returns the (type, value) arguments list of this message."""
        return self._args

    def _valid_type(self, arg_type: object) -> bool:
        stack: list[tuple[object, int]] = [(arg_type, 0)]
        while stack:
            current, depth = stack.pop()
            if isinstance(current, str):
                if current not in self._SUPPORTED_ARG_TYPES:
                    return False
            elif isinstance(current, list):
                next_depth = depth + 1
                if next_depth > osc_message.MAX_ARRAY_DEPTH:
                    raise ValueError(
                        f"Array nesting depth exceeds maximum of {osc_message.MAX_ARRAY_DEPTH}"
                    )
                for sub_type in current:
                    stack.append((sub_type, next_depth))
            else:
                return False
        return True

    def add_arg(
        self, arg_value: ArgValue, arg_type: str | list[Any] | None = None
    ) -> None:
        """Add a typed argument to this message.

        Args:
            arg_value: The corresponding value for the argument.
            arg_type: A value in ``ARG_TYPE_*`` defined in this class,
                or a nested list of types for an OSC array. If ``None``,
                the type is inferred from ``arg_value``.

        Raises:
            ValueError: If the type is not supported, does not match ``arg_value``,
                or exceeds :data:`~pythonosc.osc_message.MAX_ARRAY_DEPTH`.
        """
        if arg_type is not None and not self._valid_type(arg_type):
            raise ValueError(
                f"arg_type must be one of {self._SUPPORTED_ARG_TYPES}, or an array of valid types"
            )
        if arg_type is None:
            arg_type = self._get_arg_type(arg_value)
        self._add_arg(arg_value, arg_type, depth=0)

    def _add_arg(
        self, arg_value: ArgValue, arg_type: str | list[Any], *, depth: int
    ) -> None:
        if isinstance(arg_type, list):
            next_depth = depth + 1
            if next_depth > osc_message.MAX_ARRAY_DEPTH:
                raise ValueError(
                    f"Array nesting depth exceeds maximum of {osc_message.MAX_ARRAY_DEPTH}"
                )
            if not isinstance(arg_value, (list, tuple)):
                raise ValueError(
                    "arg_value must be a list or tuple when arg_type is a list"
                )
            if len(arg_value) != len(arg_type):
                raise ValueError(
                    f"Length of arg_value ({len(arg_value)}) does not match "
                    f"length of arg_type ({len(arg_type)})"
                )
            start_len = len(self._args)
            try:
                self._args.append((self.ARG_TYPE_ARRAY_START, None))
                for v, t in zip(arg_value, arg_type, strict=True):
                    self._add_arg(v, t, depth=next_depth)
                self._args.append((self.ARG_TYPE_ARRAY_STOP, None))
            except BaseException:
                del self._args[start_len:]
                raise
        else:
            self._args.append((arg_type, arg_value))

    # The return type here is actually Union[str, List[<self>]], however there
    # is no annotation for a recursive type like this.
    def _get_arg_type(self, arg_value: ArgValue, *, _depth: int = 0) -> str | Any:
        """Guess the type of a value.

        Args:
          - arg_value: The value to guess the type of.
        Raises:
          - ValueError: if the type is not supported or array nesting exceeds
            :data:`~pythonosc.osc_message.MAX_ARRAY_DEPTH`.
        """
        if isinstance(arg_value, str):
            arg_type: str | Any = self.ARG_TYPE_STRING
        elif isinstance(arg_value, (bytes, bytearray, memoryview)):
            arg_type = self.ARG_TYPE_BLOB
        elif arg_value is True:
            arg_type = self.ARG_TYPE_TRUE
        elif arg_value is False:
            arg_type = self.ARG_TYPE_FALSE
        elif isinstance(arg_value, numbers.Integral):
            if -(2**31) <= int(arg_value) < 2**31:
                arg_type = self.ARG_TYPE_INT
            else:
                arg_type = self.ARG_TYPE_INT64
        elif isinstance(arg_value, numbers.Real):
            arg_type = self.ARG_TYPE_FLOAT
        elif arg_value is INFINITUM:
            arg_type = self.ARG_TYPE_INFINITUM
        elif isinstance(arg_value, (ntp.Timestamp, osc_types.Timetag, datetime)):
            arg_type = self.ARG_TYPE_TIMETAG
        elif isinstance(arg_value, osc_types.MidiPacket):
            arg_type = self.ARG_TYPE_MIDI
        elif isinstance(arg_value, (list, tuple)):
            next_depth = _depth + 1
            if next_depth > osc_message.MAX_ARRAY_DEPTH:
                raise ValueError(
                    f"Array nesting depth exceeds maximum of {osc_message.MAX_ARRAY_DEPTH}"
                )
            arg_type = [self._get_arg_type(v, _depth=next_depth) for v in arg_value]
        elif arg_value is None:
            arg_type = self.ARG_TYPE_NIL
        else:
            raise ValueError("Inferred arg_value type is not supported")
        return arg_type

    def build(self) -> osc_message.OscMessage:
        """Builds an OscMessage from the current state of this builder.

        Raises:
            BuildError: If the message could not be built, or if the address
                is empty or does not start with ``/``.

        Returns:
            An :class:`~pythonosc.osc_message.OscMessage` instance.
        """
        if not self._address:
            raise BuildError("OSC addresses cannot be empty")
        if not isinstance(self._address, str) or not self._address.startswith("/"):
            raise BuildError(
                f"OSC addresses must start with '/', got: {self._address!r}"
            )
        parts: list[bytes] = []
        try:
            # Write the address.
            parts.append(osc_types.write_string(self._address))
            if not self._args:
                parts.append(osc_types.write_string(","))
                return osc_message.OscMessage(b"".join(parts))

            # Write the parameters.
            arg_types = "".join(arg[0] for arg in self._args)
            parts.append(osc_types.write_string(f",{arg_types}"))
            for arg_type, value in self._args:
                if arg_type in (self.ARG_TYPE_STRING, self.ARG_TYPE_SYMBOL):
                    if not isinstance(value, str):
                        raise osc_types.BuildError(
                            f"Expected str for OSC string argument, got {type(value).__name__}"
                        )
                    parts.append(osc_types.write_string(value))
                elif arg_type == self.ARG_TYPE_CHAR:
                    if not isinstance(value, str):
                        raise osc_types.BuildError(
                            f"Expected str for OSC char argument, got {type(value).__name__}"
                        )
                    parts.append(osc_types.write_char(value))
                elif arg_type == self.ARG_TYPE_INT:
                    if not isinstance(value, numbers.Integral):
                        raise osc_types.BuildError(
                            f"Expected int for OSC int32 argument, got {type(value).__name__}"
                        )
                    parts.append(osc_types.write_int(int(value)))
                elif arg_type == self.ARG_TYPE_INT64:
                    if not isinstance(value, numbers.Integral):
                        raise osc_types.BuildError(
                            f"Expected int for OSC int64 argument, got {type(value).__name__}"
                        )
                    parts.append(osc_types.write_int64(int(value)))
                elif arg_type == self.ARG_TYPE_FLOAT:
                    if not isinstance(value, numbers.Real):
                        raise osc_types.BuildError(
                            f"Expected float for OSC float32 argument, got {type(value).__name__}"
                        )
                    parts.append(osc_types.write_float(value))
                elif arg_type == self.ARG_TYPE_DOUBLE:
                    if not isinstance(value, numbers.Real):
                        raise osc_types.BuildError(
                            f"Expected float for OSC float64 argument, got {type(value).__name__}"
                        )
                    parts.append(osc_types.write_double(value))
                elif arg_type == self.ARG_TYPE_BLOB:
                    if not isinstance(value, (bytes, bytearray, memoryview)):
                        raise osc_types.BuildError(
                            f"Expected bytes-like object for OSC blob argument, got {type(value).__name__}"
                        )
                    parts.append(osc_types.write_blob(value))
                elif arg_type == self.ARG_TYPE_RGBA:
                    if not isinstance(value, numbers.Integral):
                        raise osc_types.BuildError(
                            f"Expected int for OSC RGBA argument, got {type(value).__name__}"
                        )
                    parts.append(osc_types.write_rgba(int(value)))
                elif arg_type == self.ARG_TYPE_MIDI:
                    if (
                        not isinstance(value, tuple)
                        or len(value) != 4
                        or not all(
                            not isinstance(part, bool)
                            and isinstance(part, numbers.Integral)
                            for part in value
                        )
                    ):
                        raise osc_types.BuildError(
                            "Expected MidiPacket or 4-tuple of byte integers (0..255) for OSC MIDI argument"
                        )
                    port_id, status, data1, data2 = (int(part) for part in value)
                    parts.append(osc_types.write_midi((port_id, status, data1, data2)))
                elif arg_type == self.ARG_TYPE_TIMETAG:
                    if isinstance(
                        value, (ntp.Timestamp, osc_types.Timetag, datetime, int, float)
                    ):
                        parts.append(osc_types.write_timetag(value))
                    elif (
                        isinstance(value, tuple)
                        and len(value) == 2
                        and isinstance(value[0], datetime)
                        and not isinstance(value[1], bool)
                        and isinstance(value[1], int)
                    ):
                        parts.append(osc_types.write_timetag((value[0], value[1])))
                    else:
                        raise osc_types.BuildError(
                            f"Expected timetag value for OSC timetag argument, got {type(value).__name__}"
                        )
                elif arg_type in (
                    self.ARG_TYPE_TRUE,
                    self.ARG_TYPE_FALSE,
                    self.ARG_TYPE_ARRAY_START,
                    self.ARG_TYPE_ARRAY_STOP,
                    self.ARG_TYPE_NIL,
                    self.ARG_TYPE_INFINITUM,
                ):
                    continue
                else:
                    raise BuildError(f"Incorrect parameter type found {arg_type}")

            return osc_message.OscMessage(b"".join(parts))
        except (osc_types.BuildError, osc_message.ParseError) as err:
            raise BuildError(f"Could not build the message: {err}") from err


def build_msg(
    address: str, value: ArgValue | Iterable[ArgValue] = ()
) -> osc_message.OscMessage:
    """Build a message from a scalar value or an iterable of arguments.

    Omit the value or pass an empty iterable for a message with no arguments.
    An explicitly supplied empty string is retained as a string argument.
    A :class:`~pythonosc.parsing.osc_types.MidiPacket` is treated as a single
    OSC MIDI (``m``) argument, and an :class:`~pythonosc.parsing.ntp.Timestamp`,
    :class:`~pythonosc.parsing.osc_types.Timetag`, or :class:`datetime.datetime`
    is treated as a single OSC timetag (``t``) argument. Plain lists and tuples
    are unpacked into separate top-level arguments.
    """
    builder = OscMessageBuilder(address=address)
    values: Iterable[Any]
    if not isinstance(value, Iterable) or isinstance(
        value,
        (
            str,
            bytes,
            bytearray,
            memoryview,
            ntp.Timestamp,
            osc_types.Timetag,
            osc_types.MidiPacket,
        ),
    ):
        values = [value]
    else:
        values = value
    for val in values:
        builder.add_arg(val)
    return builder.build()
