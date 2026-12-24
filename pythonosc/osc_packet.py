"""Use OSC packets to parse incoming UDP packets into messages or bundles.

It lets you access easily to OscMessage and OscBundle instances in the packet.
"""

import time

from pythonosc.parsing import osc_types
from pythonosc import osc_bundle
from pythonosc import osc_message

from typing import Any, Iterator, List, NamedTuple, Tuple

# A namedtuple as returned my the _timed_msg_of_bundle function.
# 1) the system time at which the message should be executed
#    in seconds since the epoch.
# 2) the actual message.
TimedMessage = NamedTuple(
    "TimedMessage",
    [
        ("time", float),
        ("message", osc_message.OscMessage),
    ],
)


class ParseError(Exception):
    """Base error thrown when a packet could not be parsed."""


def _timed_msg_of_bundle(
    bundle: osc_bundle.OscBundle,
    now: float,
    max_depth: int = osc_bundle.MAX_BUNDLE_DEPTH,
) -> List[TimedMessage]:
    """Returns messages contained in nested bundles as a list of TimedMessage."""
    if max_depth <= 0:
        raise ParseError(f"Bundle nesting depth exceeds maximum of {max_depth}")
    msgs: List[TimedMessage] = []
    stack: List[Tuple[Iterator[Any], float, int]] = [
        (iter(bundle), bundle.timestamp, 0)
    ]
    while stack:
        contents_iter, timestamp, depth = stack[-1]
        try:
            content = next(contents_iter)
        except StopIteration:
            stack.pop()
            continue
        if type(content) is osc_message.OscMessage:
            if timestamp == osc_types.IMMEDIATELY or timestamp < now:
                msgs.append(TimedMessage(now, content))
            else:
                msgs.append(TimedMessage(timestamp, content))
        else:
            next_depth = depth + 1
            if next_depth >= max_depth:
                raise ParseError(f"Bundle nesting depth exceeds maximum of {max_depth}")
            stack.append((iter(content), content.timestamp, next_depth))
    return msgs


class OscPacket(object):
    """Unit of transmission of the OSC protocol.

    Any application that sends OSC Packets is an OSC Client.
    Any application that receives OSC Packets is an OSC Server.
    """

    def __init__(self, dgram: bytes) -> None:
        """Initialize an OdpPacket with the given UDP datagram.

        Args:
          - dgram: the raw UDP datagram holding the OSC packet.

        Raises:
          - ParseError if the datagram could not be parsed.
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
            raise ParseError(f"Could not parse packet {pe}")

    @property
    def messages(self) -> List[TimedMessage]:
        """Returns asc-time-sorted TimedMessages of the messages in this packet."""
        return self._messages
