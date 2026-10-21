# FE-007 证据 ZIP 导出前端流程 — 交付说明

状态：前端代码审查及接口替身验收通过，真实接口未联调。

## 范围与接口

详情「导出材料」→ 查看范围 → 创建任务 → 查询状态 → 下载服务端 ZIP。接口契约沿用 `api-contract-v1.md` 和 `openapi-v1.json`，未修改后端或契约。

| 接口 | 用途 |
|---|---|
| POST `/api/v1/items/{itemId}/exports` | `Idempotency-Key` 请求头，JSON `{ expectedRevision, format: "zip" }` |
| GET `/api/v1/exports/{jobId}` | 查询任务及固定的 `itemRevision`、`expiresAt` |
| GET `/api/v1/exports/{jobId}/content` | 带凭证下载二进制 ZIP，读取 Content-Disposition 建议文件名 |

开发配置继续使用 `VITE_DATA_MODE=local|api`，默认 local；切换后重启开发服务。`/api` 由 Vite 代理至 `http://127.0.0.1:8000`。API 模式不回退到本地假数据。本地模式只能查看说明，创建导出禁用。

## 文件职责与依赖

`ExportDialog → export store → exports API → HTTP`。已保存物品仍只从 items store 读取；导出 store 仅保存任务与请求状态。

| 文件（均相对项目根目录） | 职责 |
|---|---|
| `frontend/src/types/export.ts` | 导出请求、任务、下载结果类型 |
| `frontend/src/services/api/exports.ts` | 契约校验、归属校验、创建/查询/下载、ZIP 标识和文件名处理 |
| `frontend/src/services/http.ts` | 通用带凭证请求、错误转换、二进制及响应头读取；保留原图 Blob 接口兼容性 |
| `frontend/src/stores/export.ts` | 创建幂等操作、任务状态、下载取消及过期响应隔离 |
| `frontend/src/composables/useTaskPolling.ts` | 提取和导出共用的 GET 轮询、可见性、超时提示与取消管理 |
| `frontend/src/stores/extraction.ts` | 改为复用共用轮询，保留原业务接口 |
| `frontend/src/components/export/ExportDialog.vue` | 导出范围、状态、冲突/过期恢复；复用 useDialogLayer |
| `frontend/src/utils/browser-download.ts` | 浏览器下载触发，每个 object URL 独立延迟释放、卸载清理 |
| `frontend/src/components/items/ItemDetail.vue` | 导出入口 |
| `frontend/src/views/ItemsWorkspace.vue` | 固定操作物品、弹窗与路由协调、切换物品隔离旧任务 |
| `frontend/src/layouts/AppLayout.vue` | 删除已实现导出的「即将推出」文案 |

## 行为约定

- 一次创建冻结 key、itemId、expectedRevision、format；网络结果不确定时重试复用原操作，不能偷偷换版本。活动任务只查询，不重复 POST。
- `JOB_IN_PROGRESS` 使用服务端返回的 jobId 查询。任务归属不一致的响应被拒绝。
- GET 串行轮询，间隔 2 秒；关闭、隐藏、卸载、终态时停止。请求错误暂停，用户可重试。超过 120 秒只提示等待，不伪造失败状态。
- `REVISION_CONFLICT` 提供实际获取最新详情的入口；获取后仍需用户再次点击创建。
- 失败或下载过期后可以明确重新导出：先获取最新物品版本，再创建新任务。任务包仍以创建时版本为准，不随之后编辑变化。
- 只显示与当前任务版本匹配的凭证数量；恢复到其他版本任务时提示「凭证数量以该版本快照为准」。无凭证明确显示「未附原始凭证」。
- 下载要求 `application/zip` 并检查 ZIP 文件标识，拒绝 200 JSON/HTML、空内容与明显错误二进制。前端不解压验证整个 ZIP；真实包完整性由后端保证。
- 读取 UTF-8 `filename*` / 普通 `filename`，净化路径和控制字符；无有效文件名时回退为「售后有据-证据包.zip」。
- 每个下载 URL 有独立清理定时器，避免旧定时器释放新文件 URL。取消/切换任务后的旧下载响应不会触发文件保存或改写当前状态。
- 下载完成仅显示「已发起下载」，不宣称知道用户磁盘是否成功保存。
- 桌面居中弹窗、手机全屏，复用焦点限制、背景 inert、滚动锁与焦点恢复。尊重 reduced-motion。创建/下载中禁止重复提交。
- 任务只保存在当前前端会话；刷新后的导出任务恢复未在本轮实现。

## 实际检查

| 命令 | 结果 |
|---|---|
| `npm run lint` | 通过 |
| `npm run build` | 通过，包含 TypeScript 检查 |
| `npm run check:api` | 93 passed |
| `npm run check:extraction` | 165 passed，包含共用轮询改动的回归 |
| `npm run check:export` | 189 passed：基础 71、API 边界 50、生命周期 58、下载 URL 10 |

测试导入真实业务模块，仅网络、时钟、DOM 等边界使用替身，没有复制业务实现。

## 浏览器实际验收

使用临时 API 替身与合成记录，未加入生产模拟开关，未接真实后端。

- 创建任务、queued/processing/succeeded 状态及下载有效期显示。
- 浏览器实际下载合成 ZIP，保留中文文件名；检查该测试包可解压，含 report.html、manifest.json 和合成凭证图片。
- 200 JSON 响应被拒绝，不保存为 ZIP。
- 下载 410 后禁用旧下载，并通过「重新导出」重新生成。
- 从物品 A 切换到 B 后没有 A 的任务/下载入口；B 的无凭证说明正确。
- 创建 409 后获取最新资料，显示新版本并等待再次创建；再次创建成功进入任务流程。
- 320/390px 无横向溢出，手机操作可达；Shift+Tab 限制在弹窗，背景 inert，关闭恢复导出按钮焦点。
- local 模式创建按钮禁用，展示需要服务端的说明。
- 本次 API 替身页面未记录浏览器控制台 error。

上述结果不等同真实上传、AI 识别或真实后端证据包生成通过。HTML 错误、异常文件名、幂等重试、迟到响应、隐藏/关闭停止轮询等边界由脚本覆盖，未逐项重复浏览器操作。

## 后端联调事项

1. 实现上述三条接口及既有错误信封；创建/查询保留真实版本、任务归属和 UTC 时间字段。
2. 确认幂等重放和 JOB_IN_PROGRESS 行为；核对版本冲突、未完成 409、过期 410、权限/限流场景。
3. 下载响应为 `application/zip`；建议提供 Content-Disposition UTF-8 文件名。当前同源代理可读响应头，未来跨域部署需配置凭证 CORS，并暴露 Content-Disposition。
4. 核对真实 ZIP 的报告、时间线、文件清单及原始凭证来自同一创建版本；空凭证档案不得伪造文件。
5. 联调完整链路：新增物品 → 上传 → 提取 → 人工核对 → 导出 → 下载；浏览器刷新/慢网/重复点击和手机再验收。

本轮未实现前端 ZIP/PDF 生成、提醒、登录；未 commit/push/merge，历史根目录 package-lock.json 未处理。
