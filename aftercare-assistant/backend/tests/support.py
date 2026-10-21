"""测试底座：同线程同步 ASGI 客户端。

背景：当前沙箱在 Windows 上禁用了 ``socket.socketpair`` 与 ``AF_UNIX``，导致
asyncio 事件循环默认的 self-pipe 无法创建，标准 ``TestClient`` 不可用。

处理方式：
- self-pipe 改用两个仅 bind 到 ``127.0.0.1`` 的 UDP socket（创建/绑定可用，
  仅 loopback 收发被禁）；``_write_to_self`` 置为 no-op，因为我们始终在同一线程
  驱动事件循环，无需跨线程唤醒；
- 将 ``anyio.to_thread.run_sync`` 内联执行，避免线程池完成回调依赖 self-pipe；
- 在**同一线程**内直接驱动 ASGI 应用，真实执行 FastAPI 路由、中间件与异常处理器。
"""

from __future__ import annotations

import asyncio
import json as _json
import socket
import uuid
from typing import Any
from urllib.parse import urlencode

import anyio

from app.core.config import Settings
from app.main import create_app


async def _inline_run_sync(func, *args, **kwargs):
    return func(*args, **kwargs)


anyio.to_thread.run_sync = _inline_run_sync


def _make_self_pipe(self) -> None:  # pragma: no cover - 环境适配
    self._ssock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    self._ssock.bind(("127.0.0.1", 0))
    self._ssock.setblocking(False)
    self._csock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    self._csock.bind(("127.0.0.1", 0))
    self._csock.setblocking(False)
    self._add_reader(self._ssock.fileno(), self._read_from_self)


def _noop(self) -> None:  # pragma: no cover - 环境适配
    return None


def _patch_event_loop() -> None:
    loop_cls = asyncio.selector_events.BaseSelectorEventLoop
    loop_cls._make_self_pipe = _make_self_pipe
    loop_cls._write_to_self = _noop
    loop_cls._read_from_self = _noop
    if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


_patch_event_loop()


def make_settings(root, **overrides: Any) -> Settings:
    from pathlib import Path

    root = Path(root)
    base = {
        "root_dir": root,
        "db_path": root / "db.sqlite3",
        "evidence_dir": root / "evidence",
        "exports_dir": root / "exports",
        "ocr_provider": "fake",
        "extraction_provider": "fake",
        "dev_user_id": "user_a",
    }
    base.update(overrides)
    return Settings(**base)


class ASGIResponse:
    def __init__(self, status_code: int, headers: list[tuple[bytes, bytes]], body: bytes) -> None:
        self.status_code = status_code
        self.headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in headers}
        self.content = body

    def json(self) -> Any:
        return _json.loads(self.content.decode("utf-8"))

    @property
    def text(self) -> str:
        return self.content.decode("utf-8")


def _encode_multipart(
    data: dict[str, str] | None, files: dict[str, tuple[str, bytes, str]] | None
):
    boundary = uuid.uuid4().hex
    chunks: list[bytes] = []
    for name, value in (data or {}).items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
        )
        chunks.append(str(value).encode())
        chunks.append(b"\r\n")
    for name, (filename, content, content_type) in (files or {}).items():
        chunks.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'
            ).encode()
        )
        chunks.append(content)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class ASGIClient:
    """与 httpx 用法相近的同步 ASGI 客户端。"""

    def __init__(self, app) -> None:
        self.app = app
        self._loop = asyncio.new_event_loop()

    @classmethod
    def from_settings(cls, settings: Settings) -> "ASGIClient":
        return cls(create_app(settings))

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        data: dict | None = None,
        files: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        params: dict | None = None,
        content: bytes | None = None,
        content_type: str | None = None,
    ) -> ASGIResponse:
        req_headers: list[tuple[bytes, bytes]] = []
        body = b""
        if content is not None:
            body = content
            if content_type:
                req_headers.append((b"content-type", content_type.encode()))
        elif json is not None:
            body = _json.dumps(json, ensure_ascii=False).encode("utf-8")
            req_headers.append((b"content-type", b"application/json"))
        elif files is not None or data is not None:
            body, content_type = _encode_multipart(data, files)
            req_headers.append((b"content-type", content_type.encode()))
        for key, value in (headers or {}).items():
            req_headers.append((key.lower().encode(), str(value).encode()))
        if cookies:
            cookie = "; ".join(f"{k}={v}" for k, v in cookies.items())
            req_headers.append((b"cookie", cookie.encode()))

        query = urlencode(params).encode() if params else b""
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.1"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "root_path": "",
            "query_string": query,
            "headers": req_headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        return self._loop.run_until_complete(self._call(scope, body))

    async def _call(self, scope: dict, body: bytes) -> ASGIResponse:
        sent: dict[str, Any] = {}
        receive_called = {"done": False}

        async def receive() -> dict:
            if not receive_called["done"]:
                receive_called["done"] = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]
                sent["headers"] = message.get("headers", [])
            elif message["type"] == "http.response.body":
                sent.setdefault("body", b"")
                sent["body"] += message.get("body", b"")

        await self.app(scope, receive, send)
        return ASGIResponse(sent["status"], sent.get("headers", []), sent.get("body", b""))

    def get(self, path: str, **kw: Any) -> ASGIResponse:
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw: Any) -> ASGIResponse:
        return self.request("POST", path, **kw)

    def patch(self, path: str, **kw: Any) -> ASGIResponse:
        return self.request("PATCH", path, **kw)


def png_bytes(width: int = 48, height: int = 48) -> bytes:
    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (width, height), (255, 255, 255)).save(buffer, format="PNG")
    return buffer.getvalue()


def jpeg_bytes() -> bytes:
    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (32, 32), (10, 20, 30)).save(buffer, format="JPEG")
    return buffer.getvalue()


def idem_key(seed: str = "1") -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, seed))