import unittest
from unittest import mock

from pythonosc import osc_message_builder
from pythonosc import udp_client


class TestUdpClient(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_send(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337)

        msg = osc_message_builder.OscMessageBuilder("/").build()
        client.send(msg)

        self.assertTrue(mock_socket.sendto.called)
        mock_socket.sendto.assert_called_once_with(msg.dgram, ("::1", 31337))


class TestSimpleUdpClient(unittest.TestCase):
    def setUp(self):
        self.patcher = mock.patch("pythonosc.osc_message_builder.OscMessageBuilder")
        self.patcher.start()
        self.builder = osc_message_builder.OscMessageBuilder.return_value
        self.msg = self.builder.build.return_value
        self.client = mock.Mock()

    def tearDown(self):
        self.patcher.stop()

    def test_send_message_calls_send_with_msg(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address", 1)
        self.client.send.assert_called_once_with(self.msg)

    def test_send_message_calls_add_arg_with_value(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address", 1)
        self.builder.add_arg.assert_called_once_with(1)

    def test_send_message_calls_add_arg_once_with_string(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address", "hello")
        self.builder.add_arg.assert_called_once_with("hello")

    def test_send_message_calls_add_arg_multiple_times_with_list(self):
        udp_client.SimpleUDPClient.send_message(
            self.client, "/address", [1, "john", True]
        )
        self.assertEqual(self.builder.add_arg.call_count, 3)

    def test_send_message_with_omitted_value_adds_no_args(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address")
        self.builder.add_arg.assert_not_called()
        self.client.send.assert_called_once_with(self.msg)

    def test_send_message_with_none_adds_nil_arg(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address", None)
        self.builder.add_arg.assert_called_once_with(None)

    def test_send_message_with_midi_tuple_adds_single_arg(self):
        midi_packet = (1, 145, 36, 125)
        udp_client.SimpleUDPClient.send_message(self.client, "/midi", midi_packet)
        self.builder.add_arg.assert_called_once_with(midi_packet)


class TestSimpleUdpClientBuildMsgAlignment(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_send_message_matches_build_msg(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        cases = [
            ("/a", None, [None]),
            ("/a", "", [""]),
            ("/a", [], []),
            ("/a", (), []),
            ("/midi", (1, 145, 36, 125), [(1, 145, 36, 125)]),
            ("/ints", [1, 145, 36, 125], [1, 145, 36, 125]),
            ("/bools", (True, False, True, False), [True, False, True, False]),
        ]
        with udp_client.SimpleUDPClient("127.0.0.1", 31337) as client:
            for address, value, expected_params in cases:
                with self.subTest(address=address, value=value):
                    mock_socket.sendto.reset_mock()
                    client.send_message(address, value)
                    expected = osc_message_builder.build_msg(address, value)
                    self.assertEqual(expected.params, expected_params)
                    mock_socket.sendto.assert_called_once_with(
                        expected.dgram, ("127.0.0.1", 31337)
                    )

    @mock.patch("socket.socket")
    def test_send_message_no_arg_omitted(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        with udp_client.SimpleUDPClient("127.0.0.1", 31337) as client:
            client.send_message("/a")
        expected = osc_message_builder.build_msg("/a")
        self.assertEqual(expected.params, [])
        mock_socket.sendto.assert_called_once_with(expected.dgram, ("127.0.0.1", 31337))


class TestUdpClientClose(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_close(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337)
        client.close()
        self.assertTrue(mock_socket.close.called)

    @mock.patch("socket.socket")
    def test_context_manager(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        with udp_client.UDPClient("::1", 31337) as client:
            self.assertIsInstance(client, udp_client.UDPClient)
        self.assertTrue(mock_socket.close.called)


class TestUdpClientReceive(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_receive_large_datagram(self, mock_socket_ctor):
        msg = osc_message_builder.build_msg("/large", "x" * 9000)
        datagrams = [msg.dgram, b""]
        # Model recv's truncation when its buffer is too small.
        mock_socket_ctor.return_value.recv.side_effect = lambda size: datagrams.pop(0)[
            :size
        ]
        client = udp_client.SimpleUDPClient("::1", 31337)

        messages = list(client.get_messages())

        self.assertEqual([m.dgram for m in messages], [msg.dgram])


class TestUdpClientTimeout(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_init_timeout(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337, timeout=10.0)
        self.assertEqual(client._timeout, 10.0)
        mock_socket.settimeout.assert_any_call(10.0)

    @mock.patch("socket.socket")
    def test_receive_default_timeout(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337, timeout=10.0)
        mock_socket.recv.return_value = b"data"
        client.receive()
        mock_socket.settimeout.assert_called_with(10.0)

    @mock.patch("socket.socket")
    def test_receive_override_timeout(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337, timeout=10.0)
        mock_socket.recv.return_value = b"data"
        client.receive(timeout=5.0)
        mock_socket.settimeout.assert_called_with(5.0)


if __name__ == "__main__":
    unittest.main()
