# 前后端联调问题记录（integration_issues.md）

记录本轮「售后有据」前后端真实联调中发现的接口/字段/后端问题与处理结论。
格式：问题 / 影响 / 建议 / 是否需要修改后端。

## 结论速览

- 前后端契约逐项核对**一致**，未发现破坏性差异（请求体、响应信封、错误码、字段命名、时间戳格式均对齐）。
- 前端 API 接入层此前已实现但从未真实联调；本轮完成等价真实联调并锁定契约。
- 本轮对前端做了 2 处隔离加固，均不需改后端。

## 问题清单

### ISSUE-001 沙箱无法运行前端构建与浏览器联调（环境限制，非代码缺陷）
- 问题：当前沙箱未安装 Node.js/npm（`node`/`npm` 不存在，`frontend/node_modules` 缺失），
  且禁用了 loopback socket 收发（`connect('127.0.0.1')` → `WSAENETUNREACH`），
  无法启动 uvicorn 供浏览器/Node 真实 `fetch`。
- 影响：前端 `npm run lint`、`npm run build`、`npm run check:*` 未能在沙箱内执行；
  前端请求的最终验证改由等价方式完成（见下）。
- 建议：在真实开发机执行 `npm ci`，然后
  `npm run lint && npm run build && npm run check:api && npm run check:extraction && npm run check:export`；
  启动后端后执行 `npm run check:live`（新增）做真实 HTTP 闭环。
- 是否需要修改后端：否。

### ISSUE-002 提取/导出 store 内部缺少 api 模式守卫（已在本轮修复）
- 问题：`src/stores/extraction.ts`、`src/stores/export.ts` 内部无 `isApiMode()` 守卫，
  隔离此前依赖 `VerifyDialog.vue` / `ExportDialog.vue` 的 `canUseExtraction` / `canCreate` UI 条件。
- 影响：理论上若出现其他调用方在 local 模式下触发，会向 `/api/v1` 发出请求，
  破坏「local 模式不访问后端」的模式隔离。
- 建议：已在 `startExtraction` / `resumeJob`（extraction）与
  `startExport` / `resumeJob` / `download`（export）入口增加守卫，
  非 api 模式直接返回 `WRITE_ERROR`，不发起请求。
- 是否需要修改后端：否。

### ISSUE-003 `env.d.ts` 未声明 `VITE_DATA_MODE`（已在本轮修复）
- 问题：`src/config/data-mode.ts:13` 通过类型断言读取 `import.meta.env.VITE_DATA_MODE`，
  `env.d.ts` 未声明 `ImportMetaEnv`。
- 影响：`vue-tsc` 类型检查缺少环境变量类型提示。
- 建议：已在 `env.d.ts` 补充 `interface ImportMetaEnv { readonly VITE_DATA_MODE?: 'local' | 'api' }`。
- 是否需要修改后端：否。

### ISSUE-004 401 UNAUTHENTICATED 缺少集中处理分支
- 问题：`src/services/http.ts` 已将 401 映射为 `UNAUTHENTICATED` 并带上 `message`，
  但页面/store 无集中登录跳转逻辑，仅按普通错误消息展示。
- 影响：开发期后端通过 `dev_user_id`（默认 `user_dev`）注入固定测试用户，无实际阻塞；
  接入真实会话后，会话过期只会提示错误，不会引导重新登录。
- 建议：后续在 store/http 层增加 401 集中处理（如提示并跳转登录）。
- 是否需要修改后端：否（后端已返回标准 401 + `UNAUTHENTICATED` 信封）。

### ISSUE-005 导出 `Content-Disposition` 仅含 ASCII 文件名
- 问题：`backend/app/api/routers/exports.py:76` 使用 `filename="{filename}"`，未附加
  RFC 5987 的 `filename*=UTF-8''...`。
- 影响：中文文件名在部分客户端可能丢失；前端已按「UTF-8 优先 → 普通 filename → 固定名
  `售后有据-证据包.zip`」多级回退，功能不受影响。
- 建议：可选补 `filename*=UTF-8''{urlencoded}`，提升中文名兼容性。
- 是否需要修改后端：可选优化（非必需）。

### ISSUE-006 弹层逻辑存在重复实现（非功能缺陷）
- 问题：`ItemFormDialog.vue` / `VerifyDialog.vue` 内联了与 `useDialogLayer.ts` 等价的焦点/关闭逻辑。
- 影响：无功能缺陷，仅维护成本略高。
- 建议：后续统一到 `useDialogLayer`（本轮未改，避免大规模重构）。
- 是否需要修改后端：否。

## 契约一致性核对（无差异项，仅记录）

已逐项核对且**一致**，无需修改：

- 请求体字段与别名：create/patch/upload/extraction/confirm/export 全部 camelCase 对齐。
- 响应信封：成功 `{data, requestId}`、失败 `{error:{code,message,fieldErrors,details}, requestId}`。
- 错误码集合：`REVISION_CONFLICT / VALIDATION_ERROR / FILE_TOO_LARGE / UNSUPPORTED_FILE_TYPE /
  RATE_LIMITED / IDEMPOTENCY_CONFLICT / REQUEST_IN_PROGRESS / JOB_IN_PROGRESS /
  ITEM_LIMIT_REACHED / AI_UNAVAILABLE / EXPORT_NOT_READY / EXPORT_EXPIRED /
  UNAUTHENTICATED / NOT_FOUND / BAD_REQUEST / INTERNAL_ERROR`。
- Item 字段（含 `id/revision/files/events/deadline/createdAt/updatedAt`）与前端 `validateItemDTO` 要求一致。
- 金额：整数分；未知为 `null`。
- 时间戳：后端 `to_rfc3339_z` 统一输出 UTC `Z`，满足前端导出校验要求的严格 `Z` 后缀。
- AI 候选：`value` 与 `evidence` 一一对应（null ⟺ 空数组）；`model/category` 可为 `null`。
- 确认：成功 `revision = expectedRevision + 1`、`status=confirmed`。
- 导出：成功任务带 `expiresAt`（UTC `Z`），非成功为 `null`；内容 `application/zip` + `PK` 头。

以上一致性由 `backend/tests/test_frontend_contract_e2e.py`（10 个用例）在真实 FastAPI 应用上锁定。