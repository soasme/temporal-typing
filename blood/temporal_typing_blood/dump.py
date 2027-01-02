"""The compiler's own parse of Blood files: what `ttdump` (blood/dump) writes as JSON."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class NoDumper(Exception):
    """The dumper is not built."""


def dumper() -> Path:
    """`TTDUMP`, else build/blood/ttdump, which `make blood` builds."""
    path = Path(os.environ.get("TTDUMP") or ROOT / "build" / "blood" / "ttdump")
    if not path.is_file():
        raise NoDumper(f"{path} is not built: run `make blood`, or set TTDUMP")
    return path


@dataclass
class Source:
    """A file as read: its path as given, its bytes and what the parser made of them."""

    path: str
    text: bytes
    tree: dict
    starts: list[int]

    def at(self, offset: int) -> tuple[int, int]:
        """The line and column, each from 1, of a byte offset; a column counts characters."""
        line = max(0, len([s for s in self.starts if s <= offset]) - 1)
        return line + 1, len(self.text[self.starts[line] : offset].decode("utf-8", "replace")) + 1


def parse(paths: list[str]) -> list[Source]:
    """Each file, parsed by the compiler's parser."""
    done = subprocess.run([str(dumper()), *paths], capture_output=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"ttdump failed: {done.stderr.decode(errors='replace').strip()}")
    files = json.loads(done.stdout)["files"]
    out = []
    for path, tree in zip(paths, files, strict=True):
        try:
            text = Path(path).read_bytes()
        except OSError:
            text = b""
        starts = [0] + [i + 1 for i, b in enumerate(text) if b == 0x0A]
        out.append(Source(path, text, tree, starts))
    return out
