import asyncio
import socket
import unittest
from unittest import mock

from pythonosc import osc_message_builder, tcp_client
from pythonosc.parsing import slip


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


if __name__ == "__main__":
    unittest.main()
