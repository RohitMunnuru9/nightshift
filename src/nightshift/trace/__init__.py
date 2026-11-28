"""Audit trail: append-only, hash-chained, Ed25519-signed run traces."""
from .writer import TraceWriter, read_trace
from .verify import verify_trace

__all__ = ["TraceWriter", "read_trace", "verify_trace"]
