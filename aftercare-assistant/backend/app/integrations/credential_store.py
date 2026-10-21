"""Atomic updates to the existing private dotenv file; no second key store."""

from __future__ import annotations

import io
import os
from pathlib import Path
import re
import tempfile

from dotenv.parser import parse_stream

_KEY = "BUYCARE_DEEPSEEK_API_KEY"
_TEMP_PREFIX = ".env.ocr-key-"
_DECLARATION = re.compile(r"\A[ \t\r\n]*(?:export[ \t]+)?BUYCARE_DEEPSEEK_API_KEY[ \t]*(?:=|$)")


class CredentialStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def write(self, value: str | None) -> None:
        path = self.path
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise OSError("Credential configuration is not a regular local file")
        if path.exists():
            with path.open("r", encoding="utf-8-sig", newline="") as source:
                text = source.read(1024 * 1024 + 1)
            if len(text) > 1024 * 1024:
                raise OSError("Credential configuration exceeds its size limit")
        else:
            text = ""
        # A hard process stop can interrupt an earlier atomic write before its
        # finally block. These component-owned copies must not retain an old key
        # after a later successful save/delete. The .env.* name is also ignored
        # by the project's private-configuration rules.
        for stale in path.parent.glob(_TEMP_PREFIX + "*.tmp"):
            stale.unlink()
        kept = []
        for binding in parse_stream(io.StringIO(text)):
            if binding.key == _KEY or (binding.error and _DECLARATION.match(binding.original.string)):
                continue
            kept.append(binding.original.string)
        updated = "".join(kept)
        if value is not None:
            ending = "\r\n" if "\r\n" in text else "\n"
            if updated and not updated.endswith(("\r", "\n")):
                updated += ending
            escaped = value.replace("\\", "\\\\").replace("'", "\\'")
            updated += f"{_KEY}='{escaped}'{ending}"
        descriptor, temporary = tempfile.mkstemp(prefix=_TEMP_PREFIX, suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as target:
                target.write(updated)
                target.flush()
                os.fsync(target.fileno())
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
