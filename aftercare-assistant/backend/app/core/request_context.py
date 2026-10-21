"""Safe correlation IDs for headers, envelopes and fallback error handling."""

import uuid


def safe_request_id(value: object) -> str:
    if isinstance(value, str) and 1 <= len(value) <= 128 and all(33 <= ord(ch) <= 126 for ch in value):
        return value
    return f"req_{uuid.uuid4().hex[:20]}"
