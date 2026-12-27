"""Representation of an OSC message in a pythonesque way."""

from collections.abc import Iterator
from typing import Any

from pythonosc.parsing import osc_types

#: Sentinel representing an OSC 1.0/1.1 Infinitum / Impulse (``I``) argument.
INFINITUM = osc_types.INFINITUM
#: Alias for :data:`INFINITUM` (OSC 1.1 refers to the ``I`` tag as Impulse).
IMPULSE = osc_types.IMPULSE


class ParseError(Exception):
    """Base exception raised when a datagram parsing error occurs."""


class OscMessage:
    """Representation of a parsed datagram representing an OSC message.

    An OSC message consists of an OSC Address Pattern followed by an OSC
    Type Tag String followed by zero or more OSC Arguments.
    """

    def __init__(self, dgram: bytes) -> None:
        self._dgram = dgram
        self._parameters: list[Any] = []
        self._parse_datagram()

    def __str__(self):
        return f"{self.address} {' '.join(str(p) for p in self.params)}"

    def _parse_datagram(self) -> None:
        try:
            self._address_regexp, index = osc_types.get_string(self._dgram, 0)
            if not self._address_regexp.startswith("/"):
                raise ParseError(
                    f"OSC Address Pattern must start with '/', got: {self._address_regexp!r}"
                )
            if not self._dgram[index:]:
                # No params is legit, just return now.
                return

            # Get the parameters types.
            type_tag, index = osc_types.get_string(self._dgram, index)
            if not type_tag.startswith(","):
                raise ParseError(
                    f"OSC Type Tag String must start with a comma, got: {type_tag}"
                )

            type_tag = type_tag[1:]

            params: list[Any] = []
            param_stack = [params]
            # Parse each parameter given its type.
            for param in type_tag:
                val: Any = NotImplemented
                if param == "i":  # Integer.
                    val, index = osc_types.get_int(self._dgram, index)
                elif param == "h":  # Int64.
                    val, index = osc_types.get_int64(self._dgram, index)
                elif param == "f":  # Float.
                    val, index = osc_types.get_float(self._dgram, index)
                elif param == "d":  # Double.
                    val, index = osc_types.get_double(self._dgram, index)
                elif param in "sS":  # String, or symbol (alternate string).
                    val, index = osc_types.get_string(self._dgram, index)
                elif param == "c":  # ASCII character, sent as 32 bits.
                    val, index = osc_types.get_char(self._dgram, index)
                elif param == "b":  # Blob.
                    val, index = osc_types.get_blob(self._dgram, index)
                elif param == "r":  # RGBA.
                    val, index = osc_types.get_rgba(self._dgram, index)
                elif param == "m":  # MIDI.
                    val, index = osc_types.get_midi(self._dgram, index)
                elif param == "t":  # osc time tag:
                    val, index = osc_types.get_timetag(self._dgram, index)
                elif param == "T":  # True.
                    val = True
                elif param == "F":  # False.
                    val = False
                elif param == "N":  # Nil.
                    val = None
                elif param == "I":  # Infinitum / Impulse.
                    val = osc_types.INFINITUM
                elif param == "[":  # Array start.
                    array: list[Any] = []
                    param_stack[-1].append(array)
                    param_stack.append(array)
                elif param == "]":  # Array stop.
                    if len(param_stack) < 2:
                        raise ParseError(
                            f"Unexpected closing bracket in type tag: {type_tag}"
                        )
                    param_stack.pop()
                else:
                    raise ParseError(f"Unrecognized OSC type tag: {param!r}")
                if param not in "[]":
                    param_stack[-1].append(val)
            if len(param_stack) != 1:
                raise ParseError(f"Missing closing bracket in type tag: {type_tag}")
            self._parameters = params
        except osc_types.ParseError as pe:
            raise ParseError("Found incorrect datagram, ignoring it", pe) from pe

    @property
    def address(self) -> str:
        """Returns the OSC address regular expression."""
        return self._address_regexp

    @staticmethod
    def dgram_is_message(dgram: bytes) -> bool:
        """Returns whether this datagram starts as an OSC message."""
        return dgram.startswith(b"/")

    @property
    def size(self) -> int:
        """Returns the length of the datagram for this message."""
        return len(self._dgram)

    @property
    def dgram(self) -> bytes:
        """Returns the datagram from which this message was built."""
        return self._dgram

    @property
    def params(self) -> list[Any]:
        """Convenience method for list(self) to get the list of parameters."""
        return list(self)

    def __iter__(self) -> Iterator[Any]:
        """Returns an iterator over the parameters of this message."""
        return iter(self._parameters)
