# FE-005 + FE-006：AI 信息提取与用户核对

日期：2026-10-13。范围：前端 FE-005（AI 提取任务）+ FE-006（用户核对确认），对应接口契约 `docs/api-contract-v1.md` 4.3、4.4。

## 0. 状态

**负责人已完成代码修正、自动检查及本地浏览器主要流程验收；真实接口未联调。** 浏览器 API 流程使用独立的临时合成接口替身，没有调用真实 OCR 或后端同学的服务。未修改已发出的接口契约，未提交 Git。

## 1. 用户流程

物品详情 → 点击"核对信息"按钮 → 核对弹窗 → 选择 AI 提取或直接核对 →（AI）选择凭证 → 发起提取 → 查看任务状态 → 对照原文检查候选字段 → 采用或修改 → 确认信息 → 成功更新物品状态为 confirmed。

同时提供"不使用 AI，直接核对当前资料"的入口。

## 2. 新增文件

| 文件 | 用途 |
|---|---|
| `frontend/src/types/extraction.ts` | 提取任务、候选字段、确认请求类型 |
| `frontend/src/services/api/extractions.ts` | 提取 API 服务：POST 创建 + GET 查询，运行时 DTO 校验 |
| `frontend/src/services/api/confirm.ts` | 确认 API 服务：POST 确认，返回完整 Item |
| `frontend/src/stores/extraction.ts` | 独立提取任务状态 store：轮询、会话序号、幂等 key |
| `frontend/src/composables/useVerifyForm.ts` | 核对表单：9 字段草稿、候选采用标记、校验、确认请求构造 |
| `frontend/src/components/verification/VerifyDialog.vue` | 核对弹窗：AI 提取入口、候选预览、确认表单 |
| `frontend/src/services/confirmation-operation.ts` | 冻结确认操作 key、revision 与请求内容，重试不擅自改变操作 |
| `frontend/src/utils/verification.ts` | 九字段纯校验，购买日期按上海日期、截止日期独立校验 |
| `frontend/scripts/extraction-check.mjs` | 真实模块接口与基础流程检查（64 断言） |
| `frontend/scripts/extraction-lifecycle-check.mjs` | 轮询可见性、过期响应、幂等与恢复（34 断言） |
| `frontend/scripts/verify-model-check.mjs` | 候选、引用与表单语义检查（54 断言） |
| `frontend/scripts/confirmation-operation-check.mjs` | 确认请求快照与真实 store 更新检查（13 场景） |

## 3. 修改文件

| 文件 | 改动 |
|---|---|
| `frontend/src/stores/items.ts` | 新增 `confirmItem` 方法和 `confirming` ref |
| `frontend/src/components/items/ItemDetail.vue` | 新增"核对信息"按钮和 `verify` emit |
| `frontend/src/views/ItemsWorkspace.vue` | 接入 VerifyDialog、路由 jobId 恢复、preview-file 处理 |
| `frontend/package.json` | 添加 `check:extraction` 脚本 |

## 4. 接口接入

### POST /api/v1/items/{itemId}/extractions

- 请求：`{ expectedRevision, fileIds }`，头 `Idempotency-Key`
- 响应 202：ExtractionJob（id/itemId/itemRevision/status/result/error/createdAt/updatedAt）
- `services/api/extractions.ts` 运行时校验 ExtractionJob DTO 结构
- store 管理幂等 key：同操作重试复用，内容变更换 key
- 409 JOB_IN_PROGRESS：使用 `details.jobId` 获取已有任务，不反复创建
- 校验任务属于当前物品
- 503 AI_UNAVAILABLE、429 RATE_LIMITED、409 REVISION_CONFLICT 均传递到 UI

### GET /api/v1/extractions/{jobId}

- 响应 200：ExtractionJob
- 每 2 秒轮询，串行请求
- 仅任务界面和文档可见时轮询；隐藏、离开、卸载、终态后停止
- 超过 120 秒显示"仍在处理，可稍后查看"，不自行改 failed
- 查询网络失败显示读取错误允许重试，不无限自动重试
- 会话序号处理旧响应，不只依赖 AbortController
- jobId 保存到路由 query，刷新后可恢复查询

### POST /api/v1/items/{itemId}/confirm

- 请求：`{ expectedRevision, fields, extractionJobId, usedSuggestionFields }`，头 `Idempotency-Key`
- 响应 200：完整 Item
- `services/api/confirm.ts` 调用 `validateItemDTO` 校验响应
- store `confirmItem` 成功后 `upsertItem` 更新，失败不修改 store
- 422 字段错误映射 priceInCents→price、purchaseDate→date 显示到字段旁
- 409 REVISION_CONFLICT 保留草稿，提供"重新获取最新资料"入口
- 幂等 key 由调用方管理，同请求重试复用

## 5. 候选字段与原文

九个字段：name、model、category、merchant、priceInCents、purchaseDate、quote、duration、deadline。

每个候选含 `value` 和 `evidence[{fileId, quote}]`，另有 `warnings`。

- 草稿从当前 Item 初始化，不因轮询返回覆盖用户输入
- 用户明确点击采用后才将候选写入草稿
- `value=null` 表示未提取到，不默认清空已有资料
- 金额 0 合法，不当空值
- 原文引用（quote）显示为纯文本，提供"查看原图"链接
- warnings 可见
- 只有保修时长时不推算截止日期
- ISO 日期与整数分保留到提交
- deadline 可为过去或未来日期，不套用购买日期禁止未来规则

## 6. usedSuggestionFields 计算

只包含：用户明确采用、且最终值仍与该任务候选一致的字段。

- 采用后修改字段 → 取消采用标记 → 不在 usedSuggestionFields
- 草稿值碰巧相同但未明确采用 → 不标为 AI
- 转手动核对 → 清除所有采用标记和 extractionJobId

## 7. 提取任务状态管理

`stores/extraction.ts` 独立 store，不复制物品列表：

- `jobId/jobStatus/jobResult/jobError/jobItemRevision` 响应式状态
- `creating/polling/pollError/elapsedMs/isLongWait` 操作状态
- `startExtraction`：创建任务，处理 JOB_IN_PROGRESS，启动轮询
- `resumeJob`：从 URL 恢复已有任务，不重新 POST
- `retryPolling`：重试查询
- `reset`：清空所有状态
- `setActive`：核对层打开且未被原图层遮挡时激活；关闭后文档重新可见也不自行恢复
- `stopPolling`：显式停止轮询
- 文档可见性监听：隐藏时停止，仅仍激活的核对层可在可见时恢复
- 创建会话序号与读取序号分别校验；隐藏、关闭、重置后的旧 GET 无权写回
- 明确版本冲突后重新获取可以结束被拒绝的旧操作；网络结果不确定的重试保留原 key、revision、文件快照

## 8. 核对弹窗

`VerifyDialog.vue`：

- 两种模式：AI 提取 / 直接核对
- AI 模式：文件选择（1-5 张）→ 开始提取 → 任务状态 → 候选字段 → 采用/修改
- 候选字段显示：值、原文引用、采用按钮、已采用标记
- "采用全部"按钮批量采用非 null 候选
- 版本不匹配警告：提取任务 itemRevision 与当前物品 revision 不一致时提示
- 核对表单：9 个字段，name 必填，金额/日期未知为空
- "确认信息"按钮：校验 → 构造 ConfirmFields → 计算 usedSuggestionFields → 提交
- 422 错误显示到字段旁，409 版本冲突保留草稿
- 退出确认：有修改时提示放弃
- local 模式：提取和确认禁用，显示"请切换到服务端模式"
- 合成样本：提取禁用，可直接核对
- "已核对"声明：表示用户核对，不代表商家确认、凭证鉴真或法律结论

## 9. 路由与 jobId 恢复

- 提取任务创建后，jobId 保存到路由 query
- 刷新页面时，从 query 恢复 jobId，打开核对弹窗，调用 `resumeJob`
- 内部写入 jobId 不触发用户退出确认，也不重置草稿；对话框固定目标物品 ID
- 关闭核对弹窗时，清除 jobId query；再次打开仍保留的同物品任务时补回 query
- 明确转手动时移除 jobId 与候选采用归因；成功确认后若物品不再匹配筛选则清理对应 query
- 不把图片、候选字段或草稿放进 URL

## 10. 负责人修正与自动检查

修复了内部 jobId 导航触发退出、弹窗首次打开因目标变化立即关闭、轮询隐藏后旧响应回写、创建与确认重试改变请求快照、转手动未清采用标记、冲突重载覆盖草稿等问题。

补充：重复点击已选手动模式不清除确认快照；提取明确 409 后重新获取会结束已拒绝的创建操作；详情 404 不自动关闭核对草稿；确认/编辑/上传共用互斥写入保护；原图一次打开只发一次请求；原图打开时核对层 inert 且暂停键盘处理。

```text
npm run lint              通过
npm run build             通过（包含 app / scripts 类型检查）
npm run check:api         93 passed, 0 failed
npm run check:extraction  64 + 34 + 54 + 13 = 165 passed, 0 failed
npm run check:storage     61 passed, 0 failed
npm run check:validate    67 passed, 0 failed
```

检查导入真实业务模块，只替换网络、存储或时钟边界，不复制业务实现，不安装新测试框架。

## 11. 浏览器实际验收（2026-10-13）

- local：打开核对层、自动聚焦名称、提取与确认禁用说明；修改后退出提示、继续填写保持草稿、放弃后恢复入口焦点。没有写入本地核对结果。
- API **合成替身**：选择凭证→queued→succeeded，地址写入 jobId 时不触发退出且保留已填写草稿；刷新 jobId 恢复查询而不重新 POST。
- 采用全部保留 0 元、未知截止日期；修改名称后请求的 usedSuggestionFields 不再包含 name。
- 查看原图成功，底层核对层 inert；关闭原图后草稿仍在。
- 422 金额/购买日期映射到 price/date 字段；409 后重新获取不覆盖草稿，旧 AI 版本不可确认。
- 明确转手动后 jobId 从 URL 移除；提交请求 extractionJobId=null、usedSuggestionFields=[]；成功按完整返回 Item 更新详情、状态与数量。
- 桌面与 320/390px 核对层无横向溢出；手机输入 16px，顶部返回/确认 44px，Tab 从最后操作回到顶部返回。手机候选采用与原图入口触控区补到 44px。
- 浏览器检查无应用 console error。接口替身只位于临时目录，没有在产品中加入模拟开关。

浏览器覆盖主要流程；隐藏/恢复、迟到响应、超 120 秒、网络未知重试与非法 DTO 等边界由真实模块替身测试覆盖，不宣称逐项浏览器实测。真实 OCR 质量、后端认证/CORS、持久化、服务器幂等缓存与真实错误返回仍需联合验收。

## 12. 本地联调步骤

1. 确认 `frontend/.env.local` 中 `VITE_DATA_MODE=api`
2. 启动后端服务（地址 `http://127.0.0.1:8000`），需提供 P1 提取和确认接口
3. 在 `frontend/` 目录运行 `npm run dev`
4. 创建物品 → 上传凭证 → 点击"核对信息" → 选择凭证 → 开始提取 → 查看候选 → 确认

## 13. 尚未实现 / 待联调

- **后端联调**：提取和确认接口需要后端实现 P1 接口。**真实接口未联调。**
- **正式联调回归**：主要浏览器流程已用合成接口替身检查；后端上线后仍须按同一流程回归，不能把替身结果视为真实保存或 OCR 成功。
- **导出功能**：不在 FE-005/FE-006 范围内。
- **批量提取/多轮提取**：本期不做，每次提取一个任务。
- **local 模式核对**：按设计不支持确认提交，仅可查看表单。