# 历史资料归档

整理日期：2026-10-14。本目录集中保存已完成阶段的文档、原型、参考截图和早期指南，供追溯使用；当前运行与配置请以 [完整工作区入口](../README.md) 和 [当前验收记录](../docs/final_test_report.md) 为准。

**截图位置已恢复：** 用户的 7 张原截图已全部复制回工作区根目录 `截图/`，原文件名及 SHA-256 与归档清单一致。本目录的 `reference-screenshots/` 现为保留副本；38 文件数量记录的是此前归档操作。

共转移 **38 个文件，2,712,221 字节**，全部在移动前后校验 SHA-256 一致。没有删除设计原稿或用户截图，也没有改写历史正文。逐文件原路径、新路径、大小和哈希见 [迁移清单](manifest-2026-10-14.json)。恢复时按清单将文件移回原位；若原路径已有文件，先比较，不覆盖。

| 原位置（相对完整 project 工作区） | 当前位置 | 内容 |
| --- | --- | --- |
| `docs/test_round1_report.md` | [project-docs/test_round1_report.md](project-docs/test_round1_report.md) | 第一轮测试快照 |
| `docs/migration_plan.md` | [project-docs/migration_plan.md](project-docs/migration_plan.md) | 已完成的 backend 迁移记录 |
| `docs/integration_issues.md` | [project-docs/integration_issues.md](project-docs/integration_issues.md) | 历史联调问题记录 |
| `docs/frontend_backend_integration.md` | [project-docs/frontend_backend_integration.md](project-docs/frontend_backend_integration.md) | 历史联调说明 |
| `aftercare-assistant/docs/fe-*.md` | [frontend-docs/](frontend-docs/) | FE-002 至 FE-008 阶段设计、检查与交接 |
| `aftercare-assistant/design/` | [design/](design/) | 两份原型、两轮品牌方案及原目录相对资源 |
| `aftercare-assistant/deliverables/售后有据前端功能说明与使用指南.docx` | [legacy-guides/售后有据前端功能说明与使用指南.docx](legacy-guides/售后有据前端功能说明与使用指南.docx) | 早期前端指南，不能作为当前后端/AI 能力说明 |
| `截图/` | [reference-screenshots/](reference-screenshots/) | 七张原始参考图，原文件名保留；默认排除 Git，仅供本地参考 |

历史文档中的 `docs/fe-*`、`design/*` 路径表示当时的 Web 工程位置；对应资源现位于本目录的 `frontend-docs/` 与 `design/`。文中端口、环境、测试数量、未完成功能和绝对临时路径是阶段快照，不覆盖当前报告。原型仅展示合成数据，不能用来证明真实 OCR、业务存储或导出功能。

当前两份冻结契约仍在 [api-contract-v1.md](../docs/api-contract-v1.md) 和 [openapi-v1.json](../docs/openapi-v1.json)；核心协议来源保留在 [core_architecture.md](../docs/core_architecture.md)。现用品牌 SVG 和 512px PNG 仍在 `../deliverables/`，前端运行品牌资源仍在 `../frontend/src/assets/brand/`。
