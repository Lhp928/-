"""Bounded transport reads; never copy an arbitrary upload into memory."""

from fastapi import UploadFile

from app.core import errors


async def read_bounded_upload(file: UploadFile, max_bytes: int) -> bytes:
    data = bytearray()
    try:
        if file.size is not None and file.size > max_bytes:
            raise errors.file_too_large()
        while len(data) <= max_bytes:
            chunk = await file.read(min(64 * 1024, max_bytes + 1 - len(data)))
            if not chunk:
                return bytes(data)
            data.extend(chunk)
            if len(data) > max_bytes:
                raise errors.file_too_large()
        raise errors.file_too_large()
    finally:
        await file.close()
