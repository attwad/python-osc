import asyncio
import contextlib
import socket
import struct
import unittest
import unittest.mock as mock

from pythonosc import (
    dispatcher,
    osc_bundle_builder,
    osc_message_builder,
    osc_tcp_server,
)
from pythonosc.parsing.framing import BINARY_LENGTH_FRAMING, SLIP_FRAMING
from pythonosc.parsing.slip import END

_SIMPLE_PARAM_INT_MSG = b"/SYNC\x00\x00\x00,i\x00\x00\x00\x00\x00\x04"

LEN_SIMPLE_PARAM_INT_MSG = struct.pack("!I", len(_SIMPLE_PARAM_INT_MSG))
_SIMPLE_PARAM_INT_MSG_1_1 = END + _SIMPLE_PARAM_INT_MSG + END

# Regression test for a datagram that should NOT be stripped, ever...
_SIMPLE_PARAM_INT_9 = b"/debug\x00\x00,i\x00\x00\x00\x00\x00\t"
LEN_SIMPLE_PARAM_INT_9 = struct.pack("!I", len(_SIMPLE_PARAM_INT_9))

_SIMPLE_PARAM_INT_9_1_1 = END + _SIMPLE_PARAM_INT_9 + END

_SIMPLE_MSG_NO_PARAMS = b"/SYNC\x00\x00\x00"
LEN_SIMPLE_MSG_NO_PARAMS = struct.pack("!I", len(_SIMPLE_MSG_NO_PARAMS))
_SIMPLE_MSG_NO_PARAMS_1_1 = END + _SIMPLE_MSG_NO_PARAMS + END


class TestGetFraming(unittest.TestCase):
    def test_ok(self) -> None:
        for mode, framing in (
            (osc_tcp_server.MODE_1_0, BINARY_LENGTH_FRAMING),
            (osc_tcp_server.MODE_1_1, SLIP_FRAMING),
        ):
            with self.subTest(mode=mode):
                self.assertIs(osc_tcp_server.get_framing(mode), framing)

    def test_unknown(self) -> None:
        with self.assertRaisesRegex(ValueError, r"Unsupported OSC mode: test"):
            osc_tcp_server.get_framing("test")


class TestTCP_1_1_Handler(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.dispatcher = dispatcher.Dispatcher()
        # We do not want to create real UDP connections during unit tests.
        self.server = unittest.mock.Mock(
            spec=osc_tcp_server.BlockingOSCTCPServer,
            dispatcher=self.dispatcher,
            framing=SLIP_FRAMING,
            max_buffer_size=1048576,
        )
        self.client_address = ("127.0.0.1", 8080)
        self.mock_meth = unittest.mock.MagicMock()
        self.mock_meth.return_value = None

    def test_no_match(self):
        self.dispatcher.map("/foobar", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [
            _SIMPLE_MSG_NO_PARAMS_1_1,
            _SIMPLE_PARAM_INT_MSG_1_1,
            b"",
        ]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.assertFalse(self.mock_meth.called)

    def test_match_with_args(self):
        self.dispatcher.map("/SYNC", self.mock_meth, 1, 2, 3)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [_SIMPLE_PARAM_INT_MSG_1_1, b""]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.mock_meth.assert_called_with("/SYNC", [1, 2, 3], 4)

    def test_match_int9(self):
        self.dispatcher.map("/debug", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [_SIMPLE_PARAM_INT_9_1_1, b""]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.assertTrue(self.mock_meth.called)
        self.mock_meth.assert_called_with("/debug", 9)

    def test_match_without_args(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.mock_meth.assert_called_with("/SYNC")

    def test_match_default_handler(self):
        self.dispatcher.set_default_handler(self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.mock_meth.assert_called_with("/SYNC")

    def test_response_no_args(self):
        def respond(*args, **kwargs):
            return "/SYNC"

        self.dispatcher.map("/SYNC", respond)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        mock_sock.sendall = mock.Mock()
        mock_sock.sendall.return_value = None
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        mock_sock.sendall.assert_called_with(b"\xc0/SYNC\00\00\00,\00\00\00\xc0")

    def test_response_with_four_integers(self):
        self.dispatcher.map("/SYNC", lambda address: ("/SYNC", 1, 2, 3, 4))
        mock_sock = mock.Mock()
        mock_sock.recv.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        mock_sock.sendall.assert_called_with(
            b"\xc0/SYNC\x00\x00\x00,iiii\x00\x00\x00"
            b"\x00\x00\x00\x01\x00\x00\x00\x02\x00\x00\x00\x03\x00\x00\x00\x04\xc0"
        )

    def test_response_with_args(self):
        def respond(*args, **kwargs):
            return (
                "/SYNC",
                1,
                "2",
                3.0,
            )

        self.dispatcher.map("/SYNC", respond)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        mock_sock.sendall = mock.Mock()
        mock_sock.sendall.return_value = None
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        mock_sock.sendall.assert_called_with(
            b"\xc0/SYNC\00\00\00,isf\x00\x00\x00\x00\x00\x00\x00\x012\x00\x00\x00@@\x00\x00\xc0"
        )

    def test_malformed_slip_frame_closes_cleanly(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock(
            side_effect=[b"\xc0\xdb\x00\xc0", _SIMPLE_MSG_NO_PARAMS_1_1, b""]
        )
        with self.assertLogs(osc_tcp_server.logger, level="WARNING") as logs:
            osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.assertFalse(self.mock_meth.called)
        self.assertEqual(mock_sock.recv.call_count, 1)
        self.assertTrue(any("framing error" in m for m in logs.output))

    def test_oversized_frame_closes_cleanly(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock(
            side_effect=[b"a" * (1048576 + 1), _SIMPLE_MSG_NO_PARAMS_1_1, b""]
        )
        with self.assertLogs(osc_tcp_server.logger, level="WARNING") as logs:
            osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.assertFalse(self.mock_meth.called)
        self.assertEqual(mock_sock.recv.call_count, 1)
        self.assertTrue(any("framing error" in m for m in logs.output))

    def test_custom_max_buffer_size(self):
        self.server.max_buffer_size = 16
        self.dispatcher.map("/SYNC", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock(
            side_effect=[b"a" * 17, _SIMPLE_MSG_NO_PARAMS_1_1, b""]
        )
        with self.assertLogs(osc_tcp_server.logger, level="WARNING") as logs:
            osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.assertFalse(self.mock_meth.called)
        self.assertEqual(mock_sock.recv.call_count, 1)
        self.assertTrue(any("framing error" in m for m in logs.output))

    def test_response_osc_message_and_bundle(self):
        reply_msg = osc_message_builder.build_msg("/reply", [7, "hi"])
        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(reply_msg)
        reply_bundle = bundle_builder.build()

        for reply in (reply_msg, reply_bundle):
            with self.subTest(reply=type(reply).__name__):
                disp = dispatcher.Dispatcher()
                disp.map("/SYNC", lambda address, r=reply: r)
                self.server.dispatcher = disp
                mock_sock = mock.Mock()
                mock_sock.recv.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
                osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
                mock_sock.sendall.assert_called_once_with(
                    SLIP_FRAMING.encode(reply.dgram)
                )

    def test_recv_abrupt_disconnect_closes_cleanly(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        for exc_cls in (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            with self.subTest(exc=exc_cls.__name__):
                mock_sock = mock.Mock()
                mock_sock.recv.side_effect = exc_cls("peer closed")
                with self.assertLogs(osc_tcp_server.logger, level="DEBUG") as logs:
                    osc_tcp_server.TCPHandler(
                        mock_sock, self.client_address, self.server
                    )
                self.assertFalse(self.mock_meth.called)
                self.assertTrue(any("closed abruptly" in m for m in logs.output))

    def test_sendall_abrupt_disconnect_closes_cleanly(self):
        self.dispatcher.map("/SYNC", lambda address: "/reply")
        for exc_cls in (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            with self.subTest(exc=exc_cls.__name__):
                mock_sock = mock.Mock()
                mock_sock.recv.side_effect = [
                    _SIMPLE_MSG_NO_PARAMS_1_1,
                    _SIMPLE_MSG_NO_PARAMS_1_1,
                    b"",
                ]
                mock_sock.sendall.side_effect = exc_cls("peer closed")
                with self.assertLogs(osc_tcp_server.logger, level="DEBUG") as logs:
                    osc_tcp_server.TCPHandler(
                        mock_sock, self.client_address, self.server
                    )
                self.assertEqual(mock_sock.recv.call_count, 1)
                self.assertTrue(any("closed abruptly" in m for m in logs.output))


class TestTCP_1_0_Handler(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.dispatcher = dispatcher.Dispatcher()
        # We do not want to create real UDP connections during unit tests.
        self.server = unittest.mock.Mock(
            spec=osc_tcp_server.BlockingOSCTCPServer,
            dispatcher=self.dispatcher,
            framing=BINARY_LENGTH_FRAMING,
            max_buffer_size=1048576,
        )
        self.client_address = ("127.0.0.1", 8080)
        self.mock_meth = unittest.mock.MagicMock()
        self.mock_meth.return_value = None

    def test_no_match(self):
        self.dispatcher.map("/foobar", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [
            LEN_SIMPLE_MSG_NO_PARAMS,
            _SIMPLE_MSG_NO_PARAMS,
            LEN_SIMPLE_PARAM_INT_MSG,
            _SIMPLE_PARAM_INT_MSG,
            b"",
        ]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.assertFalse(self.mock_meth.called)

    def test_match_with_args(self):
        self.dispatcher.map("/SYNC", self.mock_meth, 1, 2, 3)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [
            LEN_SIMPLE_PARAM_INT_MSG,
            _SIMPLE_PARAM_INT_MSG,
            b"",
        ]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.mock_meth.assert_called_with("/SYNC", [1, 2, 3], 4)

    def test_match_int9(self):
        self.dispatcher.map("/debug", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [LEN_SIMPLE_PARAM_INT_9, _SIMPLE_PARAM_INT_9, b""]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.assertTrue(self.mock_meth.called)
        self.mock_meth.assert_called_with("/debug", 9)

    def test_match_without_args(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [
            LEN_SIMPLE_MSG_NO_PARAMS,
            _SIMPLE_MSG_NO_PARAMS,
            b"",
        ]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.mock_meth.assert_called_with("/SYNC")

    def test_match_default_handler(self):
        self.dispatcher.set_default_handler(self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [
            LEN_SIMPLE_MSG_NO_PARAMS,
            _SIMPLE_MSG_NO_PARAMS,
            b"",
        ]
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.mock_meth.assert_called_with("/SYNC")

    def test_response_no_args(self):
        def respond(*args, **kwargs):
            return "/SYNC"

        self.dispatcher.map("/SYNC", respond)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [
            LEN_SIMPLE_MSG_NO_PARAMS,
            _SIMPLE_MSG_NO_PARAMS,
            b"",
        ]
        mock_sock.sendall = mock.Mock()
        mock_sock.sendall.return_value = None
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        mock_sock.sendall.assert_called_with(
            b"\x00\x00\x00\x0c/SYNC\00\00\00,\00\00\00"
        )

    def test_response_with_args(self):
        def respond(*args, **kwargs):
            return (
                "/SYNC",
                1,
                "2",
                3.0,
            )

        self.dispatcher.map("/SYNC", respond)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock()
        mock_sock.recv.side_effect = [
            LEN_SIMPLE_MSG_NO_PARAMS,
            _SIMPLE_MSG_NO_PARAMS,
            b"",
        ]
        mock_sock.sendall = mock.Mock()
        mock_sock.sendall.return_value = None
        osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        mock_sock.sendall.assert_called_with(
            b"\x00\x00\x00\x1c/SYNC\00\00\00,isf\x00\x00\x00\x00\x00\x00\x00\x012\x00\x00\x00@@\x00\x00"
        )

    def test_oversized_frame_closes_cleanly(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        mock_sock = mock.Mock()
        mock_sock.recv = mock.Mock(
            side_effect=[
                struct.pack("!I", 1048576 + 10) + b"a" * (1048576 + 1),
                b"",
            ]
        )
        with self.assertLogs(osc_tcp_server.logger, level="WARNING") as logs:
            osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
        self.assertFalse(self.mock_meth.called)
        self.assertEqual(mock_sock.recv.call_count, 1)
        self.assertTrue(any("framing error" in m for m in logs.output))

    def test_response_osc_message_and_bundle(self):
        reply_msg = osc_message_builder.build_msg("/reply", [7])
        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(reply_msg)
        reply_bundle = bundle_builder.build()

        for reply in (reply_msg, reply_bundle):
            with self.subTest(reply=type(reply).__name__):
                disp = dispatcher.Dispatcher()
                disp.map("/SYNC", lambda address, r=reply: r)
                self.server.dispatcher = disp
                mock_sock = mock.Mock()
                mock_sock.recv.side_effect = [
                    LEN_SIMPLE_MSG_NO_PARAMS,
                    _SIMPLE_MSG_NO_PARAMS,
                    b"",
                ]
                osc_tcp_server.TCPHandler(mock_sock, self.client_address, self.server)
                mock_sock.sendall.assert_called_once_with(
                    BINARY_LENGTH_FRAMING.encode(reply.dgram)
                )


class TestOSCTCPServer(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_init_empty_host_preserves_af_inet(self, mock_socket_ctor):
        disp = dispatcher.Dispatcher()
        with mock.patch("socket.getaddrinfo") as mock_getaddrinfo:
            mock_getaddrinfo.return_value = [(socket.AF_INET6, None, None, None, None)]
            server = osc_tcp_server.OSCTCPServer(("", 0), disp)
            self.assertEqual(server.address_family, socket.AF_INET)
            mock_getaddrinfo.assert_not_called()

    @mock.patch("socket.socket")
    def test_init_family_inference_ipv6(self, mock_socket_ctor):
        disp = dispatcher.Dispatcher()
        with mock.patch("socket.getaddrinfo") as mock_getaddrinfo:
            mock_getaddrinfo.return_value = [(socket.AF_INET6, None, None, None, None)]
            server = osc_tcp_server.OSCTCPServer(("::1", 0), disp)
            self.assertEqual(server.address_family, socket.AF_INET6)

    @mock.patch("socket.socket")
    def test_init_bind_and_activate_timeout_and_max_buffer_size(self, mock_socket_ctor):
        disp = dispatcher.Dispatcher()
        with (
            mock.patch.object(osc_tcp_server.OSCTCPServer, "server_bind") as mock_bind,
            mock.patch.object(
                osc_tcp_server.OSCTCPServer, "server_activate"
            ) as mock_activate,
        ):
            server = osc_tcp_server.OSCTCPServer(
                ("127.0.0.1", 0),
                disp,
                bind_and_activate=False,
                timeout=5.0,
                max_buffer_size=4096,
            )
            mock_bind.assert_not_called()
            mock_activate.assert_not_called()
            self.assertEqual(server.timeout, 5.0)
            self.assertEqual(server.max_buffer_size, 4096)

    def test_tcp_handler_normalizes_ipv6_client_address(self):
        received_addrs = []
        disp = dispatcher.Dispatcher()
        disp.map(
            "/SYNC",
            lambda client_addr, address: received_addrs.append(client_addr),
            needs_reply_address=True,
        )
        server_mock = mock.Mock(spec=osc_tcp_server.OSCTCPServer)
        server_mock.dispatcher = disp
        server_mock.framing = SLIP_FRAMING
        server_mock.max_buffer_size = 1048576
        sock_mock = mock.Mock()
        sock_mock.recv.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]

        osc_tcp_server.TCPHandler(sock_mock, ("::1", 54321, 0, 0), server_mock)
        self.assertEqual(received_addrs, [("::1", 54321)])

    def test_init_invalid_max_buffer_size_raises(self):
        for bad in (0, -1, False, True, 1.5, float("nan"), float("inf")):
            with self.subTest(max_buffer_size=bad), self.assertRaises(ValueError):
                osc_tcp_server.BlockingOSCTCPServer(
                    ("127.0.0.1", 0),
                    dispatcher.Dispatcher(),
                    bind_and_activate=False,
                    max_buffer_size=bad,  # type: ignore[arg-type]
                )
            with self.subTest(async_max_buffer_size=bad), self.assertRaises(ValueError):
                osc_tcp_server.AsyncOSCTCPServer(
                    "127.0.0.1",
                    0,
                    dispatcher.Dispatcher(),
                    max_buffer_size=bad,  # type: ignore[arg-type]
                )


class TestAsync1_1Handler(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.dispatcher = dispatcher.Dispatcher()
        self.client_address = ("127.0.0.1", 8080)
        self.mock_writer = mock.Mock()
        self.mock_writer.get_extra_info = mock.Mock(return_value=self.client_address)
        self.mock_writer.close = mock.Mock()
        self.mock_writer.write = mock.Mock()
        self.mock_writer.write_eof = mock.Mock()
        self.mock_writer.drain = mock.AsyncMock()
        self.mock_writer.wait_closed = mock.AsyncMock()
        self.mock_reader = mock.Mock()
        self.mock_reader.read = mock.AsyncMock()
        self.server = osc_tcp_server.AsyncOSCTCPServer(
            "127.0.0.1", 8008, self.dispatcher
        )
        self.mock_meth = unittest.mock.MagicMock()
        self.mock_meth.return_value = None

    async def test_no_match(self):
        self.dispatcher.map("/foobar", self.mock_meth)
        self.mock_reader.read.side_effect = [
            _SIMPLE_MSG_NO_PARAMS_1_1,
            _SIMPLE_PARAM_INT_MSG_1_1,
            b"",
        ]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.assertFalse(self.mock_meth.called)

    async def test_match_with_args(self):
        self.dispatcher.map("/SYNC", self.mock_meth, 1, 2, 3)
        self.mock_reader.read.side_effect = [_SIMPLE_PARAM_INT_MSG_1_1, b""]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.mock_meth.assert_called_with("/SYNC", [1, 2, 3], 4)

    async def test_match_int9(self):
        self.dispatcher.map("/debug", self.mock_meth)
        self.mock_reader.read.side_effect = [_SIMPLE_PARAM_INT_9_1_1, b""]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.assertTrue(self.mock_meth.called)
        self.mock_meth.assert_called_with("/debug", 9)

    async def test_match_without_args(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.mock_meth.assert_called_with("/SYNC")

    async def test_match_default_handler(self):
        self.dispatcher.set_default_handler(self.mock_meth)
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.mock_meth.assert_called_with("/SYNC")

    async def test_response_no_args(self):
        def respond(*args, **kwargs):
            return "/SYNC"

        self.dispatcher.map("/SYNC", respond)
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.mock_writer.write.assert_called_with(b"\xc0/SYNC\00\00\00,\00\00\00\xc0")

    async def test_response_with_four_integers(self):
        self.dispatcher.map("/SYNC", lambda address: ("/SYNC", 1, 2, 3, 4))
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.mock_writer.write.assert_called_with(
            b"\xc0/SYNC\x00\x00\x00,iiii\x00\x00\x00"
            b"\x00\x00\x00\x01\x00\x00\x00\x02\x00\x00\x00\x03\x00\x00\x00\x04\xc0"
        )

    async def test_response_with_args(self):
        def respond(*args, **kwargs):
            return (
                "/SYNC",
                1,
                "2",
                3.0,
            )

        self.dispatcher.map("/SYNC", respond)
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.mock_writer.write.assert_called_with(
            b"\xc0/SYNC\00\00\00,isf\x00\x00\x00\x00\x00\x00\x00\x012\x00\x00\x00@@\x00\x00\xc0"
        )

    async def test_async_response_with_args(self):
        async def respond(*args, **kwargs):
            return (
                "/SYNC",
                1,
                "2",
                3.0,
            )

        self.dispatcher.map("/SYNC", respond)
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )
        self.mock_writer.write.assert_called_with(
            b"\xc0/SYNC\00\00\00,isf\x00\x00\x00\x00\x00\x00\x00\x012\x00\x00\x00@@\x00\x00\xc0"
        )

    async def test_stop_before_start_is_safe(self):
        await self.server.stop()
        async with osc_tcp_server.AsyncOSCTCPServer("127.0.0.1", 8008, self.dispatcher):
            pass

    @mock.patch("asyncio.start_server", side_effect=OSError("address in use"))
    async def test_aexit_after_failed_start_does_not_mask_error(
        self, _mock_start_server
    ):
        with self.assertRaises(OSError):
            async with osc_tcp_server.AsyncOSCTCPServer(
                "127.0.0.1", 8008, self.dispatcher
            ) as server:
                await server.start()

    async def test_handle_suppresses_oserror_on_abrupt_disconnect(self):
        self.mock_reader.read.side_effect = [b""]
        self.mock_writer.can_write_eof.return_value = True
        self.mock_writer.write_eof.side_effect = ConnectionResetError("peer reset")
        self.mock_writer.wait_closed.side_effect = BrokenPipeError("broken pipe")

        await osc_tcp_server.AsyncOSCTCPServer.handle(
            self.server, self.mock_reader, self.mock_writer
        )

        self.mock_writer.write_eof.assert_called_once()
        self.mock_writer.close.assert_called_once()
        self.mock_writer.wait_closed.assert_awaited_once()

    async def test_malformed_slip_frame_closes_cleanly(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        self.mock_reader.read.side_effect = [
            b"\xc0\xdb\x00\xc0",
            _SIMPLE_MSG_NO_PARAMS_1_1,
            b"",
        ]
        with self.assertLogs(osc_tcp_server.logger, level="WARNING") as logs:
            await osc_tcp_server.AsyncOSCTCPServer.handle(
                self.server, self.mock_reader, self.mock_writer
            )
        self.assertFalse(self.mock_meth.called)
        self.assertEqual(self.mock_reader.read.call_count, 1)
        self.mock_writer.close.assert_called_once()
        self.mock_writer.wait_closed.assert_awaited_once()
        self.assertTrue(any("framing error" in m for m in logs.output))

    async def test_oversized_frame_closes_cleanly(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        self.mock_reader.read.side_effect = [
            b"a" * (1048576 + 1),
            _SIMPLE_MSG_NO_PARAMS_1_1,
            b"",
        ]
        with self.assertLogs(osc_tcp_server.logger, level="WARNING") as logs:
            await osc_tcp_server.AsyncOSCTCPServer.handle(
                self.server, self.mock_reader, self.mock_writer
            )
        self.assertFalse(self.mock_meth.called)
        self.assertEqual(self.mock_reader.read.call_count, 1)
        self.mock_writer.close.assert_called_once()
        self.mock_writer.wait_closed.assert_awaited_once()
        self.assertTrue(any("framing error" in m for m in logs.output))

    async def test_stop_before_start(self) -> None:
        self.assertIsNone(self.server._server)
        await self.server.stop()

    async def test_peername_none_falls_back_to_empty_address(self):
        received_addrs = []
        self.dispatcher.map(
            "/SYNC",
            lambda client_addr, address: received_addrs.append(client_addr),
            needs_reply_address=True,
        )
        self.mock_writer.get_extra_info.return_value = None
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]

        await self.server.handle(self.mock_reader, self.mock_writer)

        self.mock_writer.get_extra_info.assert_called_once_with("peername")
        self.assertEqual(received_addrs, [("", 0)])

    async def test_peername_ipv6_four_tuple_normalized(self):
        received_addrs = []
        self.dispatcher.map(
            "/SYNC",
            lambda client_addr, address: received_addrs.append(client_addr),
            needs_reply_address=True,
        )
        self.mock_writer.get_extra_info.return_value = ("::1", 54321, 0, 0)
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]

        await self.server.handle(self.mock_reader, self.mock_writer)

        self.assertEqual(received_addrs, [("::1", 54321)])

    async def test_peername_unexpected_falls_back_to_empty_address(self):
        received_addrs = []
        self.dispatcher.map(
            "/SYNC",
            lambda client_addr, address: received_addrs.append(client_addr),
            needs_reply_address=True,
        )
        self.mock_writer.get_extra_info.return_value = "/tmp/unix.sock"
        self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]

        await self.server.handle(self.mock_reader, self.mock_writer)

        self.assertEqual(received_addrs, [("", 0)])

    async def test_read_abrupt_disconnect_closes_cleanly(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        for exc_cls in (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            with self.subTest(exc=exc_cls.__name__):
                self.mock_writer.close.reset_mock()
                self.mock_writer.wait_closed.reset_mock()
                self.mock_reader.read.side_effect = exc_cls("peer reset")
                with self.assertLogs(osc_tcp_server.logger, level="DEBUG") as logs:
                    await self.server.handle(self.mock_reader, self.mock_writer)
                self.assertFalse(self.mock_meth.called)
                self.mock_writer.close.assert_called_once()
                self.mock_writer.wait_closed.assert_awaited_once()
                self.assertTrue(any("closed abruptly" in m for m in logs.output))

    async def test_drain_abrupt_disconnect_closes_cleanly(self):
        self.dispatcher.map("/SYNC", lambda address: "/reply")
        for exc_cls in (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            with self.subTest(exc=exc_cls.__name__):
                self.mock_writer.close.reset_mock()
                self.mock_writer.wait_closed.reset_mock()
                self.mock_reader.read.reset_mock()
                self.mock_reader.read.side_effect = [
                    _SIMPLE_MSG_NO_PARAMS_1_1,
                    _SIMPLE_MSG_NO_PARAMS_1_1,
                    b"",
                ]
                self.mock_writer.drain.side_effect = exc_cls("broken pipe")
                with self.assertLogs(osc_tcp_server.logger, level="DEBUG") as logs:
                    await self.server.handle(self.mock_reader, self.mock_writer)
                self.assertEqual(self.mock_reader.read.call_count, 1)
                self.mock_writer.close.assert_called_once()
                self.mock_writer.wait_closed.assert_awaited_once()
                self.assertTrue(any("closed abruptly" in m for m in logs.output))

    async def test_response_osc_message_and_bundle(self):
        reply_msg = osc_message_builder.build_msg("/reply", [10, "async"])
        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(reply_msg)
        reply_bundle = bundle_builder.build()

        for reply in (reply_msg, reply_bundle):
            with self.subTest(reply=type(reply).__name__):
                disp = dispatcher.Dispatcher()
                disp.map("/SYNC", lambda address, r=reply: r)
                server = osc_tcp_server.AsyncOSCTCPServer("127.0.0.1", 8008, disp)
                self.mock_writer.write.reset_mock()
                self.mock_reader.read.side_effect = [_SIMPLE_MSG_NO_PARAMS_1_1, b""]
                await server.handle(self.mock_reader, self.mock_writer)
                self.mock_writer.write.assert_called_once_with(
                    SLIP_FRAMING.encode(reply.dgram)
                )

    async def test_custom_max_buffer_size(self):
        self.dispatcher.map("/SYNC", self.mock_meth)
        server = osc_tcp_server.AsyncOSCTCPServer(
            "127.0.0.1", 8008, self.dispatcher, max_buffer_size=16
        )
        self.assertEqual(server.max_buffer_size, 16)
        self.mock_reader.read.side_effect = [
            b"a" * 17,
            _SIMPLE_MSG_NO_PARAMS_1_1,
            b"",
        ]
        with self.assertLogs(osc_tcp_server.logger, level="WARNING") as logs:
            await server.handle(self.mock_reader, self.mock_writer)
        self.assertFalse(self.mock_meth.called)
        self.assertEqual(self.mock_reader.read.call_count, 1)
        self.mock_writer.close.assert_called_once()
        self.mock_writer.wait_closed.assert_awaited_once()
        self.assertTrue(any("framing error" in m for m in logs.output))

    async def test_stop_with_idle_connected_client_does_not_deadlock(self):
        async with osc_tcp_server.AsyncOSCTCPServer(
            "127.0.0.1", 0, self.dispatcher
        ) as server:
            start_task = asyncio.create_task(server.start())
            try:
                async with asyncio.timeout(2.0):
                    while server._server is None or not server._server.sockets:
                        await asyncio.sleep(0.01)
                port = server._server.sockets[0].getsockname()[1]

                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                try:
                    # Wait until the server registers the active client connection.
                    async with asyncio.timeout(2.0):
                        while not server._client_writers:
                            await asyncio.sleep(0.01)

                    # stop() must return promptly even though the client is idle.
                    async with asyncio.timeout(2.0):
                        await server.stop()

                    # The client sees EOF once the server closes active connections.
                    async with asyncio.timeout(2.0):
                        self.assertEqual(b"", await reader.read(16))
                finally:
                    writer.close()
                    with contextlib.suppress(OSError):
                        await writer.wait_closed()
            finally:
                start_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await start_task


if __name__ == "__main__":
    unittest.main()
