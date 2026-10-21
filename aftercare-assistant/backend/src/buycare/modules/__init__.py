"""modules：业务规则层。

五个业务模块（dossiers / evidence / extraction / review / deadlines）互不 import，
且不得 import adapters、第三方 SDK，也不得直接读写文件 / 读取 ``.env``。
跨模块协作一律由 application 以明确的 dataclass 编排。
"""

__all__: list[str] = []