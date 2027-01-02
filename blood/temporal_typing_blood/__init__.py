"""Temporal Typing for Blood (experimental): not released, and its declarations, command and IR may change.

The compiler's own parser (blood/dump) reads each file; this package resolves what it
wrote, gives each construct Blood's meaning and writes the Temporal IR (docs/ir.md).
"""

from .read import load

__all__ = ["load"]
