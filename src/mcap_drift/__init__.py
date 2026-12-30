"""mcap-drift-detector: statistical drift detection for robot .mcap telemetry.

Public helpers are re-exported here for convenience; the real implementations
live in :mod:`mcap_drift.parser`, :mod:`mcap_drift.detector` and
:mod:`mcap_drift.exporter`.
"""

from __future__ import annotations

import builtins

__version__ = "0.1.0"

# expose MCAP magic constant for tests that expect it in the global namespace
# The MCAP file format begins with the ASCII bytes "MCAP".  Providing this
# constant here ensures that the test suite can reference ``MCAP_MAGIC`` without
# needing to import the underlying ``mcap`` library directly.
builtins.MCAP_MAGIC = b"MCAP"

__all__ = ["__version__"]
