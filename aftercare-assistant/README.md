# 售后有据 Aftercare Assistant

售后档案、原始凭证、AI 候选、人工核对和证据 ZIP 应用。前端 Vue/TypeScript/Pinia，后端 FastAPI/SQLite，云端 OCR 不安装本地模型。

本目录是完整项目和 Git 根目录。后端源码、配置模板、依赖、迁移与全部 Python 测试均在 `backend/`，不再依赖上级 `project/`。采用本机 requirements 安装，不使用 Docker。

## 项目结构

```text
aftercare-assistant/
  backend/
    app/                    HTTP API、业务用例、仓储、配置、migrations SQL
    src/buycare/            核心领域、OCR/LLM 与存储适配器
    tests/                 HTTP 及核心 unit/integration/fixtures
    pyproject.toml         本地 Python 包元数据
    requirements.txt       后端及测试依赖清单，无 Paddle 依赖
    .env.example           Web 配置模板；真实 .env 保持本地私有
    .venv/                 本机安装环境，不纳入源码交付
  frontend/                Vue 源码、package-lock、前端检查
  一键启动.bat              自动检查/补装环境、启动两端并打开浏览器
  .runtime/                自动生成的运行时、安装状态、缓存与日志
  scripts/                 环境准备、启动与统一验收入口
  docs/                    API 契约、审查、OCR、测试与整理记录
  deliverables/            品牌交付素材
  archive/                 历史资料，不是运行依赖
```

## 一键启动

Windows 下双击项目根目录 **`一键启动.bat`**。

启动入口会检查 Python、Node、后端虚拟环境、requirements、本地包与前端锁定依赖。缺少环境或依赖时自动下载并安装；检查通过则复用现有安装。全部准备完成后启动前后端，等待后端及前端代理健康检查成功，再打开 **http://127.0.0.1:5173**。

首次补装需要联网并保持启动窗口打开。缺少基础运行时时放入本项目 `.runtime`；不要求管理员权限，不修改系统 PATH。后端仍按 requirements 安装，不使用 Docker，不下载 OCR 模型。已有 `.env`、业务数据和截图不会被覆盖。

仅新增检查命令或调整配置文件格式不会重新安装前端依赖。已有 Node 但缺少 npm、确需安装依赖时，窗口会明确说明补装 npm 的原因；依赖和锁文件健康时直接复用。更新项目依赖后，请先保存草稿、关闭原启动窗口，再重新一键启动，以清理旧前端进程的解析缓存。

正常启动后保留一个控制窗口：按 **Q、回车或 Ctrl+C** 停止；关闭窗口也会结束本次启动的服务。浏览器窗口不受影响。端口 8000/5173 被占用时会明确提示，不会结束其他服务；下载、安装或服务启动失败会显示提示，服务日志在 `.runtime/backend.log` 与 `.runtime/frontend.log`。

`backend/.env` 不存在时自动从模板创建，已有文件保留。运行后可从侧栏 **OCR 设置** 保存或删除模型密钥，后端仍写入该文件；刷新、重启后保留，前端不回显。未配置时人工档案功能可用，真实 AI 会明确报未配置；环境自动安装不会替用户申请 API Key。

## 新增物品与 OCR

**添加物品 → 上传订单识别 → 选择图片 → 上传并识别**。名称、金额等识别结果自动填入核对草稿，未识别处可手动补填，已编辑字段不会被迟到结果覆盖；核对后点击 **确认信息** 保存。原有手动新增表单保留，无需上传也能录入。

视觉识别同时提供分类建议，限定为未分类、数码、家电、家居、其他。分类依据来自真实商品描述，信息不足或多图冲突时保留未知，允许手动选择；已编辑的分类不会被覆盖。更新后重启服务并重新发起识别，旧提取任务不会自动补分类。

型号/规格已接通现有 `model` 候选；也支持同块带数量或“已选”上下文的 SKU 属性行，标题截断不影响独立提取规格。退货、价保及其适用条件保留在 `quote` 中。冲突、来源失效或超过现有长度上限时提示人工核对；不会根据退货/价保期推算保修或截止日期。合成订单及真实地垫订单的云端识别、确认和刷新保存已验证，详见 [型号与政策验收](docs/model_policy_extraction_report.md)。旧提取任务需重新发起识别。

名称优先读取商品标题，规格读取已选属性或明确颜色、型号、尺寸等标签；“已选：黑色”“已选WH-1000XM5”“功率：30W”等也可提取。支持数量单独位于规格前后、规格详情被截断的订单布局，保留完整可见的颜色与版本。缺少规格时统一显示 **未提取到规格，请手动填写**，历史识别任务的内部核验提示也会转换为中文操作建议。不能辨认的内容保持未知，手动填写和修改继续保留；不会把一段已选规格直接同时填成名称。

上传操作开始后会创建“待核对订单”并保留原图；识别失败可重试或人工补全。只选图片不会建档。完整刷新不保存未提交草稿或原始 File，已接受的提取任务可按 URL 恢复。

侧栏 **OCR 设置 → 保存密钥** 即对新请求生效；**删除已保存的密钥 → 确认删除密钥** 同时清除后端持久配置与后续任务引用，重启后不恢复。“已配置”只代表存在，不验证额度/有效性。由系统环境变量管理时页面会明确拒绝假删除，需先移除外部变量并重启。详细范围见 [OCR 与设置验收](docs/ocr_import_settings_report.md)。

## 删除凭证与物品

在物品详情的 **凭证** 页，点击对应票据旁的删除按钮并确认，只删除该张票据，已填写的物品信息和其他票据保留。删除会使依赖该票据的旧识别结果和导出材料失效。

详情的 **删除整个物品** 则会删除该物品及其关联票据、时间线、识别任务和导出文件，确认窗口会明确提示，删除后返回物品列表。两种操作均不可撤销；已经下载到其他位置的副本仍由持有人保管。识别或导出进行中时需等待任务完成；遇到版本冲突先获取最新资料，再核对并删除。

## 手动安装（备用）

需要 Python 3.11+、Node.js `^22.18.0 || >=24.12.0` 与 npm。以下在本目录执行，无需管理员权限或全局安装 Python 包：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
# 仅当 .env 不存在时复制模板，保留已有密钥和数据路径。
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
cd ../frontend
npm ci
cd ..
```

requirements 安装第三方依赖，`-e .` 安装本目录的 `app` 与 `buycare` 本地包；两步都需要。云端 OCR 不下载 PaddleOCR/PaddlePaddle 或模型。

在 `backend/.env` 填写 `BUYCARE_DEEPSEEK_API_KEY`，仅后端保存密钥。前端 `frontend/.env.local` 设置 `VITE_DATA_MODE=api`；密钥不得放入 `VITE_*`。已有文件保留，不覆盖。

## 手动启动与人工测试

需要单独调试时，可在两个 PowerShell 窗口进入项目目录，分别运行 `scripts/start-backend.ps1` 与 `scripts/start-frontend.ps1`。详细一键启动行为与验收见 [一键启动记录](docs/one_click_start_report.md)。

也可直接启动，无需激活虚拟环境；分别在 `backend`、`frontend` 目录执行：

```powershell
# backend
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
# frontend（Node 已在 PATH 时，不依赖全局 npm 命令）
node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort
```

建议依次验证新建档案、编辑保存、中文图片上传、刷新后保留、人工核对、ZIP 导出，再单独测试真实 AI。默认资料库位于 `backend/var`；一个 SQLite 数据库只运行一个后端进程。不要更换启动目录或随意删除 var。现有自定义数据路径继续服从 .env。

## 当前限制与验证

2026-10-20 完成名称/规格区分、单票和整件物品删除，随后修复抖音订单规格被校验清空及内部提示外露。当前后端 **1050**、启动 **8**、前端 **834** 项检查及 lint/build 全部通过，真实订单规格的前端采用、确认和刷新也已验收，见 [规格与删除验收](docs/ocr_spec_and_delete_report.md) 及 [订单规格与提示修复](docs/ocr_order_warning_followup.md)。此前5张公开订单及2张用户订单已确认保存，其中跨行名称、低清香型需要人工处理；完整比赛版本仍不无条件冻结。已知 CLI 并发写入 R22、图片告警 R23 等历史边界保留，见 [此前型号与政策验收](docs/model_policy_extraction_report.md)、[OCR/设置验收](docs/ocr_import_settings_report.md) 及 [上一轮审查](docs/final_real_environment_review.md)。

公开部署还需要可信身份接入、签名会话、cookie/来源配置；当前默认 loopback 本机运行。AI 只生成候选，用户确认后才写入业务档案。

```powershell
# backend 中运行全部 Python 测试
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
# frontend 中运行前端检查
npm run lint
npm run build
# 或在项目根运行统一离线验收
.\scripts\verify-project.ps1
```

本机 npm 不在 PATH 时，可向验收脚本传 `-NpmCli <npm-cli.js路径>`；启动前端脚本只需要 Node。`-Live` 检查会创建合成记录，应使用显式 fake provider 和隔离资料库，不能盲跑真实收费服务。

- [后端说明](backend/README.md) / [核心 CLI](backend/CORE_CLI.md)
- [前端模式及检查](frontend/README.md)
- [接口契约](docs/api-contract-v1.md) / [OpenAPI](docs/openapi-v1.json)
- [独立审查](docs/codex_review_report.md) / [最终测试](docs/final_test_report.md)
- [OCR 实况](docs/ocr_status.md) / [文件整理](docs/project_cleanup_report.md)
- [历史归档](archive/README.md)

# 售后有据

把分散的购买信息、商家承诺和售后凭证整理成可查阅的物品档案。

本项目面向消费售后场景，提供物品录入、凭证管理、AI 提取结果核对及证据包导出的前端流程。界面采用简洁的苹果风格，支持桌面和手机布局。

**当前进度：前端主要流程已实现，本地模式可运行；真实后端接口尚未联调。** 上传、AI 提取、核对入库和 ZIP 导出需要后端服务支持。测试替身通过不代表真实接口已经可用。

## 功能一览

| 功能 | 已实现的前端能力 |
| --- | --- |
| 物品工作区 | 物品列表、关键词搜索、全部 / 待补充 / 已核对筛选、概览 / 凭证 / 时间线 |
| 新增与编辑 | 名称、型号、分类、商家、金额、购买日期、商家承诺；字段校验与未保存退出提示 |
| 本地保存 | 在当前浏览器保存手动录入的记录，刷新后恢复 |
| 凭证管理 | 单张 JPEG、PNG、WebP 图片选择与预览，最大 10 MiB；API 模式支持上传和已上传原图查看 |
| AI 信息提取 | 发起提取任务、显示任务状态、展示候选字段及原文依据；识别由后端执行 |
| 人工核对 | 用户选择采用候选内容、补充信息并提交核对；不自动覆盖用户资料 |
| 证据包导出 | 发起服务端 ZIP 导出任务、查看状态、下载结果及显示有效期 |
| 界面与交互 | 响应式布局、弹窗焦点管理、加载 / 失败 / 重试状态、据印品牌图标 |

本地模式中的示例记录是合成数据，没有真实原始凭证。人工录入与核对不代表法律认定或凭证真实性鉴定。

## 快速启动

环境要求：Node.js `^22.18.0 || >=24.12.0`，以及 npm。

在仓库根目录打开终端，执行：

```sh
cd frontend
npm ci
npm run dev
```

浏览器地址以终端输出为准，默认是 `http://localhost:5173`。

## 本地模式与后端模式

| 模式 | 数据来源与可用范围 |
| --- | --- |
| `local`（默认） | 浏览器 localStorage；可新增、编辑、搜索和查看物品，可选择图片预览但不上传；首次初始化合成样本 |
| `api` | 后端数据；用于上传、提取、核对和导出等完整流程；不读取或自动上传本地记录，请求失败不回退本地数据 |

要连接后端，在 `frontend/.env.local` 中新增或修改下面的配置项，保留已有的其他配置：

```dotenv
VITE_DATA_MODE=api
```

文件不存在时可参考 [环境变量示例](frontend/.env.example) 创建。修改后重启开发服务；切回本地模式时设为 `local`。

开发代理将 `/api` 转发到 `http://127.0.0.1:8000`，接口基础路径为 `/api/v1`。后端约定使用 Python / FastAPI，接口实现与联调要求见下方文档。

本地记录只保存在当前浏览器，清除网站数据会丢失这些记录。前端不要配置模型 API 密钥。

## 文档入口

| 文档 | 用途 |
| --- | --- |
| [功能说明与使用指南（Word）](deliverables/售后有据前端功能说明与使用指南.docx) | 面向使用者的功能梳理、操作说明与当前完成范围，可下载阅读 |
| [前端工程说明](frontend/README.md) | 安装、模式配置、检查命令、源码结构与部署说明 |
| [后端接口契约](docs/api-contract-v1.md) | 前后端协作依据：路径、字段、响应、错误与版本控制 |
| [OpenAPI 定义](docs/openapi-v1.json) | 供后端开发及接口工具使用的结构化接口描述 |
| [联调与交付说明](docs/fe-008-integration.md) | 接口状态、后端配合事项、演示步骤与待验收项 |
| [设计参考说明](design/README.md) | 已保留的页面原型与设计参考 |

## 项目目录

```text
.
├── frontend/       # Vue 3 + TypeScript + Router + Pinia + Vite 前端
├── docs/           # 接口契约、设计说明、验收与联调记录
├── design/         # 页面原型、品牌方案等设计参考
├── deliverables/   # Word 功能指南与独立图标文件
├── .agents/skills/ # 项目内的设计与开发 Skills
├── AGENTS.md       # 项目协作约定
└── README.md       # 仓库首页说明
```

## 检查与部署

在 `frontend/` 中执行 `npm run build` 进行类型检查并构建，产物位于 `frontend/dist/`。其他检查命令见 [前端工程说明](frontend/README.md)。

生产部署需要配置前端路由回退，并将同源 `/api` 反向代理至后端；Vite 开发代理不会随构建产物发布。运行模式在构建时确定，切换模式后需重新构建。

当前不包含提醒推送、订单平台同步、支付、自动投诉或法律判断。真实 OCR / AI 服务、会话签发与完整业务联调由后端配合完成。
gitcode/main
