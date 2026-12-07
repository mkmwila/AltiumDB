"""Altium DbLib Manager desktop application."""

__version__ = "1.1.0"

import truststore

truststore.inject_into_ssl()

from .engine import BASELINE_SCHEMA, ComponentEngine
from .worker import ProcessingThread

__all__ = [
    "__version__",
    "BASELINE_SCHEMA",
    "ComponentEngine",
    "ProcessingThread",
]
