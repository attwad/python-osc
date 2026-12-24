"""Open Sound Control server and client implementations in pure Python."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("python-osc")
except PackageNotFoundError:
    __version__ = "unknown"

__all__ = ["__version__"]
