"""Windows local launcher. Dependency installation is handled by the PS bootstrap."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener
import webbrowser

from windows_job import WindowsJob


ROOT = Path(__file__).resolve().parents[1]
OPENER = build_opener(ProxyHandler({}))  # Loopback probes must not use system proxies.


def check_ports() -> None:
    for port in (8000, 5173):
        with socket.socket() as listener:
            try:
                listener.bind(("127.0.0.1", port))
            except OSError as exc:
                raise RuntimeError(f"端口 {port} 已被占用，请先关闭占用它的服务，再重试。不会结束已有进程。") from exc


def health_ready(url: str) -> bool:
    try:
        with OPENER.open(Request(url, headers={"Cache-Control": "no-cache"}), timeout=1) as response:
            data = json.loads(response.read(16_384))
            return response.status == 200 and data.get("data") == {"status": "ok", "database": "ok"}
    except (OSError, URLError, ValueError, AttributeError):
        return False


def wait_ready(job: WindowsJob, name: str, probe, *, timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        exited = job.exited()
        if exited:
            raise RuntimeError(f"{exited[0]}启动失败，退出码 {exited[1]}。请查看 .runtime 中对应日志。")
        if probe():
            if job.exited():
                continue
            return
        time.sleep(0.2)
    raise RuntimeError(f"{name}在 {timeout:g} 秒内未就绪。请查看 .runtime 中对应日志。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="售后有据本机启动器")
    parser.add_argument("--node-executable", required=True)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--stop-after-ready", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    runtime = ROOT / ".runtime"
    runtime.mkdir(exist_ok=True)
    python = ROOT / "backend/.venv/Scripts/python.exe"
    vite = ROOT / "frontend/node_modules/vite/bin/vite.js"
    node = Path(args.node_executable)
    for path in (python, node, vite):
        if not path.is_file():
            raise RuntimeError("启动依赖缺失，请使用项目根目录的一键启动.bat自动检查和安装。")
    check_ports()
    backend_env = os.environ.copy()
    frontend_env = {**backend_env, "VITE_DATA_MODE": "api"}
    with WindowsJob() as job:
        print("正在启动后端……", flush=True)
        job.start("后端", [str(python), "-m", "uvicorn", "app.main:create_app", "--factory",
                            "--host", "127.0.0.1", "--port", "8000"],
                  ROOT / "backend", backend_env, runtime / "backend.log")
        wait_ready(job, "后端", lambda: health_ready("http://127.0.0.1:8000/api/v1/health")
                   and job.owns_listener(8000))
        print("正在启动前端（API 模式）……", flush=True)
        job.start("前端", [str(node), str(vite), "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
                  ROOT / "frontend", frontend_env, runtime / "frontend.log")
        wait_ready(job, "前端", lambda: health_ready("http://127.0.0.1:5173/api/v1/health")
                   and job.owns_listener(5173))
        url = "http://127.0.0.1:5173"
        print(f"\n启动成功：{url}\n按 Q 或回车停止；关闭本窗口也会停止本次启动的服务。", flush=True)
        if not args.no_browser:
            try:
                webbrowser.open(url, new=2)
            except Exception:
                print(f"未能自动打开浏览器，请手动访问 {url}", flush=True)
        if not args.stop_after_ready:
            import msvcrt
            while True:
                exited = job.exited()
                if exited:
                    raise RuntimeError(f"{exited[0]}意外退出，退出码 {exited[1]}。请查看 .runtime 中对应日志。")
                if msvcrt.kbhit() and msvcrt.getwch() in ("q", "Q", "\r", "\n"):
                    break
                time.sleep(0.2)
    print("前后端已停止。", flush=True)
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n前后端已停止。", flush=True)
        raise SystemExit(0)
    except Exception as error:
        print(f"\n启动失败：{error}", file=sys.stderr, flush=True)
        raise SystemExit(1)
