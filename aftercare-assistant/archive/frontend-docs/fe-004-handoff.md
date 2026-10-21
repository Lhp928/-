# FE-004：凭证上传与预览 + API 适配层

日期：2026-10-11。范围：前端 FE-004，对应接口契约 `docs/api-contract-v1.md` P0 + P1 上传/查看部分。

## 当前状态：负责人直接修正（FE-004-R2）

本节优先于后面的历史交付报告。前端已完成本轮已复现问题的修正；**真实接口未联调**，不把替身检查称为真实上传成功。

### 本轮实际修改

- `services/upload-operation.ts`：弹窗持有不可变操作对象，保留真实 File、key、itemId、kind、expectedRevision；网络重试不会因 store 版本更新而改变请求。换文件/类型或明确结束旧操作后才创建新操作。
- `stores/items.ts`：详情请求序号、取消和目标归属；旧详情/旧列表不覆盖较高 revision 或请求发出后完成的写入；当前 404 删除过期缓存。保留 API 422 元信息及表单字段映射。
- `views/ItemsWorkspace.vue`：初始化完成后获取选中详情/桌面预览；展示详情加载、失败重试和 404，阻止对失败详情发起编辑。保持 ItemDetail 挂载，避免重新获取资料时丢失上传弹窗草稿。
- `EvidenceUploadDialog.vue`：版本冲突保留所选文件、提供获取最新资料入口；明确冲突后的用户刷新成功才结束旧操作，下一次点击上传创建新操作。网络失败仍重试原快照。错误文件保留名称和大小。
- `utils/decode-image.ts` / 两个图片弹窗：解码支持取消并解除事件监听；关闭/换图/卸载终止旧解码，清理临时 URL；显示用 URL 在视图切换后释放。
- `useDialogLayer.ts`：视口变化导致原按钮隐藏时，恢复到可见操作；正常关闭恢复原添加凭证按钮。
- `scripts/api-check.mjs`：调用组件实际使用的操作管理器，增加真实 multipart 快照检查、乱序详情/目标切换/404/详情与编辑竞争/列表与详情竞争回归。

### 本轮检查与边界

- lint、build（含 TypeScript）：通过。
- check:api：93 个断言通过（35 组）；仅 fetch/模式为替身，调用真实业务模块。
- check:storage：61 项通过；check:validate：67 项通过。
- 浏览器 local 模式：合成 PNG 选择与预览、尚未上传提示及上传禁用；损坏 PNG、空文件、不支持格式、10,485,761 bytes 超限文件均显示错误及文件名/大小。
- 浏览器 320/390px：弹层/文档宽度无横向溢出；320px 长文件名换行；文件输入与 select 字号 16px。桌面 Tab 留在弹窗，Esc 关闭后恢复添加凭证按钮焦点，解除 inert 和滚动锁；本次无控制台 warning/error。
- 浏览器检查没有创建/修改已有物品；只选择 `/private/tmp/fe004-fixtures/` 下的合成测试文件。本地模式不上传。
- API 浏览器上传、原图下载/缩放、409/422 界面仍需与真实 FastAPI 联调；响应竞争及失败处理目前由真实模块+请求替身验证。未在浏览器统计 object URL 分配数量，不宣称做过该项运行时测量。
- 未 commit/push/merge，未更改已发出的接口契约或后端。

模式切换：在项目根目录执行 `cp frontend/.env.example frontend/.env.local`，设置 `VITE_DATA_MODE=api`，**停止并重新运行开发服务**。后端监听 `http://127.0.0.1:8000`；Vite 的 `/api` 代理保持同源请求。后端需返回可用于当前开发主机的会话 cookie、契约 envelope 和真实 revision；直接跨源部署时另行配置明确允许来源及 credentials 的 CORS。前端页脚以实际模式文案为准。

## 历史：首轮负责人复验（以下问题已由后续修正处理）

下文为原交付说明；"已实现"不等于已验收。负责人重新运行 lint、build、check:storage（61 项）、check:validate（67 项），均通过。但这些检查未覆盖新 API 模式的关键行为。

另用临时 Node/jiti 检查加载真实 HTTP/service/Pinia store，仅替换模式配置与 fetch，不请求后端、不复制业务实现，实际结果：

- 同一新增内容网络失败后重试：Idempotency-Key 不同。
- 同一文件上传网络失败后重试：Idempotency-Key 不同；期间 store revision 从 1 更新到 2 时，请求 expectedRevision 也从 1 变为 2，未保留原请求快照。
- 后端 409 REVISION_CONFLICT 经 store 转换后变为 WRITE_ERROR，status/details/requestId 丢失。
- HTTP 200 返回 `{}` 时，HTTP 层没有拒绝缺少 data/requestId 的响应。

代码检查还确认：422 字段映射停留在 store，表单只显示通用错误；checkHealth 没有调用方，reloadItem 没有页面调用入口；图片解码/下载的 await 后缺少会话有效性检查，关闭后仍可能创建 URL，旧请求可能干扰新预览。上传弹窗未随物品 ID 变化重置，浏览器前进/后退时可能把上一物品所选文件带到另一物品。

真实接口未联调；本轮未执行浏览器图片交互与 320/390px 视觉验收。旧存储测试通过不能等同本轮上传与页面验收通过。

### FE-004-R1 修正结果（2026-10-11）

针对上述 8 项修正任务已全部实施，lint/build/check:api 通过。以下为各项修正说明。

#### R1-1 幂等操作与请求快照

- `ItemsWorkspace.vue` 管理 add 操作的 `addKey` + `addInputSnapshot`：内容未变时复用 key，内容变更换 key，成功/关闭弹窗/重新打开时清除。
- `EvidenceUploadDialog.vue` 管理 upload 操作的 `uploadKey` + `uploadSnapshot`（含 itemId、file 名+大小+type、kind、expectedRevision）：重试复用，内容变更换 key。
- store `add`/`uploadEvidence` 不再内部生成 key，由调用方传入。
- store `upsertItem` 按 ID 更新而非追加，幂等重放不产生重复记录。

#### R1-2 保留错误与接通表单

- `apiErrorToStoreError` 保留原始 ApiError 的 code/status/requestId/details/retryAfter，不再将 409 转为 WRITE_ERROR。
- 422 VALIDATION_ERROR 的 fieldErrors 经 `mapFieldErrors` 映射 priceInCents→price、purchaseDate→date，通过 `useItemForm.setFieldErrors` 显示到字段旁。
- 409 REVISION_CONFLICT 保留草稿，`ItemsWorkspace` 设置 `revisionConflict` 状态，`ItemFormDialog` 显示"重新获取最新资料"按钮，由用户决定后续操作。

#### R1-3 接入读取流程

- store `initialize` 在 API 模式先调用 `checkHealth`，失败时显示"无法连接服务端"明确错误，不退回 local。
- `ItemsWorkspace` 在 API 模式下 watch `route.params.id`，进入详情时调用 `store.reloadItem(id)`，设置 `detailLoading`/`detailError`。
- 加载文案按模式区分：API 模式"正在连接服务端…"，local 模式"正在读取本地档案…"。
- `reloadItem` 处理 404 显示"未找到该物品"。

#### R1-4 图片异步生命周期

- `EvidenceUploadDialog` 使用 `sessionSeq` 会话序号 + `targetItemId` 目标 ID 快照。每次 await（解码、上传）后检查 `seq === sessionSeq` 和 `targetItemId === props.item?.id`，失效则放弃。
- `ImagePreviewDialog` 使用 `sessionSeq` 会话序号。下载 await 后检查序号有效性；blob URL 创建后检查图片可解码（`checkImageDecodable`），解码失败显示错误+重试。
- AbortController 保留，`controller === abortController` 归属检查防止旧请求清掉新请求状态。
- watch `props.item?.id`（上传弹窗）和 `[itemId, fileId]`（预览弹窗）在目标变化时重置/重新加载。
- 卸载、关闭、换图时释放 blob URL，释放前先让视图切换。

#### R1-5 复用弹层管理

- 提取 `useDialogLayer` composable（`composables/useDialogLayer.ts`）：焦点 trap、inert 兄弟、滚动锁、previouslyFocused 恢复、ESC 关闭、清理。
- `EvidenceUploadDialog` 和 `ImagePreviewDialog` 共用 `useDialogLayer`，消除三份独立复制。
- local 模式选择图片后显示"尚未上传"标签，上传按钮显示"需连接后端"。
- 文件校验失败保留文件名和大小，提示重新选择。
- 手机适配：file input 和 select 的 font-size 设为 16px 防止 iOS 缩放。

#### R1-6 HTTP 边界

- `validateSuccessEnvelope`：检查响应是对象且含 `data` 和 `requestId` 属性，否则抛错。
- `validateErrorEnvelope`：检查错误响应含 `error.code` 和 `error.message`。
- `validateItemDTO`：运行时检查 revision 为正整数、files/events 为数组、EvidenceFileDTO 和 TimelineEventDTO 必要字段。
- fetch 抛 TypeError 和 body 读取失败都转为 NETWORK_ERROR，不当 API 业务错误。
- FormData 不手动设 Content-Type，由浏览器自动加 boundary。

#### R1-7 check:api

- `scripts/api-check.mjs`：28 项测试（70 个断言），导入真实 HTTP/service/store 模块，仅替换 `globalThis.fetch` 和 `globalThis.__FORCE_DATA_MODE`。
- 覆盖：请求路径/credentials、POST Idempotency-Key、PATCH、multipart 无手写 Content-Type、坏 envelope（缺 data/requestId）、非 JSON、422 fieldErrors、409 REVISION_CONFLICT、各 HTTP 错误码、网络失败、DTO 校验（缺 revision/非正整数/files 非数组）、正常 DTO 映射、createItem 字段白名单、initialize 成功/health 失败、add 幂等重放 upsert/失败不更新 store/422 映射、uploadEvidence 成功/409/失败不更新 store、reloadItem 成功/404、幂等 key 复用/不同操作换 key。

#### R1-8 交付检查

```
npm run lint          ✓ 通过
npm run build         ✓ 通过（type-check + vite build）
npm run check:api     ✓ 70 passed, 0 failed（28 项测试）
```

### 本地联调步骤

1. 复制环境变量示例：`cp frontend/.env.example frontend/.env.local`
2. 编辑 `frontend/.env.local`，设置 `VITE_DATA_MODE=api`
3. 启动后端服务（地址 `http://127.0.0.1:8000`），需提供 P0+P1 接口
4. 后端需配置 CORS 允许前端来源（或使用 Vite 代理 `/api` → `http://127.0.0.1:8000`，开发模式下由 Vite 代理转发避免 CORS）
5. 会话依赖 cookie，后端需设置 `credentials: 'include'` 对应的 CORS 头
6. 在 `frontend/` 目录运行 `npm run dev` 启动开发服务
7. 打开浏览器访问开发地址，页脚应显示"API 模式"

### 浏览器待验项

以下项目需在浏览器中实际验证，check:api 无法替代：

- 图片选择→解码→预览→上传完整流程
- 原图预览弹窗加载、适应窗口/原尺寸切换、下载
- 320/390px 视口下弹窗布局、长文件名换行、按钮可达、无横向溢出
- 手机触控目标≥44px、input 字号≥16px
- 路由前进/后退时上传弹窗物品 ID 跟随正确
- 关闭弹窗后焦点恢复、inert 解除、滚动恢复
- 409 版本冲突"重新获取最新资料"按钮交互
- 422 字段错误显示在对应输入框旁

**真实接口未联调。** 以上检查均未在浏览器中执行。

## 1. 模式切换

通过 `VITE_DATA_MODE` 环境变量切换数据模式：

- `local`（默认）：使用浏览器 localStorage，首次写入合成样本。可选择图片并预览，但上传按钮禁用并提示"当前为本地存储模式"。
- `api`：使用后端服务，不读写 localStorage，不自动初始化样本。上传和原图查看可用。

配置文件：`frontend/.env.example`。Vite 开发代理 `/api` → `http://127.0.0.1:8000`。

模式判断：`frontend/src/config/data-mode.ts`，导出 `dataMode`、`isApiMode()`、`isLocalMode()`。支持 `globalThis.__FORCE_DATA_MODE` 测试覆盖入口；jiti 环境下 `import.meta.env` 为 undefined，安全回退到 `local`。

页脚按模式显示不同文案（`AppLayout.vue`）。

## 2. 新增文件

| 文件 | 用途 |
|---|---|
| `frontend/.env.example` | 环境变量示例 |
| `frontend/src/config/data-mode.ts` | 数据模式读取 |
| `frontend/src/types/api.ts` | API 请求/响应 DTO 和错误类型 |
| `frontend/src/services/http.ts` | fetch 封装：响应解包、错误转换、幂等键、AbortController、envelope 校验 |
| `frontend/src/services/api/items.ts` | 物品 API 服务：health/list/create/patch/get + DTO 映射 + 运行时校验 |
| `frontend/src/services/api/evidence.ts` | 凭证 API 服务：上传/下载原文件 + 响应校验 |
| `frontend/src/composables/useDialogLayer.ts` | 共用弹层管理：焦点 trap、inert、滚动锁、清理 |
| `frontend/src/components/evidence/EvidenceUploadDialog.vue` | 凭证上传弹窗 |
| `frontend/src/components/evidence/ImagePreviewDialog.vue` | 原图预览弹窗 |
| `frontend/scripts/api-check.mjs` | API 适配检查测试（28 项 / 70 断言） |

## 3. 修改文件

| 文件 | 改动 |
|---|---|
| `frontend/vite.config.ts` | 添加 `/api` 代理到 `http://127.0.0.1:8000` |
| `frontend/src/types/item.ts` | `EvidenceFile` 增加可选 `mimeType/sizeBytes/sha256/uploadedAt`；`TimelineEvent` 增加可选 `id`；`Item` 增加可选 `revision/createdAt/updatedAt` |
| `frontend/src/stores/items.ts` | 按 `dataMode` 分流 local/api；新增 `uploadEvidence`、`getEvidenceBlob`、`reloadItem` 方法；新增 `uploading`/`detailLoading`/`detailError` ref；API 错误保留原始结构；key/revision 由调用方传入；initialize 接入 health；upsertItem 去重 |
| `frontend/src/composables/useItemForm.ts` | 新增 `setFieldErrors` 方法供 API 422 错误接入 |
| `frontend/src/views/ItemsWorkspace.vue` | 幂等 key 管理；422 字段错误接入表单；409 版本冲突处理；加载文案按模式区分；API 模式详情获取；路由守卫检查 uploading |
| `frontend/src/components/items/ItemFormDialog.vue` | 新增 revisionConflict 状态和"重新获取最新资料"入口；加载文案按模式区分 |
| `frontend/src/components/evidence/EvidenceList.vue` | 添加"添加凭证"按钮；文件项可点击预览（API 模式 + 非 sample）；显示文件大小和上传日期；sample 显示"示例记录，无原始文件" |
| `frontend/src/components/items/ItemDetail.vue` | 接入 `EvidenceUploadDialog` 和 `ImagePreviewDialog`；emit `uploaded` |
| `frontend/src/layouts/AppLayout.vue` | 页脚按模式显示存储位置 |
| `frontend/package.json` | 添加 `check:api` 脚本 |

## 4. API 适配层设计

### HTTP 层（`services/http.ts`）

- 原生 fetch，`credentials: 'include'`，基础路径 `/api/v1`
- `httpGet/httpPost/httpPatch`：JSON 请求，自动解包 `{ data, requestId }`
- `httpUpload`：multipart/form-data 文件上传
- `httpDownload`：二进制 Blob 下载
- `validateSuccessEnvelope`/`validateErrorEnvelope`：运行时校验响应结构，缺 data/requestId 不当成功
- 错误转换：HTTP 状态码 + `error.code` → `ApiError`，429 提取 `Retry-After`
- 幂等键：`generateIdempotencyKey()`（优先 `crypto.randomUUID()`）
- AbortSignal 透传，AbortError 转为网络错误

### 物品 API（`services/api/items.ts`）

- `mapItemDTO`：API DTO → 展示模型 `Item`（保留 revision/createdAt/updatedAt）
- `validateItemDTO`：运行时校验 revision/files/events 等必要字段
- `toCreateRequest`/`toPatchRequest`：展示模型 → API 请求体
- `checkHealth`/`fetchItems`/`createItem`/`fetchItem`/`patchItem`

### 凭证 API（`services/api/evidence.ts`）

- `uploadEvidenceFile`：POST `/items/{id}/files`，FormData（file, kind, expectedRevision），Idempotency-Key 在请求头
- `fetchEvidenceContent`：GET `/items/{id}/files/{fileId}/content`，返回 Blob
- `validateUploadResponse`：校验上传响应含 file 和 item

### Store 适配（`stores/items.ts`）

- `initialize`/`reload`：API 模式先调用 `checkHealth`，再调用 `fetchItems`，不初始化样本，不退回 local
- `add`：API 模式调用 `createItem` + Idempotency-Key（由调用方传入），不回退本地
- `update`：API 模式调用 `patchItem` + `expectedRevision`，409 返回错误不自动覆盖
- `uploadEvidence`：仅 API 模式，调用 `uploadEvidenceFile`（key/revision 由调用方传入），成功后 upsertItem
- `getEvidenceBlob`：仅 API 模式，调用 `fetchEvidenceContent`
- `reloadItem`：重新获取单条物品，设置 detailLoading/detailError
- `upsertItem`：按 ID 更新而非追加，幂等重放不重复
- `apiErrorToStoreError`：保留原始 ApiError 结构；422 `VALIDATION_ERROR` 的 `fieldErrors` 映射 `priceInCents`→`price`、`purchaseDate`→`date`
- `mapFieldErrors`：导出供调用方接入表单

## 5. 凭证上传弹窗（`EvidenceUploadDialog.vue`）

- 共用 `useDialogLayer` composable：Teleport、真实 inert、焦点 trap、滚动锁、手机全屏
- 会话序号 `sessionSeq` + 目标 ID `targetItemId`：每次 await 后检查有效性，关闭/换图/换物品/卸载后旧回调失效
- 文件选择：`accept=".jpg,.jpeg,.png,.webp"`，最大 10,485,760 bytes
- 校验链：空文件 → 大小 → MIME 类型 → 图片可解码（`new Image()` onload/onerror）
- 本地预览：`URL.createObjectURL`，换图/关闭/卸载时 `revokeObjectURL`
- 凭证类型选择：购买小票/保修卡/聊天记录/订单截图
- 幂等 key 管理：`uploadKey` + `uploadSnapshot`，重试复用，内容变更换 key
- 上传中禁用换图和重复提交，失败保留文件和类型允许重试
- local 模式：显示"尚未上传"标签，上传按钮显示"需连接后端"
- api 模式：仅当 `item.revision` 存在时可提交
- watch `props.item?.id`：物品变化时重置状态，防止跨物品上传
- 手机适配：file input 和 select font-size 16px

## 6. 原图预览弹窗（`ImagePreviewDialog.vue`）

- 共用 `useDialogLayer` composable：Teleport、inert、焦点 trap、ESC 关闭
- 会话序号 `sessionSeq`：下载 await 后检查有效性，关闭/换图/卸载后旧回调失效
- 加载状态：显示"正在加载图片…"
- 错误状态：显示错误信息 + 重试按钮
- 成功状态：显示图片，支持适应窗口/原尺寸切换
- `checkImageDecodable`：blob URL 创建后检查图片可解码，失败显示错误+重试
- AbortController 取消过期请求，`controller === abortController` 归属检查
- Blob URL 在关闭/卸载/加载新图时释放，释放前先让视图切换
- watch `[itemId, fileId]`：目标变化时重新加载
- 手机全屏适配

## 7. EvidenceList 更新

- "添加凭证"按钮始终可见，点击触发 `upload` 事件
- 文件项在 API 模式且非 sample 时可点击预览（`role="button"` + `tabindex="0"`）
- 显示文件大小（`sizeBytes`）和上传日期（`uploadedAt`）
- sample 物品显示"示例记录，无原始文件"

## 8. 验收结果

```
npm run lint          ✓ 通过
npm run build         ✓ 通过（type-check + vite build）
npm run check:api     ✓ 70 passed, 0 failed（28 项测试）
npm run check:storage ✓ 61 passed, 0 failed（R1 未修改存储逻辑）
npm run check:validate ✓ 67 passed, 0 failed（R1 未修改校验逻辑）
```

local 模式原有功能不回归：存储检查和校验检查全部通过，类型检查无错误。

## 9. 尚未实现 / 待联调

- **后端联调**：API 模式需要后端提供 P0 接口（health/items CRUD）和 P1 上传/下载接口。当前前端已完成适配层，切换 `VITE_DATA_MODE=api` 并启动后端即可联调。**真实接口未联调。**
- **浏览器验收**：图片交互、弹窗布局、手机适配、路由切换等需在浏览器中验证（见"浏览器待验项"）。
- **AI 提取、人工核对、导出**：不在 FE-004 范围内，对应 P1/P2 后续功能。
- **批量上传/裁剪/压缩/删除**：本期不做，仅单文件上传。
- **local 模式上传**：按设计不支持，显示明确提示。如需演示上传流程，切换到 api 模式。
