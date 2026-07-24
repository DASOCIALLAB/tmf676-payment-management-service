"""Minimal, read-only parser for Java .properties files.

Handles the simple `key=value` / `key:value` lines used by
`application.properties`. Resilient by construction: any line that isn't a
recognisable key/value pair is simply skipped rather than raising.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict


def parse_properties(path: Path) -> Dict[str, str]:
    """Read a .properties file and return its key/value pairs.

    Returns an empty dict (never raises) if the file is missing, unreadable,
    or not decodable as UTF-8 text.
    """
    result: Dict[str, str] = {}

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return result

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue

        if "=" in line:
            separator = "="
        elif ":" in line:
            separator = ":"
        else:
            continue

        key, _, value = line.partition(separator)
        key = key.strip()
        value = value.strip()
        if key:
            result[key] = value

    return result
