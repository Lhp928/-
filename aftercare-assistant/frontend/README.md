# 售后有据 · 前端

Vue 3 + TypeScript + Vue Router + Pinia + Vite 构建的售后档案管理前端。
已接入后端 API，支持物品录入、凭证上传与原图查看、AI 候选提取、人工核对和证据 ZIP 导出闭环。

## 环境要求

- Node.js `^22.18.0 || >=24.12.0`（见 `package.json` engines）
- npm（随 Node 安装）

## 安装与启动

从项目根目录 `aftercare-assistant` 进入前端：

```sh
cd frontend
npm ci
npm run dev
```

浏览器地址以终端输出为准（默认 `http://localhost:5173`）。

## 数据模式

通过 `VITE_DATA_MODE` 环境变量切换，默认 `local`：

| 模式 | 说明 |
|------|------|
| `local` | 浏览器 localStorage；首次初始化合成样本，也保存用户手动新增、编辑的记录；不请求后端 |
| `api` | 通过 Vite 代理请求后端 `http://127.0.0.1:8000`，不回退本地假数据 |

切换方法：在 `frontend/.env.local` 中新增或修改 `VITE_DATA_MODE`，保留该文件已有的其他配置。文件不存在时才参考 `.env.example` 创建。

```sh
# frontend/.env.local 中的配置项
VITE_DATA_MODE=api
```

保存后停止并重新运行 `npm run dev`。切回本地模式时设为 `local`。构建产物的模式在构建时确定，切换后需要重新构建。API 模式不读取或自动上传本地记录。

使用 API 模式前，按 [后端说明](../backend/README.md) 在另一个终端启动服务，监听 `http://127.0.0.1:8000`。本地联调使用隔离的合成测试资料；后端会话和模型密钥均由后端配置，不放入 `VITE_*` 变量。

## 后端代理

`vite.config.ts` 配置 `/api` 代理到 `http://127.0.0.1:8000`，开发时保持同源请求。
当前请求使用相对地址 `/api/v1`；生产构建产物不包含开发代理，部署时需将同源 `/api` 反向代理到后端，并为前端路由配置 `index.html` 回退。若后续改为浏览器直接跨域请求，需要另外适配 API 地址及 CORS、credentials 和 cookie 策略；仅配置 CORS 不会改变当前请求地址。

接口契约见 `../docs/api-contract-v1.md`，OpenAPI schema 见 `../docs/openapi-v1.json`。

## 已实现功能

新增窗口同时提供“上传订单识别”和原手动表单。识别成功自动填核对草稿、缺失手填、人工确认入库。分类候选限定未分类、数码、家电、家居、其他，允许人工改选；迟到结果不能覆盖人工分类，无有效建议则保留原选择。侧栏“OCR 设置”通过后端保存/删除 Key，刷新和重启后保留配置状态，浏览器不存储或回显 Key；保存状态不证明有效性。详见 [使用和验收边界](../docs/ocr_import_settings_report.md)。`npm run check:order-import`（62 项）与 `npm run check:ocr-settings`（55 项）已纳入统一验收。

后端已接通型号/规格和退货、价保及条件，继续使用原九字段中的 `model` / `quote`，前端无需更换接口或新增表单。新增 12 项真实 SFC/Pinia/API 模块回归，纳入 `check:extraction`；包括标题截断时独立显示已选规格、人工修改、确认及重新 GET。合成订单及公开地垫订单完成浏览器真实云端识别、确认和刷新读取。详见 [型号与政策验收](../docs/model_policy_extraction_report.md)。

名称输入支持换行：新增、编辑和核对窗口可以完整查看已取得的长名称，并保留原 60 字符上限。订单原图自身省略的标题后文需要完整截图或手动填写，不由 AI 猜补。该展示补充通过 311 项相关检查、lint/build 及 60 字名称真实浏览器保存刷新验收，详见同一验收报告。

同日7图批测已验证实际API候选的九字段自动填入、确认与刷新保存，API/SQLite共75项核对通过。索尼完整跨行名称、清新剂香型分别经过一次人工补充/纠错，修改后正常保存；不将其算作自动识别全部正确。最终全量前端767项及lint/build通过，后端852、启动8，详见上述报告的最新逐图结果。

| 功能 | 当前行为 |
|------|----------|
| 物品列表与筛选 | API 获取完整档案集合，前端派生搜索、全部/待补充/已核对筛选和状态计数 |
| 新增/编辑物品 | 7 字段录入；金额使用整数分；新增使用幂等键，编辑使用服务端 revision |
| 物品详情 | 概览/凭证/时间线三个标签页；刷新后重新加载服务端业务记录 |
| 凭证上传 | 单张 JPEG/PNG/WebP，最大 10 MiB；multipart 上传，成功后采用完整服务端 Item |
| 原图预览 | 从后端读取原文件，弹层显示；适应窗口/查看原尺寸，加载失败可重试 |
| AI 信息提取 | 选择 1–5 张凭证创建任务；可见时每 2 秒串行轮询；显示九字段候选与原文依据 |
| 人工核对 | 用户明确采用候选或手动编辑草稿，再确认九字段入库；AI 输出不自动覆盖档案 |
| 证据 ZIP 导出 | 后端按任务创建时的 revision 冻结档案与原件；前端查询任务、校验 ZIP 响应并下载 |

local 模式支持本地物品列表、新增、编辑、详情和表单校验；合成凭证元信息不代表真实文件。本地模式不提供真实上传、AI 提取、确认入库或证据包下载。

API 闭环的真实 HTTP 检查入口为 `npm run check:live`，需要已运行的隔离后端，并显式设置两个 provider 为 fake；不能对真实收费服务盲跑此演示脚本。后端当前默认为 DeepSeek 云端 OCR/提取，密钥只在 backend/.env 配置；留空时明确报未配置。fake 联调不能证明真实识别效果。

## 请求失败与恢复

- JSON 请求（含响应体）默认最多等待 30 秒；上传和下载最多等待 90 秒。超时或取消只结束客户端等待，不推定服务器已经回滚。写请求显示“服务端处理结果尚未确认”，保留当前操作的幂等键和请求快照，由用户手动重试核实；不会自动重试 POST 或伪造保存成功。PATCH 结果未知时提示先重新获取最新资料。
- `409 REVISION_CONFLICT` 保留编辑/核对草稿或已选文件。点击“重新获取最新资料”只读取最新版本，之后由用户检查并再次保存、上传或确认。旧 AI 任务与版本不一致时需要重新识别或明确转为手动核对。导出冲突读取最新版本后也须再次明确创建任务。
- `429` 读取标准 `Retry-After` 秒数或 HTTP 日期，显示等待时间；同一请求方法和路径在等待结束前不会再次发送 HTTP 请求。
- `401`、`422`、`500`、`503` 保留当前未提交输入并显示错误；字段错误映射到对应输入框。API 失败不会转为本地保存或自动读取合成样本。

## 刷新边界

已保存的 API 业务记录可在完整刷新后重新加载。当前写入操作的草稿、幂等键和请求快照没有跨完整刷新持久化；关闭并丢弃操作或刷新后，不能保证新操作沿用原键。遇到服务器结果未知，应保持当前输入并重试原操作；如果已刷新，先核对服务器现有记录再决定是否发起新操作。

提取任务可通过当前物品路由中的 `jobId` 恢复查询，但未提交核对草稿不随刷新恢复。导出任务仅保存在当前前端会话，完整刷新后的任务恢复尚未实现；普通档案刷新不受此限制。

## 未实现功能

- 浏览器端 ZIP/PDF 生成（ZIP 由后端生成；PDF 未实现）
- 浏览器端 OCR / 模型推理（提取调用后端服务）
- 提醒/通知推送
- 登录/会话签发（依赖后端）
- 订单平台同步、支付、自动维权、法律判断

## 常用命令

```sh
npm run dev          # 开发服务
npm run build        # 类型检查 + 生产构建
npm run lint         # oxlint + eslint（包含自动修复）
npm run format       # prettier 格式化 src/

npm run check:api        # API 服务与 store 检查
npm run check:storage    # 本地存储检查
npm run check:validate   # 字段校验检查
npm run check:local-mode # 本地模式拒绝服务端任务的回归
npm run check:calendar   # 日历、早期年份、时区与存储一致性回归
npm run check:resilience # 悬挂请求、取消、原操作恢复与 Retry-After 回归
npm run check:extraction # 提取与核对检查
npm run check:export     # 导出检查
npm run check:live       # 运行中的后端真实 HTTP 闭环；会写入合成测试记录
```

2026-10-19 前端模块回归合计 **767 项通过**，ESLint、Oxlint、类型检查和生产构建通过。计数由统一验收脚本中的十个 `check:*` 入口合计，`check:live` 和浏览器交互另行统计；实际结果以当次命令输出为准。

除 `check:live` 外，检查脚本导入真实业务模块，仅在网络、存储、时钟及 DOM 等环境边界使用测试替身，不复制业务实现。模块回归不能代替真实后端和浏览器交互验收。

Windows 可从工作区根目录运行统一验收脚本（需先安装 Python 和前端依赖）：

```powershell
.\scripts\verify-project.ps1
# 后端已运行时，追加真实 HTTP 闭环
.\scripts\verify-project.ps1 -Live -ApiBase http://127.0.0.1:8000
```

脚本同时运行核心后端、HTTP 后端与前端检查，并为构建及各检查选择明确的数据模式。仅运行前端模块检查时，在 `frontend/` 内逐项执行上方列出的检查命令。

`check:live` 默认访问 `http://127.0.0.1:8000`，可通过 `AFTERCARE_API_BASE` 指定其他本地测试服务地址。`npm run lint` 包含自动修复；需要只读检查时使用 `npx oxlint .` 和 `npx eslint .`。

## 构建产物

```sh
npm run build
```

输出到 `dist/`：`index.html`、`assets/index-*.css`、`assets/index-*.js`。
`npm run build` 并行执行 TypeScript 类型检查（含检查脚本）与 Vite 构建；命令成功才代表两项均通过。Vite 开发代理不随 `dist` 部署。

## 项目结构

```
src/
├── components/       # UI 组件（items/、evidence/、verification/、export/、navigation/）
├── assets/           # 样式、视觉 token 等静态资源
├── composables/      # 组合式函数（useDialogLayer、useTaskPolling、useVerifyForm 等）
├── config/           # 数据模式配置
├── layouts/          # 布局组件
├── router/           # 路由配置
├── services/         # HTTP 层与 API 服务
│   └── api/          # 各功能 API 服务（items、evidence、extractions、confirm、exports）
├── stores/           # Pinia stores（items、extraction、export）
├── storage/          # local 模式的 localStorage 读写与结构校验
├── types/            # TypeScript 类型定义
├── utils/            # 工具函数
└── views/            # 页面视图
```

## IDE 推荐

[VS Code](https://code.visualstudio.com/) + [Vue (Official)](https://marketplace.visualstudio.com/items?itemName=Vue.volar)（禁用 Vetur）。
