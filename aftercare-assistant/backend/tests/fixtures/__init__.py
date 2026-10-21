"""测试 / 演示复用的合成图片 helper（用 Pillow 生成合法 PNG，不提交二进制大文件）。

供集成测试与命令行演示复用：``write_png`` 生成一张可被 evidence 模块真实解码校验的
PNG，``png_bytes`` 返回其字节，``read_bytes`` 读取文件字节。
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image

#: 默认尺寸（满足常见像素阈值，且远小于测试配置的上限）。
DEFAULT_SIZE = (800, 1200)
DEFAULT_COLOR = (255, 255, 255)


def png_bytes(size: tuple[int, int] = DEFAULT_SIZE, color: tuple[int, int, int] = DEFAULT_COLOR) -> bytes:
    """生成一张合法 PNG 的字节内容。"""
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def write_png(
    path: Path,
    size: tuple[int, int] = DEFAULT_SIZE,
    color: tuple[int, int, int] = DEFAULT_COLOR,
) -> Path:
    """把合法 PNG 写入 ``path``（自动创建父目录），返回该路径。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(png_bytes(size, color))
    return target


def read_bytes(path: Path) -> bytes:
    """读取文件字节（供测试断言）。"""
    return Path(path).read_bytes()