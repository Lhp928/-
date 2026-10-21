"""命令行演示入口（契约：demo 仅解析输入、调用用例、展示结果）。

用法::

    # 显式 fake 演示模式（无需网络/密钥）
    python -m buycare.demo --mode fake init --product "智能手表X1运动版"
    python -m buycare.demo --mode fake process --dossier <id> --image receipt.png
    python -m buycare.demo --mode fake confirm --draft var/review/<draft_id>.json

    # real 模式（DeepSeek 视觉 OCR + 提取，需配置服务端密钥）
    python -m buycare.demo --mode real init --product "..."
    python -m buycare.demo --mode real process --dossier <id> --image receipt.png
    python -m buycare.demo --mode real confirm --draft var/review/<draft_id>.json

本模块**不**实现 OCR / 提取 / 期限计算 / 持久化逻辑，全部委托给 bootstrap 组装出的用例。
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from .adapters.storage.json_store import JsonStoreError
from .application.confirm_and_calculate import ConfirmAndCalculateUseCase
from .application.process_evidence import ProcessEvidenceRequest
from .bootstrap import AppContainer, build_app
from .config import AppConfig
from .modules.dossiers.domain import Money
from .modules.dossiers.ports import DossierNotFound
from .modules.evidence.ports import ImageValidationError
from .modules.review.service import VersionConflictError

#: 演示可捕获的预期错误（打印清晰信息并以非 0 退出）。
_EXPECTED_ERRORS = (
    DossierNotFound,
    ImageValidationError,
    VersionConflictError,
    JsonStoreError,
    FileNotFoundError,
    ValueError,
    RuntimeError,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="buycare.demo",
        description="买后无忧（BuyCare）第一阶段核心流程演示",
    )
    parser.add_argument(
        "--mode",
        choices=["fake", "real"],
        default=None,
        help="覆盖配置中的适配器选择：fake=确定性替身；real=deepseek_vision+deepseek（默认沿用 .env/环境变量）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    init_p = sub.add_parser("init", help="创建购买档案")
    init_p.add_argument("--product", required=True, help="商品名称")
    init_p.add_argument("--merchant", default=None, help="商家")
    init_p.add_argument("--channel", default=None, help="购买渠道")
    init_p.add_argument("--amount", default=None, help="金额（如 1299.00）")

    process_p = sub.add_parser("process", help="导入凭证并生成待核对 JSON")
    process_p.add_argument("--dossier", required=True, help="档案 id")
    process_p.add_argument("--image", nargs="+", required=True, help="一张或多张凭证图片路径")

    confirm_p = sub.add_parser("confirm", help="提交核对并计算期限")
    confirm_p.add_argument("--draft", required=True, help="用户修改后的待核对 JSON 路径")

    return parser


def _resolve_config(mode: str | None) -> AppConfig:
    config = AppConfig.from_env()
    if mode == "fake":
        return replace(config, ocr_provider="fake", extraction_provider="fake")
    if mode == "real":
        return replace(config, ocr_provider="deepseek_vision", extraction_provider="deepseek")
    return config


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        config = _resolve_config(args.mode)
        container = build_app(config)
        if args.command == "init":
            return _run_init(container, args)
        if args.command == "process":
            return _run_process(container, args)
        if args.command == "confirm":
            return _run_confirm(container, args)
        print(f"[错误] 未知命令：{args.command}", file=sys.stderr)
        return 2
    except _EXPECTED_ERRORS as exc:
        print(f"[错误] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


def _run_init(container: AppContainer, args: argparse.Namespace) -> int:
    amount = Money(amount=Decimal(args.amount)) if args.amount else None
    dossier = container.dossiers.create(
        product_name=args.product,
        merchant=args.merchant,
        channel=args.channel,
        amount=amount,
    )
    print(f"已创建档案：dossier_id={dossier.dossier_id}")
    return 0


def _run_process(container: AppContainer, args: argparse.Namespace) -> int:
    req = ProcessEvidenceRequest(
        dossier_id=args.dossier,
        image_paths=[Path(p) for p in args.image],
    )
    result = container.process_evidence.run(req)
    print(f"档案：{result.dossier_id}")
    if result.evidence_ids:
        print(f"凭证：{', '.join(result.evidence_ids)}")
    else:
        print("凭证：（无新增）")
    print(f"待核对 JSON：{result.draft_path}")
    print("候选摘要：")
    for candidate in result.candidates:
        print(f"  - {_format_candidate(candidate)}")
    print("请编辑上述 JSON（置 selected=true 并补齐/修正 value），再执行 confirm。")
    return 0


def _run_confirm(container: AppContainer, args: argparse.Namespace) -> int:
    confirm: ConfirmAndCalculateUseCase = container.confirm_and_calculate
    result = confirm.run(Path(args.draft))
    deadline = result.deadline
    print(f"档案：{result.dossier_id}")
    print(f"确认版本：v{result.new_version}（confirmation_id={result.confirmation_id}）")
    print(f"期限类型：{deadline.deadline_type.value}")
    if deadline.status.value == "RESOLVED" and deadline.due_date is not None:
        print(f"期限状态：RESOLVED")
        print(f"到期日：{deadline.due_date.isoformat()}")
    else:
        print(f"期限状态：PENDING")
        print(f"待补原因：{deadline.pending_reason}")
    print(f"结果文件：{result.deadline_path}")
    return 0


def _format_candidate(candidate) -> str:
    status = candidate.status.value
    if status == "MISSING":
        return f"{candidate.name} [MISSING] {candidate.reason}"
    if status == "CONFLICT":
        return f"{candidate.name} [CONFLICT] {len(candidate.alternatives)} 个候选来源"
    return f"{candidate.name} = {candidate.value!r}（{status}，block={candidate.source_block_id}）"


if __name__ == "__main__":
    raise SystemExit(main())
