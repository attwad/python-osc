import logging
from collections.abc import Iterator

from pythonosc import osc_message
from pythonosc.parsing import ntp, osc_types

_BUNDLE_PREFIX = b"#bundle\x00"
#: Maximum allowed nesting depth for recursive OSC bundles.
MAX_BUNDLE_DEPTH = 64


class ParseError(Exception):
    """Base exception raised when a datagram parsing error occurs."""


class OscBundle:
    """Bundles elements that should be triggered at the same time.

    An element can be another OscBundle or an OscMessage.
    """

    def __init__(self, dgram: bytes, _depth: int = 0) -> None:
        """Initializes the OscBundle with the given datagram.

        Args:
          dgram: a UDP datagram representing an OscBundle.

        Raises:
          ParseError: if the datagram could not be parsed into an OscBundle.
        """
        if _depth >= MAX_BUNDLE_DEPTH:
            raise ParseError(
                f"Bundle nesting depth exceeds maximum of {MAX_BUNDLE_DEPTH}"
            )
        # Interesting stuff starts after the initial b"#bundle\x00".
        if not OscBundle.dgram_is_bundle(dgram):
            raise ParseError("Datagram is not a valid OSC bundle")
        self._dgram = dgram
        index = len(_BUNDLE_PREFIX)
        try:
            raw_timetag, _ = osc_types.get_uint64(self._dgram, index)
            self._timetag = ntp.parse_timestamp(raw_timetag)
            self._timestamp, index = osc_types.get_date(self._dgram, index)
        except osc_types.ParseError as pe:
            raise ParseError(f"Could not get the date from the datagram: {pe}") from pe
        # Get the contents as a list of OscBundle and OscMessage.
        self._contents = self._parse_contents(index, _depth)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}("
            f"timetag={self._timetag!r}, "
            f"num_contents={len(self._contents)})"
        )

    def _parse_contents(
        self, index: int, _depth: int = 0
    ) -> list["OscBundle | osc_message.OscMessage"]:
        contents: list[OscBundle | osc_message.OscMessage] = []

        try:
            # An OSC Bundle Element consists of its size and its contents.
            # The size is an int32 representing the number of 8-bit bytes in the
            # contents, and will always be a multiple of 4. The contents are either
            # an OSC Message or an OSC Bundle.
            while index < len(self._dgram):
                # Get the sub content size.
                content_size, index = osc_types.get_int(self._dgram, index)
                if content_size <= 0 or content_size % 4:
                    raise ParseError(f"Invalid bundle element size: {content_size}")
                if content_size > len(self._dgram) - index:
                    raise ParseError("Bundle element exceeds the datagram length")
                # Get the datagram for the sub content.
                content_dgram = self._dgram[index : index + content_size]
                # Increment our position index up to the next possible content.
                index += content_size
                # Parse the content into an OSC message or bundle.
                if OscBundle.dgram_is_bundle(content_dgram):
                    contents.append(OscBundle(content_dgram, _depth=_depth + 1))
                elif osc_message.OscMessage.dgram_is_message(content_dgram):
                    contents.append(osc_message.OscMessage(content_dgram))
                else:
                    logging.warning(
                        f"Could not identify content type of dgram {content_dgram!r}"
                    )
        except (osc_types.ParseError, osc_message.ParseError, IndexError) as e:
            raise ParseError(f"Could not parse a content datagram: {e}") from e

        return contents

    @staticmethod
    def dgram_is_bundle(dgram: bytes) -> bool:
        """Returns whether this datagram starts like an OSC bundle."""
        return dgram.startswith(_BUNDLE_PREFIX)

    @property
    def timestamp(self) -> float:
        """Returns the timestamp associated with this bundle."""
        return self._timestamp

    @property
    def timetag(self) -> ntp.Timestamp:
        """Returns the 64-bit NTP timetag ``(seconds, fraction)`` of this bundle.

        Per the OSC 1.0 specification, ``seconds`` is the 32-bit unsigned count
        since January 1, 1900 UTC and ``fraction`` is the 32-bit fractional
        second. ``Timestamp(0, 1)`` represents OSC "immediately".
        """
        return self._timetag

    @property
    def num_contents(self) -> int:
        """Shortcut for ``len(list(bundle))`` returning the number of elements."""
        return len(self._contents)

    @property
    def size(self) -> int:
        """Returns the length of the datagram for this bundle."""
        return len(self._dgram)

    @property
    def dgram(self) -> bytes:
        """Returns the datagram from which this bundle was built."""
        return self._dgram

    def content(self, index: int) -> "OscBundle | osc_message.OscMessage":
        """Returns the bundle's content 0-indexed."""
        return self._contents[index]

    def __iter__(self) -> Iterator["OscBundle | osc_message.OscMessage"]:
        """Returns an iterator over the bundle's content."""
        return iter(self._contents)
