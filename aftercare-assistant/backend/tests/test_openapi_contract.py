"""契约核对：实际生成的 OpenAPI 必须覆盖契约中的全部路径与方法。"""

from __future__ import annotations

from app.main import create_app

_EXPECTED = {
    "/api/v1/health": {"get"},
    "/api/v1/items": {"get", "post"},
    "/api/v1/items/{itemId}": {"get", "patch"},
    "/api/v1/items/{itemId}/files": {"post"},
    "/api/v1/items/{itemId}/files/{fileId}/content": {"get"},
    "/api/v1/items/{itemId}/extractions": {"post"},
    "/api/v1/extractions/{jobId}": {"get"},
    "/api/v1/items/{itemId}/confirm": {"post"},
    "/api/v1/items/{itemId}/exports": {"post"},
    "/api/v1/exports/{jobId}": {"get"},
    "/api/v1/exports/{jobId}/content": {"get"},
}


def test_openapi_covers_contract_paths(client):
    spec = client.app.openapi()
    paths = spec["paths"]
    for path, methods in _EXPECTED.items():
        assert path in paths, f"缺少路径 {path}"
        for method in methods:
            assert method in paths[path], f"缺少 {method.upper()} {path}"


def test_openapi_operation_ids_unique(client):
    spec = client.app.openapi()
    ids = [
        op["operationId"]
        for item in spec["paths"].values()
        for op in item.values()
        if isinstance(op, dict) and "operationId" in op
    ]
    assert len(ids) == len(set(ids))


def test_create_app_is_factory(tmp_path):
    from tests.support import make_settings

    app = create_app(make_settings(tmp_path))
    assert app.title == "售后有据 API"