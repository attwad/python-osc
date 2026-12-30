import asyncio
import socket
import unittest
from unittest import mock

from pythonosc import (
    osc_bundle_builder,
    osc_message,
    osc_message_builder,
    osc_packet,
    tcp_client,
)
from pythonosc.dispatcher import Dispatcher
from pythonosc.parsing import slip


class _FalsyDispatcher(Dispatcher):
    def __bool__(self) -> bool:
        return False


class TestTcpClient(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_client(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        mock_send = mock.Mock()
        mock_recv = mock.Mock()
        mock_send.return_value = None
        mock_recv.return_value = ""

        mock_socket.sendall = mock_send
        mock_socket.recv = mock_recv
        msg = osc_message_builder.OscMessageBuilder("/").build()
        with tcp_client.TCPClient("::1", 31337) as client:
            client.send(msg)
        mock_socket.sendall.assert_called_once_with(slip.encode(msg.dgram))

    @mock.patch("socket.socket")
    def test_simple_client(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        mock_send = mock.Mock()
        mock_recv = mock.Mock()
        mock_send.return_value = None
        mock_recv.return_value = ""

        mock_socket.sendall = mock_send
        mock_socket.recv = mock_recv
        with tcp_client.SimpleTCPClient("::1", 31337) as client:
            client.send_message("/", [])
        mock_socket.sendall.assert_called_once()

    @mock.patch("socket.socket")
    def test_default_family_resolves_ipv6_and_ipv4(self, mock_socket_ctor):
        with tcp_client.TCPClient("::1", 31337) as client_v6:
            self.assertEqual(client_v6.family, socket.AF_INET6)
        self.assertEqual(mock_socket_ctor.call_args.args[0], socket.AF_INET6)

        with tcp_client.TCPClient("127.0.0.1", 31337) as client_v4:
            self.assertEqual(client_v4.family, socket.AF_INET)
        self.assertEqual(mock_socket_ctor.call_args.args[0], socket.AF_INET)

    @mock.patch("socket.socket")
    def test_connect_failure_closes_socket(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        mock_socket.connect.side_effect = OSError("connection refused")

        with self.assertRaises(OSError):
            tcp_client.TCPClient("127.0.0.1", 31337)

        mock_socket.close.assert_called_once()

    @mock.patch("socket.getaddrinfo")
    @mock.patch("socket.socket")
    def test_connect_fallback_closes_failed_socket(
        self, mock_socket_ctor, mock_getaddrinfo
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 31337, 0, 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 31337)),
        ]
        failed_sock = mock.Mock()
        failed_sock.connect.side_effect = OSError("ipv6 refused")
        ok_sock = mock.Mock()
        mock_socket_ctor.side_effect = [failed_sock, ok_sock]

        with tcp_client.TCPClient("localhost", 31337) as client:
            self.assertIs(client.socket, ok_sock)
            self.assertEqual(client.family, socket.AF_INET)

        failed_sock.close.assert_called_once()
        ok_sock.connect.assert_called_once_with(("127.0.0.1", 31337))
        ok_sock.close.assert_called_once()

    @mock.patch("socket.getaddrinfo", return_value=[])
    def test_empty_getaddrinfo_raises_oserror(self, _mock_getaddrinfo):
        with self.assertRaises(OSError):
            tcp_client.TCPClient("localhost", 31337)

    @mock.patch("socket.socket")
    def test_receive_returns_immediately_on_persistent_connection(
        self, mock_socket_ctor
    ):
        msg = osc_message_builder.OscMessageBuilder("/ping").build()
        encoded = slip.encode(msg.dgram)
        mock_socket = mock_socket_ctor.return_value

        def fail_if_called_again(_bufsize: int) -> bytes:
            raise AssertionError("recv() should not block for a second read")

        mock_socket.recv.side_effect = [encoded, fail_if_called_again]

        with tcp_client.TCPClient("127.0.0.1", 31337, timeout=None) as client:
            received = client.receive()

        self.assertEqual(received, [msg.dgram])
        self.assertEqual(mock_socket.recv.call_count, 1)

    @mock.patch("socket.socket")
    def test_receive_reassembles_fragmented_message_then_returns(
        self, mock_socket_ctor
    ):
        msg = osc_message_builder.OscMessageBuilder("/split").build()
        encoded = slip.encode(msg.dgram)
        mid = len(encoded) // 2
        mock_socket = mock_socket_ctor.return_value
        mock_socket.recv.side_effect = [
            encoded[:mid],
            encoded[mid:],
            TimeoutError("should not be reached"),
        ]

        with tcp_client.TCPClient("127.0.0.1", 31337) as client:
            received = client.receive()

        self.assertEqual(received, [msg.dgram])
        self.assertEqual(mock_socket.recv.call_count, 2)

    @mock.patch("socket.socket")
    def test_receive_preserves_trailing_partial_for_next_call(self, mock_socket_ctor):
        msg1 = osc_message_builder.OscMessageBuilder("/one").build()
        msg2 = osc_message_builder.OscMessageBuilder("/two").build()
        enc1 = slip.encode(msg1.dgram)
        enc2 = slip.encode(msg2.dgram)
        mid = len(enc2) // 2

        mock_socket = mock_socket_ctor.return_value
        mock_socket.recv.side_effect = [enc1 + enc2[:mid], enc2[mid:]]

        with tcp_client.TCPClient("127.0.0.1", 31337) as client:
            self.assertEqual(client.receive(), [msg1.dgram])
            self.assertEqual(client.receive(), [msg2.dgram])
        self.assertEqual(mock_socket.recv.call_count, 2)

    @mock.patch("socket.socket")
    def test_simple_client_get_messages_yields_without_waiting_for_timeout(
        self, mock_socket_ctor
    ):
        msg = osc_message_builder.OscMessageBuilder("/hello").build()
        encoded = slip.encode(msg.dgram)
        mock_socket = mock_socket_ctor.return_value
        mock_socket.recv.side_effect = [encoded, TimeoutError("unexpected second recv")]

        with tcp_client.SimpleTCPClient("127.0.0.1", 31337) as client:
            first = next(client.get_messages(timeout=30.0))

        self.assertEqual(first.address, "/hello")
        self.assertEqual(mock_socket.recv.call_count, 1)

    def test_receive_persistent_socketpair_no_timeout(self):
        client_sock, peer_sock = socket.socketpair()
        try:
            msg = osc_message_builder.OscMessageBuilder("/live").build()
            peer_sock.sendall(slip.encode(msg.dgram))

            with mock.patch("socket.socket"):
                client = tcp_client.TCPClient("127.0.0.1", 31337, timeout=None)
            client.socket = client_sock
            try:
                received = client.receive()
            finally:
                client.close()

            self.assertEqual(received, [msg.dgram])
        finally:
            peer_sock.close()
            client_sock.close()

    @mock.patch("socket.socket")
    def test_receive_malformed_slip_resets_parser_and_raises(self, mock_socket_ctor):
        msg = osc_message_builder.OscMessageBuilder("/ok").build()
        valid_frame = slip.encode(msg.dgram)
        mock_socket = mock_socket_ctor.return_value
        mock_socket.recv.side_effect = [b"\xc0\xdb\x00\xc0", valid_frame, b""]

        with tcp_client.TCPClient("127.0.0.1", 31337) as client:
            with self.assertRaises(slip.ProtocolError):
                client.receive()
            self.assertEqual(client._parser.remaining, b"")
            self.assertEqual(client.receive(), [msg.dgram])

    @mock.patch("socket.socket")
    def test_receive_oversized_frame_resets_parser_and_raises(self, mock_socket_ctor):
        msg = osc_message_builder.OscMessageBuilder("/ok").build()
        valid_frame = slip.encode(msg.dgram)
        mock_socket = mock_socket_ctor.return_value
        mock_socket.recv.side_effect = [
            b"\xc0partial",
            b"a" * (1048576 + 1),
            valid_frame,
            b"",
        ]

        with tcp_client.TCPClient("127.0.0.1", 31337) as client:
            with self.assertRaises(ValueError):
                client.receive()
            self.assertEqual(client._parser.remaining, b"")
            self.assertEqual(client.receive(), [msg.dgram])

    def test_receive_with_zero_timeout_polls_and_restores_timeout(self):
        with socket.create_server(("127.0.0.1", 0)) as server:
            port = server.getsockname()[1]
            with tcp_client.TCPClient("127.0.0.1", port, timeout=5.0) as client:
                self.assertEqual(client.receive(timeout=0), [])
                self.assertEqual(client.socket.gettimeout(), 5.0)

    @mock.patch("pythonosc.tcp_client.time.monotonic")
    @mock.patch("socket.socket")
    def test_receive_enforces_total_timeout_deadline_with_trickling_chunks(
        self, mock_socket_ctor, mock_monotonic
    ):
        mock_socket = mock_socket_ctor.return_value
        mock_socket.recv.side_effect = [b"\xc0/a", b"bc", b"de", b"should-not-read"]
        # Deadline = 100.0 + 0.5 = 100.5; subsequent checks see 0.5, 0.3, 0.05, -0.05
        mock_monotonic.side_effect = [100.0, 100.0, 100.2, 100.45, 100.55]

        with tcp_client.TCPClient("127.0.0.1", 31337, timeout=30.0) as client:
            received = client.receive(timeout=0.5)
            self.assertEqual(received, [])
            self.assertEqual(client._parser.remaining, b"/abcde")

        self.assertEqual(mock_socket.recv.call_count, 3)
        timeout_calls = [call.args[0] for call in mock_socket.settimeout.call_args_list]
        # Connect settimeout(30.0), then remaining 0.5, 0.3, 0.05, then restore 30.0
        self.assertEqual(timeout_calls[0], 30.0)
        self.assertAlmostEqual(timeout_calls[1], 0.5)
        self.assertAlmostEqual(timeout_calls[2], 0.3)
        self.assertAlmostEqual(timeout_calls[3], 0.05)
        self.assertEqual(timeout_calls[4], 30.0)
        self.assertEqual(len(timeout_calls), 5)

    @mock.patch("socket.socket")
    def test_custom_max_buffer_size(self, mock_socket_ctor):
        msg = osc_message_builder.build_msg("/a")
        valid_frame = slip.encode(msg.dgram)
        mock_socket = mock_socket_ctor.return_value
        mock_socket.recv.side_effect = [
            b"\xc0" + b"a" * 17,
            valid_frame,
        ]

        with tcp_client.TCPClient("127.0.0.1", 31337, max_buffer_size=16) as client:
            self.assertEqual(client._parser.max_buffer_size, 16)
            with self.assertRaises(ValueError):
                client.receive()
            self.assertEqual(client._parser.remaining, b"")
            self.assertEqual(client.receive(), [msg.dgram])

    @mock.patch("socket.socket")
    def test_tcp_dispatch_client_dispatcher_initialization(self, _mock_socket_ctor):
        with tcp_client.TCPDispatchClient("127.0.0.1", 31337) as default_client:
            self.assertIsInstance(default_client.dispatcher, Dispatcher)

        falsy_dispatcher = _FalsyDispatcher()
        with tcp_client.TCPDispatchClient(
            "127.0.0.1", 31337, dispatcher=falsy_dispatcher, max_buffer_size=32
        ) as custom_client:
            self.assertIs(custom_client.dispatcher, falsy_dispatcher)
            self.assertEqual(custom_client._parser.max_buffer_size, 32)

    @mock.patch("socket.socket")
    def test_tcp_dispatch_client_send_and_handle_messages(self, mock_socket_ctor):
        msg = osc_message_builder.build_msg("/reply", 42)
        mock_socket = mock_socket_ctor.return_value
        mock_socket.recv.side_effect = [
            slip.encode(msg.dgram),
            TimeoutError(),
            TimeoutError(),
        ]

        received: list[tuple[str, int]] = []
        dispatcher = Dispatcher()
        dispatcher.map("/reply", lambda addr, val: received.append((addr, val)))

        with tcp_client.TCPDispatchClient(
            "127.0.0.1", 31337, dispatcher=dispatcher
        ) as client:
            client.send_message("/ping", 1)
            client.handle_messages(timeout=0.1)
            with self.assertWarns(DeprecationWarning):
                client.handle_messages(timeout_sec=0.1)
            with self.assertRaises(TypeError):
                client.handle_messages(timeout=0.1, timeout_sec=0.1)

        mock_socket.sendall.assert_called_once()
        self.assertEqual(received, [("/reply", 42)])


class TestAsyncTcpClient(unittest.IsolatedAsyncioTestCase):
    @mock.patch("asyncio.open_connection")
    async def test_send(self, mock_socket_ctor):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_socket_ctor.return_value = (mock_reader, mock_writer)
        loop = asyncio.get_running_loop()
        loop.set_debug(False)
        msg = osc_message_builder.OscMessageBuilder("/").build()
        async with tcp_client.AsyncTCPClient("::1", 31337) as client:
            await client.send(msg)

        self.assertTrue(mock_writer.write.called)
        mock_writer.write.assert_called_once_with(slip.encode(msg.dgram))

    @mock.patch("asyncio.open_connection")
    async def test_send_message_calls_send_with_msg(self, mock_socket_ctor):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_socket_ctor.return_value = (mock_reader, mock_writer)
        async with tcp_client.AsyncSimpleTCPClient("::1", 31337) as client:
            await client.send_message("/address", 1)
        self.assertTrue(mock_writer.write.called)

    @mock.patch("asyncio.open_connection")
    async def test_open_passes_family_to_open_connection(self, mock_open_conn):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()
        mock_writer.can_write_eof.return_value = True
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("::1", 31337):
            pass
        mock_open_conn.assert_awaited_with("::1", 31337, family=socket.AF_UNSPEC)

        async with tcp_client.AsyncTCPClient("::1", 31337, family=socket.AF_INET6):
            pass
        mock_open_conn.assert_awaited_with("::1", 31337, family=socket.AF_INET6)

    @mock.patch("asyncio.open_connection")
    async def test_open_honors_connect_timeout(self, mock_open_conn):
        never = asyncio.Event()

        async def hang(*args, **kwargs):
            await never.wait()

        mock_open_conn.side_effect = hang

        client = tcp_client.AsyncTCPClient("127.0.0.1", 31337, timeout=0.01)
        with self.assertRaises(TimeoutError):
            async with client:
                pass

        self.assertIsNone(client.reader)
        self.assertIsNone(client.writer)
        await client.close()

    @mock.patch("asyncio.open_connection")
    async def test_open_with_none_timeout_succeeds(self, mock_open_conn):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()
        mock_writer.can_write_eof.return_value = False
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient(
            "127.0.0.1", 31337, timeout=None
        ) as client:
            self.assertIs(client.reader, mock_reader)
            self.assertIs(client.writer, mock_writer)

    @mock.patch("asyncio.open_connection")
    async def test_close_skips_write_eof_when_unsupported(self, mock_open_conn):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()
        mock_writer.can_write_eof.return_value = False
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337):
            pass

        mock_writer.can_write_eof.assert_called_once()
        mock_writer.write_eof.assert_not_called()
        mock_writer.close.assert_called_once()
        mock_writer.wait_closed.assert_awaited_once()

    @mock.patch("asyncio.open_connection")
    async def test_close_calls_write_eof_when_supported(self, mock_open_conn):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()
        mock_writer.can_write_eof.return_value = True
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337):
            pass

        mock_writer.can_write_eof.assert_called_once()
        mock_writer.write_eof.assert_called_once()
        mock_writer.close.assert_called_once()
        mock_writer.wait_closed.assert_awaited_once()

    async def test_close_without_open_is_safe(self):
        client = tcp_client.AsyncTCPClient("127.0.0.1", 31337)
        await client.close()

    @mock.patch("asyncio.open_connection", side_effect=OSError("connection refused"))
    async def test_close_after_failed_open_is_safe(self, _mock_open_conn):
        client = tcp_client.AsyncTCPClient("127.0.0.1", 31337)
        with self.assertRaises(OSError):
            await client.__open__()
        await client.close()

    @mock.patch("asyncio.open_connection")
    async def test_close_suppresses_oserror_on_disconnected_peer(self, mock_open_conn):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()
        mock_writer.can_write_eof.return_value = True
        mock_writer.write_eof.side_effect = ConnectionResetError("reset")
        mock_writer.wait_closed = mock.AsyncMock(side_effect=BrokenPipeError("broken"))
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337):
            pass

        mock_writer.close.assert_called_once()
        mock_writer.wait_closed.assert_awaited_once()

    @mock.patch("asyncio.open_connection")
    async def test_receive_returns_immediately_on_persistent_connection(
        self, mock_open_conn
    ):
        msg = osc_message_builder.OscMessageBuilder("/ping").build()
        encoded = slip.encode(msg.dgram)

        calls = 0

        async def read_once_then_hang(_n: int) -> bytes:
            nonlocal calls
            calls += 1
            if calls == 1:
                return encoded
            await asyncio.sleep(10.0)
            return b""

        mock_reader = mock.Mock()
        mock_reader.read = read_once_then_hang
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient(
            "127.0.0.1", 31337, timeout=None
        ) as client:
            received = await asyncio.wait_for(client.receive(), timeout=0.5)

        self.assertEqual(received, [msg.dgram])
        self.assertEqual(calls, 1)

    @mock.patch("asyncio.open_connection")
    async def test_receive_reassembles_fragmented_message_then_returns(
        self, mock_open_conn
    ):
        msg = osc_message_builder.OscMessageBuilder("/split").build()
        encoded = slip.encode(msg.dgram)
        mid = len(encoded) // 2

        chunks = [encoded[:mid], encoded[mid:]]
        calls = 0

        async def read_chunks(_n: int) -> bytes:
            nonlocal calls
            idx = calls
            calls += 1
            if idx < len(chunks):
                return chunks[idx]
            await asyncio.sleep(10.0)
            return b""

        mock_reader = mock.Mock()
        mock_reader.read = read_chunks
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337) as client:
            received = await asyncio.wait_for(client.receive(timeout=30.0), timeout=0.5)

        self.assertEqual(received, [msg.dgram])
        self.assertEqual(calls, 2)

    @mock.patch("asyncio.open_connection")
    async def test_receive_preserves_trailing_partial_for_next_call(
        self, mock_open_conn
    ):
        msg1 = osc_message_builder.OscMessageBuilder("/one").build()
        msg2 = osc_message_builder.OscMessageBuilder("/two").build()
        enc1 = slip.encode(msg1.dgram)
        enc2 = slip.encode(msg2.dgram)
        mid = len(enc2) // 2

        mock_reader = mock.Mock()
        mock_reader.read = mock.AsyncMock(side_effect=[enc1 + enc2[:mid], enc2[mid:]])
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337) as client:
            self.assertEqual(await client.receive(), [msg1.dgram])
            self.assertEqual(await client.receive(), [msg2.dgram])
        self.assertEqual(mock_reader.read.call_count, 2)

    @mock.patch("asyncio.open_connection")
    async def test_async_simple_client_get_messages_yields_without_waiting_for_timeout(
        self, mock_open_conn
    ):
        msg = osc_message_builder.OscMessageBuilder("/hello").build()
        encoded = slip.encode(msg.dgram)

        calls = 0

        async def read_once_then_hang(_n: int) -> bytes:
            nonlocal calls
            calls += 1
            if calls == 1:
                return encoded
            await asyncio.sleep(10.0)
            return b""

        mock_reader = mock.Mock()
        mock_reader.read = read_once_then_hang
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncSimpleTCPClient("127.0.0.1", 31337) as client:
            gen = client.get_messages(timeout=30.0)
            first = await asyncio.wait_for(gen.__anext__(), timeout=0.5)
            await gen.aclose()

        self.assertEqual(first.address, "/hello")
        self.assertEqual(calls, 1)

    async def test_receive_persistent_socketpair_no_timeout(self):
        client_sock, peer_sock = socket.socketpair()
        try:
            msg = osc_message_builder.OscMessageBuilder("/live-async").build()
            peer_sock.sendall(slip.encode(msg.dgram))

            reader, writer = await asyncio.open_connection(sock=client_sock)
            client = tcp_client.AsyncTCPClient("127.0.0.1", 31337, timeout=None)
            client.reader = reader
            client.writer = writer
            try:
                received = await asyncio.wait_for(client.receive(), timeout=0.5)
            finally:
                await client.close()

            self.assertEqual(received, [msg.dgram])
        finally:
            peer_sock.close()

    @mock.patch("asyncio.open_connection")
    async def test_receive_malformed_slip_resets_parser_and_raises(
        self, mock_open_conn
    ):
        msg = osc_message_builder.OscMessageBuilder("/ok").build()
        valid_frame = slip.encode(msg.dgram)
        mock_reader = mock.Mock()
        mock_reader.read = mock.AsyncMock(
            side_effect=[b"\xc0\xdb\x00\xc0", valid_frame, b""]
        )
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337) as client:
            with self.assertRaises(slip.ProtocolError):
                await client.receive()
            self.assertEqual(client._parser.remaining, b"")
            self.assertEqual(await client.receive(), [msg.dgram])

    @mock.patch("asyncio.open_connection")
    async def test_receive_oversized_frame_resets_parser_and_raises(
        self, mock_open_conn
    ):
        msg = osc_message_builder.OscMessageBuilder("/ok").build()
        valid_frame = slip.encode(msg.dgram)
        mock_reader = mock.Mock()
        mock_reader.read = mock.AsyncMock(
            side_effect=[b"\xc0partial", b"a" * (1048576 + 1), valid_frame, b""]
        )
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337) as client:
            with self.assertRaises(ValueError):
                await client.receive()
            self.assertEqual(client._parser.remaining, b"")
            self.assertEqual(await client.receive(), [msg.dgram])

    @mock.patch("asyncio.open_connection")
    async def test_receive_timeout_returns_collected_messages(self, mock_open_conn):
        msg = osc_message_builder.OscMessageBuilder("/ping").build()
        encoded = slip.encode(msg.dgram)

        calls = 0

        async def slow_read(_n: int) -> bytes:
            nonlocal calls
            calls += 1
            if calls == 1:
                return encoded
            await asyncio.sleep(1.0)
            return b""

        mock_reader = mock.Mock()
        mock_reader.read = slow_read
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337) as client:
            received = await client.receive(timeout=0.01)

        self.assertEqual(received, [msg.dgram])

    async def test_receive_with_zero_timeout_returns_buffered_data(self):
        msg = osc_message_builder.build_msg("/a")
        reader = asyncio.StreamReader()
        reader.feed_data(slip.encode(msg.dgram))
        client = tcp_client.AsyncTCPClient("127.0.0.1", 9)
        client.reader = reader

        self.assertEqual(await client.receive(timeout=0), [msg.dgram])
        self.assertEqual(await client.receive(timeout=0), [])

    async def test_receive_with_zero_timeout_keeps_a_partial_frame(self):
        msg = osc_message_builder.build_msg("/a")
        frame = slip.encode(msg.dgram)
        reader = asyncio.StreamReader()
        reader.feed_data(frame[:5])
        client = tcp_client.AsyncTCPClient("127.0.0.1", 9)
        client.reader = reader

        self.assertEqual(await client.receive(timeout=0), [])
        reader.feed_data(frame[5:])
        self.assertEqual(await client.receive(timeout=0), [msg.dgram])

    @mock.patch("asyncio.open_connection")
    async def test_receive_timeout_returns_empty_when_no_data(self, mock_open_conn):
        async def hang(_n: int) -> bytes:
            await asyncio.sleep(1.0)
            return b""

        mock_reader = mock.Mock()
        mock_reader.read = hang
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337) as client:
            received = await client.receive(timeout=0.01)

        self.assertEqual(received, [])

    @mock.patch("asyncio.open_connection")
    async def test_receive_enforces_total_timeout_deadline_with_trickling_chunks(
        self, mock_open_conn
    ):
        calls = 0

        async def trickle(_n: int) -> bytes:
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.02)
            return b"/a" if calls == 1 else b"b"

        mock_reader = mock.Mock()
        mock_reader.read = trickle
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient("127.0.0.1", 31337) as client:
            received = await asyncio.wait_for(client.receive(timeout=0.05), timeout=0.5)
            self.assertEqual(received, [])
            self.assertGreaterEqual(calls, 1)
            self.assertLess(calls, 5)
            self.assertTrue(client._parser.remaining.startswith(b"/a"))

    async def test_receive_raises_when_not_connected(self):
        client = tcp_client.AsyncTCPClient("127.0.0.1", 31337)
        with self.assertRaises(RuntimeError):
            await client.receive()

    @mock.patch("asyncio.open_connection")
    async def test_custom_max_buffer_size(self, mock_open_conn):
        msg = osc_message_builder.build_msg("/a")
        valid_frame = slip.encode(msg.dgram)
        mock_reader = mock.Mock()
        mock_reader.read = mock.AsyncMock(
            side_effect=[b"\xc0" + b"a" * 17, valid_frame]
        )
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient(
            "127.0.0.1", 31337, max_buffer_size=16
        ) as client:
            self.assertEqual(client._parser.max_buffer_size, 16)
            with self.assertRaises(ValueError):
                await client.receive()
            self.assertEqual(client._parser.remaining, b"")
            self.assertEqual(await client.receive(), [msg.dgram])

    @mock.patch("asyncio.open_connection")
    async def test_async_dispatch_client_inherits_simple_client(self, mock_open_conn):
        self.assertTrue(
            issubclass(
                tcp_client.AsyncDispatchTCPClient, tcp_client.AsyncSimpleTCPClient
            )
        )
        msg1 = osc_message_builder.build_msg("/first", 1)
        msg2 = osc_message_builder.build_msg("/second", 2)
        mock_reader = mock.Mock()
        mock_reader.read = mock.AsyncMock(
            side_effect=[
                slip.encode(msg1.dgram),
                b"",
                slip.encode(msg2.dgram),
                b"",
            ]
        )
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        dispatched: list[tuple[str, int]] = []
        dispatcher = Dispatcher()
        dispatcher.map("/second", lambda addr, val: dispatched.append((addr, val)))

        async with tcp_client.AsyncDispatchTCPClient(
            "127.0.0.1", 31337, dispatcher=dispatcher
        ) as client:
            await client.send_message("/ping", 99)
            got = [m async for m in client.get_messages(timeout=0.1)]
            await client.handle_messages(timeout=0.1)

        mock_writer.write.assert_called_once()
        self.assertEqual([m.address for m in got], ["/first"])
        self.assertEqual(dispatched, [("/second", 2)])

    @mock.patch("asyncio.open_connection")
    async def test_async_dispatch_client_dispatcher_initialization(
        self, mock_open_conn
    ):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncDispatchTCPClient(
            "127.0.0.1", 31337
        ) as default_client:
            self.assertIsInstance(default_client.dispatcher, Dispatcher)

        falsy_dispatcher = _FalsyDispatcher()
        async with tcp_client.AsyncDispatchTCPClient(
            "127.0.0.1", 31337, dispatcher=falsy_dispatcher, max_buffer_size=32
        ) as custom_client:
            self.assertIs(custom_client.dispatcher, falsy_dispatcher)
            self.assertEqual(custom_client._parser.max_buffer_size, 32)

    @mock.patch("socket.socket")
    def test_simple_tcp_client_get_messages_handles_bundle(self, mock_socket_ctor):
        empty_bundle = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        ).build()
        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(osc_message_builder.build_msg("/a", 1))
        bundle_builder.add_content(osc_message_builder.build_msg("/b", 2))
        bundle = bundle_builder.build()
        single = osc_message_builder.build_msg("/c", 3)

        mock_socket_ctor.return_value.recv.side_effect = [
            slip.encode(empty_bundle.dgram)
            + slip.encode(bundle.dgram)
            + slip.encode(single.dgram),
            b"",
        ]
        with tcp_client.SimpleTCPClient("127.0.0.1", 31337) as client:
            got = list(client.get_messages())
        self.assertEqual(
            [(m.address, m.params) for m in got],
            [("/a", [1]), ("/b", [2]), ("/c", [3])],
        )

        mock_socket_ctor.return_value.recv.side_effect = [
            slip.encode(b"#bundle\x00"),
            b"",
        ]
        with (
            tcp_client.SimpleTCPClient("127.0.0.1", 31337) as client,
            self.assertRaises(osc_message.ParseError) as ctx,
        ):
            list(client.get_messages())
        self.assertIsInstance(ctx.exception.__cause__, osc_packet.ParseError)

    @mock.patch("asyncio.open_connection")
    async def test_async_simple_tcp_client_get_messages_handles_bundle(
        self, mock_open_conn
    ):
        empty_bundle = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        ).build()
        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(osc_message_builder.build_msg("/a", 1))
        bundle_builder.add_content(osc_message_builder.build_msg("/b", 2))
        bundle = bundle_builder.build()
        single = osc_message_builder.build_msg("/c", 3)

        mock_reader = mock.Mock()
        mock_reader.read = mock.AsyncMock(
            side_effect=[
                slip.encode(empty_bundle.dgram)
                + slip.encode(bundle.dgram)
                + slip.encode(single.dgram),
                b"",
            ]
        )
        mock_writer = mock.Mock()
        mock_writer.drain = mock.AsyncMock()
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncSimpleTCPClient("127.0.0.1", 31337) as client:
            got = [m async for m in client.get_messages()]
        self.assertEqual(
            [(m.address, m.params) for m in got],
            [("/a", [1]), ("/b", [2]), ("/c", [3])],
        )

        mock_reader.read = mock.AsyncMock(
            side_effect=[slip.encode(b"#bundle\x00"), b""]
        )
        async with tcp_client.AsyncSimpleTCPClient("127.0.0.1", 31337) as client:
            with self.assertRaises(osc_message.ParseError) as ctx:
                [m async for m in client.get_messages()]
            self.assertIsInstance(ctx.exception.__cause__, osc_packet.ParseError)

    @mock.patch("asyncio.open_connection")
    async def test_send_enforces_timeout(self, mock_open_conn):
        mock_reader = mock.Mock()
        mock_writer = mock.Mock()

        async def stalled_drain() -> None:
            await asyncio.sleep(10.0)

        mock_writer.drain = stalled_drain
        mock_writer.wait_closed = mock.AsyncMock()
        mock_open_conn.return_value = (mock_reader, mock_writer)

        async with tcp_client.AsyncTCPClient(
            "127.0.0.1", 31337, timeout=0.05
        ) as client:
            with self.assertRaises(TimeoutError):
                await client.send(osc_message_builder.build_msg("/ping"))
            mock_writer.transport.abort.assert_called_once()
            self.assertIsNone(client.writer)
            self.assertIsNone(client.reader)

    @mock.patch("asyncio.open_connection")
    async def test_open_closes_previous_connection_on_reentry(self, mock_open_conn):
        reader1, writer1 = mock.Mock(), mock.Mock()
        writer1.can_write_eof.return_value = False
        writer1.wait_closed = mock.AsyncMock()
        reader2, writer2 = mock.Mock(), mock.Mock()
        writer2.can_write_eof.return_value = False
        writer2.wait_closed = mock.AsyncMock()
        mock_open_conn.side_effect = [(reader1, writer1), (reader2, writer2)]

        client = tcp_client.AsyncTCPClient("127.0.0.1", 31337)
        await client.open()
        await client.open()
        writer1.close.assert_called_once()
        writer1.wait_closed.assert_awaited_once()
        self.assertIs(client.writer, writer2)
        await client.close()
        writer2.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
