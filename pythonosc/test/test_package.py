import importlib
import importlib.metadata
import unittest
from unittest import mock

import pythonosc


class TestPackage(unittest.TestCase):
    def test_version_is_non_empty_string(self) -> None:
        self.assertIsInstance(pythonosc.__version__, str)
        self.assertTrue(pythonosc.__version__)

    def test_version_fallback_when_uninstalled(self) -> None:
        try:
            with mock.patch(
                "importlib.metadata.version",
                side_effect=importlib.metadata.PackageNotFoundError("python-osc"),
            ):
                reloaded = importlib.reload(pythonosc)
                self.assertEqual("unknown", reloaded.__version__)
        finally:
            importlib.reload(pythonosc)


if __name__ == "__main__":
    unittest.main()
