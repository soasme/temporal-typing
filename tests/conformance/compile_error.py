"""Parses, but does not compile: the front-end reports what the compiler would."""

from __future__ import annotations

x = 1
from __future__ import division  # E: syntax-error
