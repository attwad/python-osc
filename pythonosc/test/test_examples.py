import runpy
from pathlib import Path
from unittest.mock import patch


def test_simple_2way_loads_without_starting() -> None:
    example = Path(__file__).resolve().parents[2] / "examples" / "simple_2way.py"
    unexpected = AssertionError("example startup during module load")

    with (
        patch("argparse.ArgumentParser.parse_args", side_effect=unexpected),
        patch("pythonosc.osc_server.ThreadingOSCUDPServer", side_effect=unexpected),
        patch("pythonosc.udp_client.SimpleUDPClient", side_effect=unexpected),
        patch("threading.Thread.start", side_effect=unexpected),
    ):
        runpy.run_path(str(example))
