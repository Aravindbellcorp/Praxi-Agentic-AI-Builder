"""Compatibility path for the application-owned implementation."""
from importlib import import_module

def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return getattr(import_module("workflow_api.aggregate_math"), name)
