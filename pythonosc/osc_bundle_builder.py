"""Build OSC bundles for client applications."""

from pythonosc import osc_bundle, osc_message
from pythonosc.parsing import ntp, osc_types

#: Shortcut to specify an immediate execution of messages in the bundle.
IMMEDIATELY = osc_types.IMMEDIATELY


class BuildError(Exception):
    """Error raised when an error occurs building the bundle."""


class OscBundleBuilder:
    """Builds arbitrary OscBundle instances."""

    def __init__(self, timestamp: int | float | ntp.Timestamp) -> None:
        """Build a new bundle with the associated timestamp.

        Args:
            timestamp: System time represented as a floating point number of
                seconds since the epoch in UTC, :data:`IMMEDIATELY`, or an
                exact 64-bit :class:`~pythonosc.parsing.ntp.Timestamp`.
        """
        self._timestamp = timestamp
        self._contents: list[osc_bundle.OscBundle | osc_message.OscMessage] = []

    def add_content(
        self, content: osc_bundle.OscBundle | osc_message.OscMessage
    ) -> None:
        """Add a new content to this bundle.

        Args:
            content: Either an :class:`~pythonosc.osc_bundle.OscBundle` or an
                :class:`~pythonosc.osc_message.OscMessage`.
        """
        self._contents.append(content)

    def build(self) -> osc_bundle.OscBundle:
        """Build an OscBundle with the current state of this builder.

        Raises:
            BuildError: If the bundle could not be built.
        """
        dgram = b"#bundle\x00"
        try:
            dgram += osc_types.write_date(self._timestamp)
            for content in self._contents:
                if isinstance(content, (osc_message.OscMessage, osc_bundle.OscBundle)):
                    size = content.size
                    dgram += osc_types.write_int(size)
                    dgram += content.dgram
                else:
                    raise BuildError(
                        f"Content must be either OscBundle or OscMessage, found {type(content)}"
                    )
            return osc_bundle.OscBundle(dgram)
        except osc_types.BuildError as be:
            raise BuildError(f"Could not build the bundle {be}") from be
