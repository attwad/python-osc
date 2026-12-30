"""Use OSC packets to parse incoming UDP packets into messages or bundles.

It lets you access easily to OscMessage and OscBundle instances in the packet.
"""

import enum
import time
from collections.abc import Iterator
from typing import Final, Literal, NamedTuple, Self

from pythonosc import osc_bundle, osc_message
from pythonosc.parsing import ntp, osc_types


class _Unset(enum.Enum):
    UNSET = object()


_UNSET: Final = _Unset.UNSET


class _TimedMessageBase(NamedTuple):
    time: float
    message: osc_message.OscMessage


class TimedMessage(_TimedMessageBase):
    """A message extracted from an OscPacket along with its execution time.

    Unpacks as ``(time, message)`` for backwards compatibility. When the
    message came from an :class:`~pythonosc.osc_bundle.OscBundle`, ``timetag``
    holds the bundle's exact 64-bit NTP
    :class:`~pythonosc.parsing.ntp.Timestamp` and ``timestamp`` holds its raw
    Unix-epoch float (or ``osc_types.IMMEDIATELY``); for a standalone
    :class:`~pythonosc.osc_message.OscMessage`, both are ``None``.
    """

    # Named tuple construction via _make() bypasses __new__.
    timetag: ntp.Timestamp | None = None
    timestamp: float | None = None

    def __new__(
        cls,
        time: float,
        message: osc_message.OscMessage,
        *,
        timetag: ntp.Timestamp | None = None,
        timestamp: float | None = None,
    ) -> Self:
        self = super().__new__(cls, time, message)
        self.timetag = timetag
        self.timestamp = timestamp
        return self

    def _replace(
        self,
        /,
        *,
        time: float | Literal[_Unset.UNSET] = _UNSET,
        message: osc_message.OscMessage | Literal[_Unset.UNSET] = _UNSET,
    ) -> Self:
        new_time = self.time if time is _UNSET else time
        new_message = self.message if message is _UNSET else message
        result = super()._replace(time=new_time, message=new_message)
        result.timetag = self.timetag
        result.timestamp = self.timestamp
        return result

    __replace__ = _replace


class ParseError(Exception):
    """Base error thrown when a packet could not be parsed."""


def _bundle_exec_time(timestamp: float, now: float) -> float:
    """Returns the effective execution time for a bundle relative to ``now``."""
    return now if timestamp == osc_types.IMMEDIATELY or timestamp < now else timestamp


def _timed_msg_of_bundle(
    bundle: osc_bundle.OscBundle,
    now: float,
    max_depth: int = osc_bundle.MAX_BUNDLE_DEPTH,
) -> list[TimedMessage]:
    """Returns messages contained in nested bundles as a list of TimedMessage."""
    if max_depth <= 0:
        raise ParseError(f"Bundle nesting depth exceeds maximum of {max_depth}")
    msgs: list[TimedMessage] = []
    root_exec_time = _bundle_exec_time(bundle.timestamp, now)
    stack: list[
        tuple[
            Iterator[osc_bundle.OscBundle | osc_message.OscMessage],
            float,
            float,
            ntp.Timestamp,
            int,
        ]
    ] = [(iter(bundle), root_exec_time, bundle.timestamp, bundle.timetag, 0)]
    while stack:
        contents_iter, exec_time, timestamp, timetag, depth = stack[-1]
        try:
            content = next(contents_iter)
        except StopIteration:
            stack.pop()
            continue
        if isinstance(content, osc_message.OscMessage):
            msgs.append(
                TimedMessage(
                    exec_time,
                    content,
                    timetag=timetag,
                    timestamp=timestamp,
                )
            )
        else:
            next_depth = depth + 1
            if next_depth >= max_depth:
                raise ParseError(f"Bundle nesting depth exceeds maximum of {max_depth}")
            child_exec_time = max(
                exec_time,
                _bundle_exec_time(content.timestamp, now),
            )
            stack.append(
                (
                    iter(content),
                    child_exec_time,
                    content.timestamp,
                    content.timetag,
                    next_depth,
                )
            )
    return msgs


class OscPacket:
    """Unit of transmission of the OSC protocol.

    Any application that sends OSC Packets is an OSC Client.
    Any application that receives OSC Packets is an OSC Server.
    """

    def __init__(self, dgram: bytes) -> None:
        """Initialize an OscPacket with the given datagram.

        Args:
            dgram: The raw datagram holding the OSC packet.

        Raises:
            ParseError: If the datagram could not be parsed.
        """
        now = time.time()
        try:
            if osc_bundle.OscBundle.dgram_is_bundle(dgram):
                self._messages = sorted(
                    _timed_msg_of_bundle(osc_bundle.OscBundle(dgram), now),
                    key=lambda x: x.time,
                )
            elif osc_message.OscMessage.dgram_is_message(dgram):
                self._messages = [TimedMessage(now, osc_message.OscMessage(dgram))]
            else:
                # Empty packet, should not happen as per the spec but heh, UDP...
                raise ParseError(
                    "OSC Packet should at least contain an OscMessage or an OscBundle."
                )
        except (osc_bundle.ParseError, osc_message.ParseError) as pe:
            raise ParseError(f"Could not parse packet {pe}") from pe

    @property
    def messages(self) -> list[TimedMessage]:
        """Returns asc-time-sorted TimedMessages of the messages in this packet."""
        return self._messages
