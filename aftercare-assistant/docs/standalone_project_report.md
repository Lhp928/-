# 独立项目目录整理与本机安装验收

**最新启动入口：** 按用户补充要求已提供根目录 `一键启动.bat`，自动检查并补装环境后启动两端。原手动命令作为调试备用。见 [一键启动验收](one_click_start_report.md)。

日期：2026-10-15（Asia/Shanghai）。根据用户最新指令，不使用 Docker，按 requirements 安装，并使 `aftercare-assistant` 不依赖父目录 `project` 的后端源码或配置。

## 文件整理

- 原 `project/src/buycare` → `backend/src/buycare`。
- 原 `project/pyproject.toml` → `backend/pyproject.toml`，安装同时包含 `buycare`、`app` 和 SQL。
- 原核心 `tests/unit、integration、fixtures` → `backend/tests`，与 HTTP 测试使用同一入口。
- SQL → `backend/app/migrations`，随 Python 包分发；同步最小路径调整。
- 根 requirements 与原 backend 清单核对合并，当前只保留 `backend/requirements.txt` 作为安装清单。
- 原根 `.env.example` → `backend/cli.env.example`；原根 CLI 用法 → `backend/CORE_CLI.md`。
- 原根 `docs`、`scripts` → 当前项目目录；更新 README 和启动、验收路径。
- 增加 `scripts/start-backend.ps1`、`scripts/start-frontend.ps1`，统一进入正确工作目录。前端脚本明确使用 API 模式。
- 移除已取消 Docker 方案的 `.dockerignore`，没有制作 Dockerfile、Compose 或镜像。

上级 `project` 中用户 7 张截图原位置保留，IDE 资料保留；它们不是应用运行依赖。复制项目到新机器后应重建环境，不能把本机 .venv/node_modules 当作可跨平台环境交付。

## 保护与边界

原后端 `.env`、前端 `.env.local`、两份冻结 API 契约和 7 张用户截图共 11 个文件 SHA-256 一致，见 [保护清单](reorganization-protected-files-2026-10-15.json)。未改变密钥、默认数据存放位置、业务 API、数据库表或模型行为；未调用收费 AI 服务。

实际数据路径配置没有指向本项目目录之外。默认配置仍按工作目录读取 `.env` 与 `./var`，故启动入口先进入 backend；这不改变既有业务数据位置。一个数据库仍只运行一个后端进程。

## 安装与验收

实际项目目录与独立中文路径副本均完成验收。完整机器记录见 [本轮验收结果](standalone_verification_2026-10-15.json)，迁移字节清点见 [后端迁移清单](backend_relocation_manifest_2026-10-15.json)。

| 项目 | 结果 |
| --- | --- |
| 后端 requirements 与本地包安装 | backend/.venv 已就绪，pip 可用，pip check 通过，无 Paddle |
| 后端合并全量测试 | 548 passed（核心 290 + HTTP 258）|
| 独立中文路径副本全量测试 | 548 passed；未复制实际 .env、数据或旧环境 |
| wheel 独立安装 | app/buycare 从副本 site-packages 加载，-I 隔离旧源码路径；两 SQL 随包存在 |
| 独立安装包的实际 HTTP 闭环 | 18 passed，0 failed；fake provider，无收费 API |
| 前后端启动脚本实测 | 后端健康检查、前端 HTML 均 HTTP 200；测试服务已关闭 |
| 统一 scripts/verify-project.ps1 | Windows PowerShell 5.1 下 548 + 638 与 lint/build 均通过 |
| 前端真实项目目录 `npm ci` | 锁定安装 300 个包，未改 package-lock |
| 前端 API 模式 lint/build | 均通过 |
| 前端离线回归 | 638 passed，0 failed |
| 前端源码、脚本和配置哈希 | 92 文件未变 |
| PowerShell 启动/验收脚本语法 | 三个脚本均通过解析，UTF-8 BOM 兼容 Windows PowerShell 5.1 |
| 截图、配置、契约保护检查 | 11 文件哈希一致 |

本机默认 npm/uv 缓存 ACL 有限制，采用本任务独立缓存完成安装，没有修改全局权限。当前 Python 3.11.16、Node 24.19.0；fastapi 0.143.1、starlette 1.8.0、pydantic 2.14.1、openai 3.31.0。requirements 使用范围约束，本次新版本均已复验；上一轮 OSV 查询不代表本次这些版本已重新审计。依赖环境保留在 `backend/.venv` 与 `frontend/node_modules` 供用户立即测试；生成物和私有资料受 Git 忽略规则保护。安装及验收产生的专属 uv 缓存和独立副本虚拟环境已删除，仅保留本机可运行环境与少量临时证据。

后端环境、前端依赖、dist 文件逻辑大小分别约 **57.79 MB, 185.39 MB, 0.29 MB**，不含基础 Python/Node 运行时和业务资料；不等于文件系统物理占用。

## 启动

在 `aftercare-assistant` 目录打开两个 PowerShell 窗口，分别执行：

```powershell
.\scripts\start-backend.ps1
```

```powershell
.\scripts\start-frontend.ps1
```

浏览器打开 http://127.0.0.1:5173 。后端 8000，前端代理使用该端口；停止时在各窗口按 Ctrl+C。环境安装步骤及无需脚本的等效命令见 [README](../README.md)。

## 冻结判断

目录迁移不关闭上一轮真实环境发现的 R21（High，字段提取提示/输出契约）与 O02（OCR 等待风险）。完整 AI 版本仍不建议冻结；用户真实测试应分别验证手工档案、上传/导出和真实 AI，并注意失败不等于数据已丢失。原有其他已知问题和复现继续以 [最后真实环境审查](final_real_environment_review.md) 为准。
