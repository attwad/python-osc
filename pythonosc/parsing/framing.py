"""OSC message codecs for different framing strategies."""

from abc import ABC, abstractmethod
from struct import pack, unpack_from

from pythonosc.parsing.slip import (
    END,
)
from pythonosc.parsing.slip import (
    decode as slip_decode,
)
from pythonosc.parsing.slip import (
    encode as slip_encode,
)


class Framing(ABC):
    """Base class for OSC stream framing strategies."""

    @abstractmethod
    def encode(self, dgram: bytes) -> bytes:
        """Encode a single OSC datagram for transmission on a byte stream.

        Args:
            dgram: Raw OSC datagram bytes.

        Returns:
            The framed byte sequence to write to the stream.
        """

    @abstractmethod
    def decode_stream(
        self, buf: bytes | bytearray, start: int = 0
    ) -> tuple[list[bytes], int]:
        """Decode complete OSC datagrams from a byte buffer.

        Args:
            buf: Bytes received from a stream.
            start: The index in ``buf`` to start decoding from.

        Returns:
            A tuple ``(messages, bytes consumed)``.
        """


class SLIPFraming(Framing):
    """SLIP (RFC 1055) framing for OSC 1.1.

    See the "OSC Delivery Specification 1.1" section from the 2009 NIME paper for details.
    """

    def encode(self, dgram: bytes) -> bytes:
        return slip_encode(dgram)

    def decode_stream(
        self, buf: bytes | bytearray, start: int = 0
    ) -> tuple[list[bytes], int]:
        pos = start
        messages = []

        while (end := buf.find(END, pos)) >= 0:
            if end > pos:
                messages.append(slip_decode(bytes(buf[pos:end])))
            pos = end + len(END)

        return messages, pos - start


class BinaryLengthFraming(Framing):
    """Length-prefixed framing for OSC 1.0.

    See the "OSC Packets" section from OSC 1.0 Specification for details.
    """

    def encode(self, dgram: bytes) -> bytes:
        if dgram:
            return pack("!I", len(dgram)) + dgram
        return b""

    def decode_stream(
        self, buf: bytes | bytearray, start: int = 0
    ) -> tuple[list[bytes], int]:
        messages = []
        pos = start

        while (data_pos := pos + 4) <= len(buf):
            (length,) = unpack_from("!I", buf, pos)
            end = data_pos + length

            if end > len(buf):
                break

            if length:
                messages.append(bytes(buf[data_pos:end]))

            pos = end

        return messages, pos - start


class FramingParser:
    """Stateful stream decoder for (framed) OSC byte stream.

    Not safe for concurrent use.

    Args:
        framing: Strategy used to decode buffered stream data.
        max_buffer_size: Maximum size in bytes of unconsumed pending stream data
            (including framing delimiters; must be a positive integer).

    Raises:
        ValueError: If ``max_buffer_size`` is not a positive ``int`` (or is a ``bool``).
    """

    __slots__ = ("buf", "framing", "max_buffer_size", "start")

    def __init__(self, framing: Framing, max_buffer_size: int = 1048576) -> None:
        if (
            isinstance(max_buffer_size, bool)
            or not isinstance(max_buffer_size, int)
            or max_buffer_size <= 0
        ):
            raise ValueError(
                f"max_buffer_size must be a positive integer, got {max_buffer_size!r}"
            )
        self.buf = bytearray()
        self.start = 0
        self.framing = framing
        self.max_buffer_size = max_buffer_size

    def feed(self, chunk: bytes | bytearray | memoryview) -> list[bytes]:
        """Append stream data to the internal buffer and return any complete OSC datagrams.

        Chunks larger than ``max_buffer_size`` are processed incrementally so
        multiple valid pipelined frames in a single read succeed as long as
        unconsumed pending bytes never exceed ``max_buffer_size``. On a framing
        or buffer-overflow error, the internal buffer is reset (discarding the
        failing chunk and any buffered partial frame) before re-raising.

        Args:
            chunk: Newly received bytes from the stream.

        Returns:
            A list of complete, decoded OSC datagrams.

        Raises:
            ValueError: If unconsumed pending bytes would exceed ``max_buffer_size``.
        """
        with memoryview(chunk) as raw:
            view: memoryview | bytes = (
                raw.cast("B") if raw.c_contiguous else raw.tobytes()
            )
            try:
                offset = 0
                chunk_len = len(view)
                all_messages: list[bytes] = []

                while True:
                    pending = len(self.buf) - self.start
                    space = self.max_buffer_size - pending
                    if offset < chunk_len:
                        if space <= 0:
                            oversize = pending + chunk_len - offset
                            self.reset()
                            raise ValueError(
                                f"Buffer is too large: {oversize} > {self.max_buffer_size}"
                            )
                        take = min(space, chunk_len - offset)
                        if len(self.buf) + take > self.max_buffer_size:
                            del self.buf[: self.start]
                            self.start = 0
                        self.buf.extend(view[offset : offset + take])
                        offset += take

                    try:
                        messages, consumed = self.framing.decode_stream(
                            self.buf, self.start
                        )
                    except Exception:
                        self.reset()
                        raise

                    available = len(self.buf) - self.start

                    assert 0 <= consumed <= available, (
                        f"misbehaving framing decoder: {consumed=} {available=}"
                    )

                    self.start += consumed
                    if self.start == len(self.buf):
                        del self.buf[:]
                        self.start = 0

                    all_messages.extend(messages)

                    if offset >= chunk_len:
                        break

                return all_messages
            finally:
                if isinstance(view, memoryview):
                    view.release()

    @property
    def remaining(self) -> bytes:
        """Return any unparsed bytes."""

        return bytes(self.buf[self.start :])

    def reset(self) -> None:
        """Clear the internal buffer (discard unparsed data)."""

        del self.buf[:]
        self.start = 0


#: Default OSC 1.1 SLIP stream framing codec instance.
SLIP_FRAMING: Framing = SLIPFraming()
#: OSC 1.0 binary length-prefixed stream framing codec instance.
BINARY_LENGTH_FRAMING: Framing = BinaryLengthFraming()
