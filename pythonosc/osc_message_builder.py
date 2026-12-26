"""Build OSC messages for client applications."""

import numbers
from collections.abc import Iterable
from typing import Any

from pythonosc import osc_message
from pythonosc.parsing import osc_types

# Represents a single OSC argument value.
# Can be a primitive type, a MIDI packet, or a list/tuple for nested OSC arrays.
ArgValue = (
    str
    | bytes
    | bytearray
    | memoryview
    | bool
    | int
    | float
    | numbers.Real
    | osc_types.MidiPacket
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
    ARG_TYPE_BLOB = "b"
    ARG_TYPE_RGBA = "r"
    ARG_TYPE_MIDI = "m"
    ARG_TYPE_TRUE = "T"
    ARG_TYPE_FALSE = "F"
    ARG_TYPE_NIL = "N"

    ARG_TYPE_ARRAY_START = "["
    ARG_TYPE_ARRAY_STOP = "]"

    _SUPPORTED_ARG_TYPES = (
        ARG_TYPE_FLOAT,
        ARG_TYPE_DOUBLE,
        ARG_TYPE_INT,
        ARG_TYPE_INT64,
        ARG_TYPE_BLOB,
        ARG_TYPE_STRING,
        ARG_TYPE_RGBA,
        ARG_TYPE_MIDI,
        ARG_TYPE_TRUE,
        ARG_TYPE_FALSE,
        ARG_TYPE_NIL,
    )

    def __init__(self, address: str | None = None) -> None:
        """Initialize a new builder for a message.

        Args:
          - address: The osc address to send this message to.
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

    def _valid_type(self, arg_type: str | list[Any]) -> bool:
        if isinstance(arg_type, str):
            return arg_type in self._SUPPORTED_ARG_TYPES
        elif isinstance(arg_type, list):
            for sub_type in arg_type:
                if not self._valid_type(sub_type):
                    return False
            return True
        return False

    def add_arg(
        self, arg_value: ArgValue, arg_type: str | list[Any] | None = None
    ) -> None:
        """Add a typed argument to this message.

        Args:
          - arg_value: The corresponding value for the argument.
          - arg_type: A value in ARG_TYPE_* defined in this class,
                      if none then the type will be guessed.
        Raises:
          - ValueError: if the type is not supported.
        """
        if arg_type is not None and not self._valid_type(arg_type):
            raise ValueError(
                f"arg_type must be one of {self._SUPPORTED_ARG_TYPES}, or an array of valid types"
            )
        if arg_type is None:
            arg_type = self._get_arg_type(arg_value)
        if isinstance(arg_type, list):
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
                    self.add_arg(v, t)
                self._args.append((self.ARG_TYPE_ARRAY_STOP, None))
            except ValueError:
                del self._args[start_len:]
                raise
        else:
            self._args.append((arg_type, arg_value))

    # The return type here is actually Union[str, List[<self>]], however there
    # is no annotation for a recursive type like this.
    def _get_arg_type(self, arg_value: ArgValue) -> str | Any:
        """Guess the type of a value.

        Args:
          - arg_value: The value to guess the type of.
        Raises:
          - ValueError: if the type is not supported.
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
        elif isinstance(arg_value, tuple) and len(arg_value) == 4:
            arg_type = self.ARG_TYPE_MIDI
        elif isinstance(arg_value, list):
            arg_type = [self._get_arg_type(v) for v in arg_value]
        elif arg_value is None:
            arg_type = self.ARG_TYPE_NIL
        else:
            raise ValueError("Inferred arg_value type is not supported")
        return arg_type

    def build(self) -> osc_message.OscMessage:
        """Builds an OscMessage from the current state of this builder.

        Raises:
          - BuildError: if the message could not be build or if the address
                        was empty.

        Returns:
          - an osc_message.OscMessage instance.
        """
        if not self._address:
            raise BuildError("OSC addresses cannot be empty")
        dgram = b""
        try:
            # Write the address.
            dgram += osc_types.write_string(self._address)
            if not self._args:
                dgram += osc_types.write_string(",")
                return osc_message.OscMessage(dgram)

            # Write the parameters.
            arg_types = "".join([arg[0] for arg in self._args])
            dgram += osc_types.write_string(f",{arg_types}")
            for arg_type, value in self._args:
                if arg_type == self.ARG_TYPE_STRING:
                    dgram += osc_types.write_string(value)  # type: ignore[arg-type]
                elif arg_type == self.ARG_TYPE_INT:
                    int_value = (
                        int(value) if isinstance(value, numbers.Integral) else value
                    )
                    dgram += osc_types.write_int(int_value)  # type: ignore[arg-type]
                elif arg_type == self.ARG_TYPE_INT64:
                    int64_value = (
                        int(value) if isinstance(value, numbers.Integral) else value
                    )
                    dgram += osc_types.write_int64(int64_value)  # type: ignore[arg-type]
                elif arg_type == self.ARG_TYPE_FLOAT:
                    dgram += osc_types.write_float(value)  # type: ignore[arg-type]
                elif arg_type == self.ARG_TYPE_DOUBLE:
                    dgram += osc_types.write_double(value)  # type: ignore[arg-type]
                elif arg_type == self.ARG_TYPE_BLOB:
                    dgram += osc_types.write_blob(value)  # type: ignore[arg-type]
                elif arg_type == self.ARG_TYPE_RGBA:
                    rgba_value = (
                        int(value) if isinstance(value, numbers.Integral) else value
                    )
                    dgram += osc_types.write_rgba(rgba_value)  # type: ignore[arg-type]
                elif arg_type == self.ARG_TYPE_MIDI:
                    midi_value = (
                        tuple(
                            int(part) if isinstance(part, numbers.Integral) else part
                            for part in value
                        )
                        if isinstance(value, tuple)
                        else value
                    )
                    dgram += osc_types.write_midi(midi_value)  # type: ignore[arg-type]
                elif arg_type in (
                    self.ARG_TYPE_TRUE,
                    self.ARG_TYPE_FALSE,
                    self.ARG_TYPE_ARRAY_START,
                    self.ARG_TYPE_ARRAY_STOP,
                    self.ARG_TYPE_NIL,
                ):
                    continue
                else:
                    raise BuildError(f"Incorrect parameter type found {arg_type}")

            return osc_message.OscMessage(dgram)
        except osc_types.BuildError as be:
            raise BuildError(f"Could not build the message: {be}") from be


def _is_midi_packet(value: Any) -> bool:
    """Return True if value is a 4-tuple of byte integers representing a MIDI packet."""
    return (
        isinstance(value, tuple)
        and len(value) == 4
        and all(
            isinstance(part, numbers.Integral)
            and not isinstance(part, bool)
            and 0 <= int(part) <= 255
            for part in value
        )
    )


def build_msg(
    address: str, value: ArgValue | Iterable[ArgValue] = ()
) -> osc_message.OscMessage:
    """Build a message from a scalar value or an iterable of arguments.

    Omit the value or pass an empty iterable for a message with no arguments.
    An explicitly supplied empty string is retained as a string argument.
    A 4-tuple of byte integers ``(port_id, status, data1, data2)`` (each in
    ``0..255``) is treated as a single OSC MIDI (``m``) argument; pass a list
    (e.g. ``[1, 2, 3, 4]``) to send four separate integer arguments instead.
    """
    builder = OscMessageBuilder(address=address)
    values: Iterable[Any]
    if (
        not isinstance(value, Iterable)
        or isinstance(value, (str, bytes, bytearray, memoryview))
        or _is_midi_packet(value)
    ):
        values = [value]
    else:
        values = value
    for val in values:
        builder.add_arg(val)
    return builder.build()
