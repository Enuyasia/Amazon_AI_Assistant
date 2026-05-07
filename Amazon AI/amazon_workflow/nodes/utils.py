# -*- coding: utf-8 -*-
"""Shared utilities for workflow nodes."""


def ensure_str(value, default: str = "") -> str:
    """
    Safely convert a value to string.
    LangGraph interrupt() may return a list (possibly nested) instead of a string.
    Recursively unwraps lists and converts to string.
    """
    if value is None:
        return default
    # Recursively unwrap lists/tuples
    while isinstance(value, (list, tuple)):
        if len(value) == 0:
            return default
        value = value[0]
    # Handle Interrupt objects that have a .value attribute
    if hasattr(value, 'value'):
        value = value.value
        # value.value might also be a list
        while isinstance(value, (list, tuple)):
            if len(value) == 0:
                return default
            value = value[0]
    if value is None:
        return default
    if not isinstance(value, str):
        return str(value)
    return value
