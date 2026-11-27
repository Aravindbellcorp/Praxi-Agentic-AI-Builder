"""Compatibility import path; implementation is owned by the application layer."""
from importlib import import_module

def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return getattr(import_module("workflow_api.subway_query_model"), name)
