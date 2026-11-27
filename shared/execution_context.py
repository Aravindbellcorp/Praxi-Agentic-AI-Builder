"""Server-owned execution policy context shared by discovery and runtime."""
from contextvars import ContextVar

policy_resolver = ContextVar("runtime_policy_resolver", default=None)
