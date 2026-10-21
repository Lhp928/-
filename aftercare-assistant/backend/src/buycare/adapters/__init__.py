"""adapters：具体实现层。

实现 modules 定义的 ports（本地存储 / PaddleOCR / DeepSeek 等），
由 bootstrap 注入到业务模块。本包依赖第三方 SDK 与文件系统是允许的。
"""

__all__: list[str] = []