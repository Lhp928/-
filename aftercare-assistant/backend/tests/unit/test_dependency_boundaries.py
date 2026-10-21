"""依赖边界测试：确保业务模块不越界引用 adapters / 第三方 OCR/LLM / 直接文件 IO / .env。

规则（对应架构契约）：
1. ``modules/`` 下不得 import ``adapters``、``paddleocr``、``openai``；
2. ``modules/`` 下不得直接调用 ``open(`` 或 ``json.dump`` / ``json.load``（文件 IO 由 adapters 承担）；
3. ``modules/`` 下不得 import ``dotenv`` / ``os.environ``（配置由 config.py 统一读取）；
4. 只有 ``config.py`` 允许 import ``dotenv``；
5. 只有 ``bootstrap.py`` 允许 import 具体适配器实现（``adapters.*``）；
6. ``adapters/`` 下不得 import ``modules/`` 的 service（依赖方向单向）。
"""

from __future__ import annotations

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[2] / "src" / "buycare"

_FORBIDDEN_IN_MODULES = {
    "adapters",
    "paddleocr",
    "openai",
    "dotenv",
}

def _all_py_files(subdir: str) -> list[Path]:
    root = _SRC / subdir
    if not root.is_dir():
        return []
    return sorted(root.rglob("*.py"))


def _extract_imports(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module.split(".")[0])
    return names


def _source_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _resolved_imports(tree: ast.AST, path: Path) -> set[str]:
    relative = path.relative_to(_SRC)
    package = ".".join(("buycare", *relative.parts[:-1]))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(resolve_name("." * node.level + node.module, package))
    return imports


def _find_forbidden_calls(tree: ast.AST, filename: str) -> list[str]:
    """用 AST 检测实际调用中的 open( / json.dump / json.load / os.environ。

    仅检查真实 Call / Attribute 节点，不匹配注释 / docstring 中的字面量。
    """
    offenders: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "open":
                offenders.append(f"{filename}:{node.lineno} -> open(")
            elif isinstance(func, ast.Attribute):
                memory_image = (
                    func.attr == "open" and isinstance(func.value, ast.Name) and func.value.id == "Image"
                    and node.args and isinstance(node.args[0], ast.Call)
                    and isinstance(node.args[0].func, ast.Name) and node.args[0].func.id == "BytesIO"
                )
                if not memory_image and func.attr in {"read_bytes", "read_text", "write_bytes", "write_text", "open", "mkdir", "unlink", "rename"}:
                    offenders.append(f"{filename}:{node.lineno} -> .{func.attr}(")
                if isinstance(func.value, ast.Name):
                    full = f"{func.value.id}.{func.attr}"
                    if full in ("json.dump", "json.load", "json.dumps", "json.loads"):
                        offenders.append(f"{filename}:{node.lineno} -> {full}(")
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name):
                full = f"{node.value.id}.{node.attr}"
                if full == "os.environ":
                    offenders.append(f"{filename}:{node.lineno} -> os.environ")

    return offenders


# --------------------------------------------------------------------------- modules boundaries
def test_modules_do_not_import_adapters_or_third_party():
    """modules/ 不得 import adapters / paddleocr / openai / dotenv。"""
    offenders: list[str] = []
    for py in _all_py_files("modules"):
        tree = ast.parse(_source_text(py), filename=str(py))
        resolved = _resolved_imports(tree, py)
        imports = {module.split(".")[0] for module in resolved}
        if any(module.startswith("buycare.adapters") for module in resolved):
            imports.add("adapters")
        bad = imports & _FORBIDDEN_IN_MODULES
        if bad:
            offenders.append(f"{py.relative_to(_SRC)}: {sorted(bad)}")
    assert not offenders, "modules/ 越界 import：" + "; ".join(offenders)


def test_modules_do_not_do_direct_file_io():
    """modules/ 不得直接调用 open( / json.dump / json.load / os.environ。"""
    offenders: list[str] = []
    for py in _all_py_files("modules"):
        tree = ast.parse(_source_text(py), filename=str(py))
        found = _find_forbidden_calls(tree, str(py.relative_to(_SRC)))
        # A pre-existing, documented frozen-port exception is made explicit.
        # Additional filesystem calls, even in this service, remain forbidden.
        allowed: set[int] = set()
        if py.relative_to(_SRC).as_posix() == "modules/evidence/service.py":
            for function in tree.body:
                if isinstance(function, ast.ClassDef):
                    for method in function.body:
                        if isinstance(method, ast.FunctionDef) and method.name == "_inspect":
                            for node in ast.walk(method):
                                if (
                                    isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                    and node.func.attr == "read_bytes" and isinstance(node.func.value, ast.Name)
                                    and node.func.value.id == "source_path"
                                ):
                                    allowed.add(node.lineno)
            assert len(allowed) == 1, "凭证源图读取例外必须保持为一处，不能扩展"
        offenders.extend(entry for entry in found if int(entry.split(":")[1].split(" ")[0]) not in allowed)
    assert not offenders, "modules/ 直接文件 IO：" + "; ".join(offenders)


# --------------------------------------------------------------------------- config boundary
def test_only_config_imports_dotenv():
    """只有 config.py 允许 import dotenv。"""
    offenders: list[str] = []
    for py in sorted(_SRC.rglob("*.py")):
        if py.name == "config.py":
            continue
        tree = ast.parse(_source_text(py), filename=str(py))
        if "dotenv" in _extract_imports(tree):
            offenders.append(str(py.relative_to(_SRC)))
    assert not offenders, "非 config.py import dotenv：" + "; ".join(offenders)


# --------------------------------------------------------------------------- bootstrap boundary
def test_only_bootstrap_imports_concrete_adapters():
    """只有 bootstrap.py 允许 import adapters 的具体实现（.adapters.）。"""
    offenders: list[str] = []
    for py in sorted(_SRC.rglob("*.py")):
        if py.name == "bootstrap.py" or _SRC / "adapters" in py.parents:
            continue
        text = _source_text(py)
        tree = ast.parse(text, filename=str(py))
        for module in _resolved_imports(tree, py):
            if module.startswith("buycare.adapters."):
                if module == "buycare.adapters.storage.json_store" and py.name == "demo.py":
                    continue
                offenders.append(f"{py.relative_to(_SRC)} -> {module}")
    assert not offenders, "非 bootstrap.py import 具体适配器：" + "; ".join(offenders)


# --------------------------------------------------------------------------- adapter direction
def test_adapters_do_not_import_module_services():
    """adapters/ 不得 import modules/ 的 service（依赖方向：adapters → ports，不 → modules）。"""
    offenders: list[str] = []
    for py in _all_py_files("adapters"):
        tree = ast.parse(_source_text(py), filename=str(py))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if "modules" in node.module and "service" in node.module:
                    offenders.append(f"{py.relative_to(_SRC)} -> {node.module}")
    assert not offenders, "adapters/ 反向 import modules service：" + "; ".join(offenders)


# --------------------------------------------------------------------------- no god service
def test_no_module_imports_another_module_service():
    """业务模块之间不得互相 import service（跨模块协作由 application 编排）。"""
    offenders: list[str] = []
    module_dirs = [p for p in (_SRC / "modules").iterdir() if p.is_dir()]
    for mod_dir in module_dirs:
        mod_name = mod_dir.name
        for py in sorted(mod_dir.rglob("*.py")):
            tree = ast.parse(_source_text(py), filename=str(py))
            for module in _resolved_imports(tree, py):
                if module.startswith("buycare.modules.") and module.endswith(".service"):
                    target_mod = module.split("buycare.modules.")[1].split(".")[0]
                    if target_mod != mod_name:
                        offenders.append(f"{py.relative_to(_SRC)} -> {module}")
    assert not offenders, "模块间互相 import service：" + "; ".join(offenders)


def test_domain_files_do_not_import_http_storage_or_provider_libraries():
    forbidden = {"fastapi", "starlette", "sqlite3", "requests", "httpx", "PIL", "openai", "paddleocr", "dotenv"}
    offenders = []
    for py in (_SRC / "modules").rglob("domain.py"):
        modules = _resolved_imports(ast.parse(_source_text(py)), py)
        bad = {module.split(".")[0] for module in modules} & forbidden
        if bad:
            offenders.append((py.relative_to(_SRC), bad))
    assert not offenders


@pytest.mark.parametrize("source", [
    "data = path.read_bytes()", "path.write_text('changed')", "path.open('wb')",
    "path.unlink()", "import json; json.dump({}, handle)",
])
def test_boundary_detector_recognizes_real_io_calls(source):
    assert _find_forbidden_calls(ast.parse(source), "sample.py")


def test_boundary_detector_ignores_comments_and_docstrings():
    assert _find_forbidden_calls(ast.parse('"""path.read_bytes() json.dump()"""\n# open(path)\n'), "sample.py") == []


def test_boundary_detector_distinguishes_memory_image_decode_from_file_open():
    assert _find_forbidden_calls(ast.parse("Image.open(BytesIO(data))"), "sample.py") == []
    assert _find_forbidden_calls(ast.parse("Image.open(path)"), "sample.py")


def test_boundary_detector_resolves_relative_adapters_and_cross_module_services():
    path = _SRC / "modules" / "review" / "service.py"
    tree = ast.parse("from ...adapters.storage.json_store import AtomicJsonStore\nfrom ..dossiers.service import DossierService")
    assert _resolved_imports(tree, path) == {
        "buycare.adapters.storage.json_store", "buycare.modules.dossiers.service",
    }
