"""后台任务执行器：调用 application 用例，不复制业务规则。"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.application.container import Container


def run_extraction_job(container: Container, job_id: str) -> None:
    container.extraction_service.run(job_id)


def run_export_job(container: Container, job_id: str) -> None:
    container.export_service.run(job_id)
