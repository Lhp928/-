# 前后端联调分析文档（Aftercare）

> 生成时间：2026-10-13
> 范围：将 `aftercare-assistant/frontend`（Vue3 + TS + Pinia）接入当前 FastAPI 后端，实现「新增 → 编辑 → 上传凭证 → AI 提取 → 候选展示 → 人工确认 → 导出 ZIP」真实数据闭环。
> 本文件为**只读分析**产物，尚未改动任何业务代码。

---

## 0. 结论摘要

1. **前端 API 模式已经实现**（不是从零接入）。`stores/*` 内已有 `isApiMode()` 分支，`services/api/*` 已封装全部 13 个接口，`services/http.ts` 是唯一 `fetch` 出口。项目内 `aftercare-assistant/docs/fe-008-integration.md` 记录了实现状态：13 个接口前端调用「已实现、未联调」。
2. **前后端契约字段逐项核对一致**（camelCase、信封、错误码、revision、金额整数分、日期）。详见第 5 节。
3. **前端从未与真实后端联调**（FE-008 记录后端当时不可用）。本次工作的重点是**真实联调验证 + 少量隔离加固 + 联调测试**，而非重写接入逻辑。
4. 后端位置：`C:\Users\admin\Desktop\project\aftercare-assistant\backend`；前端位置：`C:\Users\admin\Desktop\project\aftercare-assistant\frontend`。

---

## 1. 当前前端数据流

调用方向单向、无循环，页面不直接触碰 `fetch`/`axios`：

```
App.vue (RouterView)
  └─ AppLayout.vue            ← 创建 workspace 并 provide；触发 store.initialize()
       └─ ItemsWorkspace.vue  ← 页面编排核心（store + composable + 路由守卫）
            ├─ components/items/*        （纯 props/emit 展示组件）
            ├─ components/evidence/*     （上传弹窗 / 原图预览）
            ├─ components/export/*       （导出弹窗）
            ├─ components/verification/VerifyDialog.vue  （AI 候选 + 人工确认）
            └─ stores/{items,extraction,export}.ts
                 ├─ [api 模式]  services/api/*.ts  →  services/http.ts  →  fetch('/api/v1/...')
                 └─ [local 模式] services/items.ts → storage/items-storage.ts → localStorage
```

关键调用点（`文件:行号`）：

| 环节 | 位置 | 证据 |
|---|---|---|
| 列表初始化唯一入口 | `src/layouts/AppLayout.vue` | `useItemsStore()`(10)、`useItemsWorkspace()`(11)、`provide`(13)、`onMounted → initialize()`(17-21) |
| 页面编排 | `src/views/ItemsWorkspace.vue` | `useItemsStore/useExtractionStore/useExportStore`(46-48)、`useItemForm()`(57)、`itemsStore.add`(323)、`itemsStore.update`(284)、`itemsStore.reloadItem`(96/398/402) |
| 上传 | `src/components/evidence/EvidenceUploadDialog.vue` | `store.uploadEvidence(...)`(198)、`store.reloadItem(...)`(173) |
| 原图预览 | `src/components/evidence/ImagePreviewDialog.vue` | `store.getEvidenceBlob(...)`(56) |
| AI 候选 + 确认 | `src/components/verification/VerifyDialog.vue` | `extractionStore.startExtraction`(246)、`itemsStore.confirmItem`(350)、`useVerifyForm`(30) |
| 导出 | `src/components/export/ExportDialog.vue` | `exportStore.startExport`(103)、`download`(157)、`itemsStore.reloadItem`(118/135) |
| 唯一 fetch 出口 | `src/services/http.ts` | `fetch`(165/226/300)、`BASE_URL='/api/v1'`(9)、`credentials:'include'`(168/229/303) |

> 已确认：全项目仅 `services/http.ts` 直接调用 `fetch`；`package.json` 无 `axios`。

---

## 2. 当前 local 模式实现位置

| 文件 | 职责 |
|---|---|
| `src/storage/storage-keys.ts` | 存储键常量 `aftercare.items`（第 3 行） |
| `src/storage/items-storage.ts` | **唯一 localStorage 读写层**：读 `localStorage.getItem`（146）、写 `localStorage.setItem`（224） |
| `src/services/items.ts` | local 业务：`initializeItems`(40)、`saveNewItem`(80)、`updateItem`(182) |
| `src/services/sample-items.ts` | 合成样本常量 `SAMPLE_ITEMS`（4 条，5-103） |

**样本初始化触发条件**（三者同时满足）：
1. `dataMode === 'local'`（`stores/items.ts:116` 的 `isApiMode()` 为假，走 `149` 行分支）；
2. `readStorage()` 返回 `EMPTY`（`services/items.ts:48`），即首次使用；
3. 已有数据原样返回、不覆盖（`services/items.ts:43-45`）。

`reload()`（`stores/items.ts:160`）复用同一逻辑，`EMPTY` 时重新写样本。

---

## 3. API 模式入口

模式判定：`src/config/data-mode.ts:13` 读 `import.meta.env.VITE_DATA_MODE`，默认 `local`；`isApiMode()`(20)、`isLocalMode()`(24)。测试可用 `globalThis.__FORCE_DATA_MODE='api'` 覆盖（脚本注入）。

`src/stores/items.ts` 内的 api 分支：

| 行为 | 位置 | 说明 |
|---|---|---|
| 初始化 | 116-147 | 先 `checkHealth()`(117)，失败置 `status='error'` 并中止；成功 `fetchItems()`(125) 后做「已完成后写入优先」合并 |
| 新增 | 178-182 | `createItem(input, idempotencyKey)`(179) |
| 编辑 | 211-222 | 校验 `current.revision` 后 `patchItem(itemId, revision, changes)`(219) |
| 详情 | 262 | `isApiMode() ? fetchItem(...) : getItemById(...)` |
| 上传 / 原图 / 确认 | 297/325/346 | 非 api 模式**直接拒绝**并返回提示 |

`src/stores/extraction.ts`、`src/stores/export.ts` **内部没有 `isApiMode()` 判断**，仅在 api 模式经 UI 守卫调用（见第 6 节风险 2）。

`services/api/*.ts` 统一调用 `services/http.ts` 的 `httpGet/httpPost/httpPatch/httpUpload/httpDownload(WithMetadata)`：
- `api/items.ts`（health/列表/创建/详情/PATCH）
- `api/evidence.ts`（上传 / 原图下载）
- `api/confirm.ts`（确认）
- `api/extractions.ts`（创建 / 查询提取任务）
- `api/exports.ts`（创建 / 查询 / 下载导出）

`http.ts` 负责：基础路径 `/api/v1`、`credentials:'include'`、`{data,requestId}` 信封解包（73-84）、错误码转换（32-114）、`Idempotency-Key` 注入（159-161）。

**开发期用户识别**：后端 `backend/app/api/deps.py:23-35` 在配置了 `dev_user_id`（默认 `user_dev`，`config.py:29/101-104`）时注入固定测试用户，**前端无需登录即可联调**；生产需会话 cookie。

---

## 4. 需要修改的文件

> 说明：由于前端 API 接入已实现，下列修改以「隔离加固 / 类型安全 / 测试」为主，不重构已有架构。

### 4.1 前端（建议）

| 文件 | 变更 | 理由 |
|---|---|---|
| `src/stores/extraction.ts` | 增加 `isApiMode()` 守卫（`startExtraction`/`resumeJob` 入口） | 落实「两种模式必须明确隔离」，避免非 UI 入口在 local 模式发请求 |
| `src/stores/export.ts` | 同上（`startExport`/`download` 入口） | 同上 |
| `env.d.ts` | 声明 `interface ImportMetaEnv { readonly VITE_DATA_MODE?: 'local'\|'api' }` | `data-mode.ts:13` 目前依赖类型断言，缺编译期约束 |

### 4.2 后端（建议，非阻塞）

| 文件 | 变更 | 理由 |
|---|---|---|
| `backend/app/api/routers/exports.py:76` | `Content-Disposition` 补充 `filename*=UTF-8''...` | 当前文件名为纯 ASCII（`aftercare-{id}-r{n}.zip`），无实际影响；补充后对未来本地化文件名更稳 |

### 4.3 新增（联调测试）

| 文件 | 说明 |
|---|---|
| `backend/tests/test_frontend_contract_e2e.py` | 用后端测试底座 `ASGIClient` **驱动真实 FastAPI 应用**，复现前端真实请求序列（health→list→create→patch→upload→extraction→poll→confirm→export→download），校验响应可被前端解析（字段/信封/错误码/幂等） |
| `aftercare-assistant/frontend/scripts/integration-live-check.mjs` | 供**用户真实环境**执行的前端联调脚本：真实 `fetch` 连 `http://127.0.0.1:8000`，覆盖 API 模式启动、创建、版本冲突、上传失败、AI 失败、导出失败、网络异常 |

> 明确：`integration-live-check.mjs` 不使用 mock；在无后端时应失败并如实报告，不得伪造成功。

---

## 5. 前后端字段差异

逐项核对结论：**未发现破坏性差异**。下表为逐字段对照。

### 5.1 Item（`backend/app/schemas/item.py:51` ↔ `frontend/src/types/api.ts:52`）

| 契约字段 | 后端 `ItemOut` | 前端 `ItemDTO` | 一致 |
|---|---|---|---|
| id / name / model / category / merchant | str | string | ✓ |
| priceInCents | `int \| None` | `number \| null` | ✓ |
| purchaseDate | `str \| None`（ISO） | `string \| null` | ✓ |
| quote / duration | str | string | ✓ |
| deadline | `str \| None` | `string \| null` | ✓ |
| status / source / missing / icon / art | str | string | ✓ |
| files / events | list | 数组 | ✓ |
| revision | int（≥1） | number（≥1，前端强校验） | ✓ |
| createdAt / updatedAt | str（RFC3339 `Z`） | string | ✓ |

> 前端展示模型 `types/item.ts` 中 `revision?/createdAt?/updatedAt?/mimeType?/sizeBytes?/sha256?/uploadedAt?` 为**可选**，仅用于兼容 local 样本；API 模式后端始终返回，非差异。

### 5.2 关键枚举

| 项 | 后端 | 前端 | 一致 |
|---|---|---|---|
| category | `未分类/数码/家电/家居/其他`（`item.py:20`） | `CATEGORY_OPTIONS`（`types/item-form.ts:8`）完全相同 | ✓ |
| status | `pending/confirmed`（`domain.py:15-16`） | `ItemStatus`（`types/item.ts:3`） | ✓ |
| source | `manual/sample`（`domain.py:18-19`） | `ItemSource`（`types/item.ts:6`） | ✓ |
| icon | 默认 `package`（`domain.py:21`） | 枚举含 `package`（`types/item.ts:9`） | ✓ |
| art | 默认 `generic`（`domain.py:22`） | 枚举含 `generic`（`types/item.ts:12`） | ✓ |
| evidence.kind | `receipt/warranty/chat/screenshot`（`routers/files.py:25`） | `EvidenceKind`（`types/item.ts:15`） | ✓ |

### 5.3 请求体

| 接口 | 后端模型 | 前端构造 | 一致 |
|---|---|---|---|
| POST /items | `CreateItemRequest`（`item.py:79`） | `toCreateRequest`（`api/items.ts:158`）仅 7 字段，无 id/revision/status | ✓ |
| PATCH /items/{id} | `PatchItemRequest{expectedRevision, changes}`，`exclude_unset`（`routers/items.py:92`） | `toPatchRequest`（`api/items.ts:170`） | ✓ |
| POST .../files | multipart：`file`、`kind`、`expectedRevision`（字符串，`routers/files.py:33-35`） | `FormData`：`file`/`kind`/`String(revision)`（`api/evidence.ts:42-45`） | ✓ |
| POST .../extractions | `{expectedRevision, fileIds[1..5]}`（`extraction.py:24`） | `{expectedRevision, fileIds}`（`api/extractions.ts:168`） | ✓ |
| POST .../confirm | `{expectedRevision, fields(9), extractionJobId, usedSuggestionFields}`（`confirm.py:43`） | `api/confirm.ts:46` 发送契约字段 | ✓ |
| POST .../exports | `{expectedRevision, format:'zip'}`（`export.py:13`） | `api/exports.ts:68` | ✓ |

### 5.4 校验规则

| 规则 | 后端 | 前端 | 一致 |
|---|---|---|---|
| 文本长度 | UTF-16 code unit，先 trim（`validators.py:20-35`）：name 1–60、model/merchant 0–60、quote 0–500、duration 0–120 | `trim().length`（JS 亦为 UTF-16）：`validate.ts:12-15` | ✓ |
| 金额 | 整数分 0–99,999,999，拒绝字符串/布尔/小数（`validators.py:40-47`） | BigInt 换算、最多两位小数、上限 99,999,999（`validate.ts:66-105`） | ✓ |
| 日期 | `YYYY-MM-DD` 真实存在、不晚于 Asia/Shanghai 今天（`validators.py:50-56`、`deps.py:69`） | `verificationDateError`/`validateAndNormalizeDate` 同规则（`verification.ts:10`、`validate.ts:112`、`format.ts:41`） | ✓ |
| revision | PATCH/上传/确认/导出校验 `expectedRevision`，不符 → 409 `REVISION_CONFLICT`（`items_service.py:95` 等） | 读取详情保存 revision → 提交（`stores/items.ts:212-221`） | ✓ |
| 确认后 revision | `= expected + 1`（`confirm_service.py:82`） | 前端强校验 `revision === expected+1`（`api/confirm.ts:58`） | ✓ |

### 5.5 响应信封与错误

| 项 | 后端 | 前端 | 一致 |
|---|---|---|---|
| 成功 | `{data, requestId}`（`response.py`、`common.py:14`） | `validateSuccessEnvelope`（`http.ts:73`） | ✓ |
| 失败 | `{error:{code,message,fieldErrors,details}, requestId}`（`exception_handlers.py:35`） | `validateErrorEnvelope`（`http.ts:86`） | ✓ |
| 默认 detail 泄露 | 无；`RequestValidationError` → 422 `VALIDATION_ERROR`（`exception_handlers.py:55`） | 只解析契约错误结构 | ✓ |
| 错误码 | `REVISION_CONFLICT`/`VALIDATION_ERROR`/`FILE_TOO_LARGE`/`UNSUPPORTED_FILE_TYPE`/`AI_UNAVAILABLE`/`EXPORT_EXPIRED`/`EXPORT_NOT_READY`/`JOB_IN_PROGRESS`/`IDEMPOTENCY_CONFLICT`/`REQUEST_IN_PROGRESS`/`ITEM_LIMIT_REACHED`（`core/errors.py`） | `ApiErrorCode`（`types/api.ts:115`）覆盖同名集合 | ✓ |

### 5.6 AI 候选结果

| 项 | 后端 | 前端 | 一致 |
|---|---|---|---|
| 结构 | `{fields:{9 字段}, warnings[]}`（`extraction.py:49-63`） | `ExtractionResult`（`types/extraction.ts:55`） | ✓ |
| 候选值类型 | name/merchant/quote/duration/date 为 string；priceInCents 为 int；model/category 恒为 `null`（`extraction_pipeline.py:123-133`） | `validateCandidateField` 按字段类型校验（`api/extractions.ts:49`） | ✓ |
| 有值必有依据 | value 非空且无 evidence → 置 null（`extraction_pipeline.py:134-139`） | value 非空必须 evidence 非空（`api/extractions.ts:61`） | ✓ |
| 引用归属 | evidence `fileId` 来自所选 file 的 id（`extraction_service.py:112-115`） | 要求 `fileId ∈ 请求 fileIds`（`api/extractions.ts:178`） | ✓ |
| AI 不覆盖 Item | 候选只写 job，不写 Item（`extraction_service.py`） | 采用需用户显式点击（`useVerifyForm.ts:175`） | ✓ |

### 5.7 导出

| 项 | 后端 | 前端 | 一致 |
|---|---|---|---|
| 下载类型 | `application/zip`（`routers/exports.py:80`） | 校验 `content-type === application/zip`（`api/exports.ts:121`） | ✓ |
| ZIP 魔数 | 真实 ZIP | 校验 `PK\x03\x04/05\x06/07\x08`（`api/exports.ts:132`） | ✓ |
| 文件名 | `aftercare-{itemId}-r{revision}.zip`（ASCII，`export_service.py:150`） | 解析 `Content-Disposition`，ASCII 回退名（`api/exports.ts:87-113`） | ✓ |
| 过期 | 24h，过期 → 410 `EXPORT_EXPIRED`（`export_service.py:154`） | 映射 `EXPORT_EXPIRED`（`http.ts:37`） | ✓ |

---

## 6. 模式隔离与风险点（逐条）

| # | 结论 | 证据 |
|---|---|---|
| 1 | api 模式**不写** localStorage | 写入口 `items-storage.ts:224` 仅被 local 分支 `stores/items.ts:184/224` 调用 |
| 2 | **无**「API 失败回退 local」 | `initialize` 失败置 `error`+`status='error'`（`stores/items.ts:119/141`），不调 `initializeItems` |
| 3 | **无**「保存失败显示成功」 | 仅 `result.ok` 才 `setSaved`（`ItemsWorkspace.vue:285/325`） |
| 4 | **无**混合数据 | `dataMode` 模块加载期常量，两分支互斥（`config/data-mode.ts:13`、`stores/items.ts:116/149`） |
| 5 | 防重复提交 | UI disabled + store 守卫双重：`stores/items.ts:169/202/300/349`、`stores/export.ts:129/228` |
| 6 | 409 保留草稿不自动覆盖 | `ItemsWorkspace.vue:92-104`（仅 reload + 提示）、`VerifyDialog.vue:384-407`（不 reset 草稿） |

**发现的风险点**：

1. **`extraction.ts` / `export.ts` 缺 `isApiMode()` 守卫**（第 4.1 节，建议加固）。当前隔离依赖 `VerifyDialog.vue:66-69`、`ExportDialog.vue:35-38` 的 UI 条件。
2. **`env.d.ts` 未声明 `VITE_DATA_MODE`**（第 4.1 节）。
3. **401 无集中处理分支**：`http.ts:35` 映射为 `UNAUTHENTICATED`，但仅有消息展示，无「会话失效 → 重新引导」。
4. **弹层逻辑重复**：`ItemFormDialog.vue:81-144`、`VerifyDialog.vue:137-234` 内联了与 `useDialogLayer.ts` 等价的焦点/inert 逻辑（非功能缺陷）。

---

## 7. 联调环境与验证方式

### 7.1 期望运行方式（用户真实环境）

| 步骤 | 命令 |
|---|---|
| 后端 | 在 `aftercare-assistant/backend` 目录：`uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000`（先在项目根执行 `pip install -e ../..` 安装 `buycare`） |
| 前端 | 在 `frontend` 目录：`npm install`，`npm run dev` |
| API 模式 | `frontend/.env.local` 写入 `VITE_DATA_MODE=api`，重启 dev |
| 代理 | `vite.config.ts:18-25` 已把 `/api` 代理到 `http://127.0.0.1:8000` |

### 7.2 当前执行环境限制（重要）

本轮执行环境为隔离沙箱，存在两项硬限制，导致无法在沙箱内完成「浏览器 + 真实 HTTP」联调：

1. **未安装 Node.js / npm**（`node`/`npm` NOT FOUND，`frontend/node_modules` 缺失）→ 无法运行 `npm run lint` / `build` / `check:*`。
2. **禁用 loopback socket 收发**（实测 TCP `connect('127.0.0.1')` 返回 `OSError 10051 WSAENETUNREACH`）→ 无法启动 uvicorn 并从前端真实 `fetch` 访问。

因此本轮真实联调采用**等价验证**：

- 后端侧：新增 `backend/tests/test_frontend_contract_e2e.py`，用 `backend/tests/support.py` 的 `ASGIClient` **同线程驱动真实 FastAPI 应用**（真实路由、中间件、异常处理器、SQLite、业务逻辑），按前端真实请求格式（路径、方法、headers、JSON/ multipart body、幂等键、revision）复现完整链路并断言响应。**这不是 mock**。
- 前端侧：产出 `scripts/integration-live-check.mjs`，供用户在**真实环境**一键联调；脚本不 mock，后端不可用时如实失败。

> 需要在用户环境执行、沙箱无法覆盖的项：`npm run lint`、`npm run build`（vue-tsc 类型检查）、`npm run check:*`、浏览器端到端流程。
---

## 8. 本轮联调执行结果（2026-10-13）

> 本节记录第 4 节所列修改的**实际落地情况**与验证结果。

### 8.1 已完成的修改

| 文件 | 变更 | 状态 |
|---|---|---|
| `frontend/src/stores/extraction.ts` | `startExtraction` / `resumeJob` 增加 `isApiMode()` 守卫（非 api 模式返回 `WRITE_ERROR`，不发请求） | ✅ 已完成 |
| `frontend/src/stores/export.ts` | `startExport` / `resumeJob` / `download` 增加 `isApiMode()` 守卫 | ✅ 已完成 |
| `frontend/env.d.ts` | 声明 `interface ImportMetaEnv { readonly VITE_DATA_MODE?: 'local' \| 'api' }` | ✅ 已完成 |
| `frontend/scripts/integration-live-check.mjs` | 新增真实 HTTP 联调脚本（不改写 fetch 逻辑，仅前缀真实后端地址） | ✅ 已完成 |
| `frontend/package.json` | 新增 `check:live` 脚本 | ✅ 已完成 |
| `backend/tests/test_frontend_contract_e2e.py` | 新增前后端契约联调测试（10 用例） | ✅ 已完成 |

### 8.2 已验证（沙箱内可执行）

- 新增 `backend/tests/test_frontend_contract_e2e.py`：**10 passed**。
  用真实 FastAPI 应用复现前端完整链路，并以**与前端相同的校验规则**断言响应：
  - P0：health / 列表 / 创建（幂等重放）/ 详情 / PATCH 成功 / 409 版本冲突；
  - P1：上传（含伪造图片 415）/ 原图内容 / 提取任务创建与轮询 / AI 失败隔离 / 人工确认（revision=expected+1）；
  - P2：导出创建与轮询 / ZIP 下载（`application/zip` + `PK`）/ 导出 409；
  - 错误信封（400/404/422 fieldErrors）、401 `UNAUTHENTICATED`、503 `AI_UNAVAILABLE`。
- 后端全量：`pytest backend/tests` → **50 passed**（原 40 + 新增 10）。
- 原有 CLI 套件：`pytest tests` → **138 passed**（无回归）。

### 8.3 待用户环境执行（沙箱无法覆盖）

| 项 | 命令 | 说明 |
|---|---|---|
| 前端静态检查 | `npm ci && npm run lint && npm run build` | 沙箱无 Node.js/npm |
| 前端既有检查 | `npm run check:api && npm run check:extraction && npm run check:export` | 同上 |
| 真实 HTTP 联调 | 启动后端后 `npm run check:live` | loopback 被禁，需真实环境 |
| 浏览器端到端 | `npm run dev`（`VITE_DATA_MODE=api`）走完整 UI 流程 | 需浏览器 |

### 8.4 剩余风险

1. 前端 `lint` / `type-check` 未在沙箱执行，`env.d.ts` 与 store 改动的编译期正确性需用户环境确认。
2. `401` 无集中登录引导（`docs/integration_issues.md` ISSUE-004）；开发期由 `dev_user_id` 规避。
3. 导出 `Content-Disposition` 仅 ASCII 文件名（ISSUE-005，可选优化，功能不受影响）。
4. `integration-live-check.mjs` 依赖后端以默认配置（`extraction_provider=fake`）启动提取才能得到 `succeeded`；若后端未配置 fake，脚本会在「提取未成功」处输出告警并转手动确认，不会伪造成功。