# Codex Independent Review

> 2026-10-20 补充：已修复订单规格被后端校验误清空及内部字段提示外露，包含历史任务兼容。最新后端 1050、前端 834、启动 8 项检查及 lint/build 全部通过；真实原图的规格采用、保存和刷新已验证。详见[订单规格与提示修复验收](ocr_order_warning_followup.md)。

**2026-10-19 本轮7图批量复测：** 5张公开订单与2张用户授权原图，补修规格来源、主品/赠品政策、遮挡实付误用单价、保修反向语序及保险标签。新增后端104项，最终 **852 / 767 / 8**（后端/前端/启动）及lint/build通过；真实前端7图确认刷新、API/SQLite 75项核对通过。索尼跨块名称需手补，清新剂低清香型需人工纠错，没计为全自动正确。见[逐图验收](model_policy_extraction_report.md)。既有未关闭事项保留，以下计数按阶段记录。

**2026-10-19 型号与政策修复（含真实地垫 SKU 补修）：** 后端已接通现有型号/规格字段，并支持同块带数量或“已选”上下文的规格行；修复单承诺映射与条件丢失，保留退货、价保及限制原文；API 九字段保持。相对分类阶段新增后端 121、前端 12 项回归，最终后端 **748**、前端 **767**、启动 **8** 及 lint/build 全过。首轮独立安全复核 28 场景/75 断言，此次 SKU 最终复核 5 场景/15 断言通过。合成订单及公开地垫原图的真实云端浏览器识别、确认、刷新与 SQLite 重读通过；真实图无需手补型号。完整证据与保守降级边界见 [型号与政策验收](model_policy_extraction_report.md)。以下按原日期保留历史状态，不代表型号仍未接通；其他未关闭审查项不因本次改动自动关闭。

**分类功能后续更新：** 视觉识别已按五个预设项提供分类候选，修复旧映射固定为空的限制；分类与 OCR 原文分离，经商品来源核验后进入原九字段。新增后端 43 项、前端 11 项回归，最终 **627 / 755 / 8**（后端/前端/启动）通过，lint/build 通过，公开中文图真实分类为数码。后续字段仍待人工确认；型号自动提取、提醒、承诺原文入口及完整刷新恢复边界没有借此宣称完成。详见 [分类补充与证据](ocr_import_settings_report.md)。以下早期阶段计数按原日期保留。

**2026-10-15 最新更新：** 用户授权新增物品 OCR 入口与前端密钥设置，已实现并回归；R21 / O02 的具体代码问题已修复，公开中文图真实核心流水线通过。后端 **584**、启动 **8**、前端 **744** 项及 lint/build 通过。新增设置 API 为两份契约的向后兼容补充；真实 `.env`、7 张用户原截图未改变。最新证据和冻结边界以 [OCR 导入与设置验收](ocr_import_settings_report.md) 为准；下文早期测试计数和“前端无密钥录入”均为历史阶段。

**2026-10-15 目录整理补充：** 本项目现可独立交付。原 `project/src/buycare` 和 `project/tests` 已迁入 `backend/src/buycare` 与 `backend/tests`；依赖及 pyproject 也在 backend，SQL 随 app 包发布。文中原路径和行号属于当时审查快照；原核心源码内容保留。最新迁移验收、依赖安装与启动方式见 [独立目录整理记录](standalone_project_report.md)。当前采用 requirements 本机安装，不使用 Docker；本次整理不关闭真实 AI 已知问题。

审查日期：2026-10-14（Asia/Shanghai）  
项目：售后有据（Aftercare Assistant）  
轮次：第二轮独立审查、High 修复复验及最终项目验收  
审查方式：源码审查、现有测试独立回归、隔离故障注入、真实 HTTP 联调、真实浏览器操作。  
变更范围：第一阶段仅审查；第二阶段修复 R01–R05；最终阶段按用户授权完善已确认的剩余问题、补回归并整理文件，随后按指令改为 DeepSeek API OCR。保留现有分层、API 路径、camelCase 字段、cookie 名称、响应信封和状态模型；没有增加登录接口或其它业务功能。前端安装与 lint/build 在与当前源码内容一致的临时副本执行。Docker 等待用户后续命令。

## 1. 总体评价

**当前达到本机候选交付标准，可交用户真实订单测试；完整比赛版本暂不无条件冻结。** OCR 上传自动填入核对草稿、保留手动补填与原手动新增；密钥保存、刷新/重启保留、删除后重启不恢复已在真实浏览器和独立服务进程验证。浏览器使用显式 fake 提供方；真实云端另以公开中文图验证核心流水线，两者证据分开记录。R21 / O02 已按复现原因修复；R22 / Medium（独立 CLI 并发丢更新）、R23 / Low（图片告警安装路径）仍未关闭。新版完整浏览器真实云端链及实际订单多样性仍待验收。

以下为此前阶段结论，保留其审查证据，不作为最新状态：

**最后完整真实验收结论：暂不建议冻结完整比赛交付版本。** 当前核心 290、后端 258、前端 638 项检查与 lint/build 全部重新通过，但正式构建浏览器的真实 OCR→字段提取任务失败。新增 **R21 / High**：字段提取出站提示没有提供严格字段契约，90 秒真实诊断返回 29 个不在白名单中的字段并被拒绝；默认等待超时也已复现。新增 **R22 / Medium**：独立 JSON CLI 并发创建丢档案；新增 **R23 / Low**：超限图片的 Pillow 告警输出库安装绝对路径。原 5 项 High 已修复不代表本轮没有新增问题；R21 是必须先修复的 AI 交付阻塞。完整证据、21 项实际 HTTP、182 个 ASGI 断言组、正式构建浏览器与 ZIP 结果见 [最终真实环境验收](final_real_environment_review.md)。本段替代下文历史阶段的候选冻结判断；本轮未改业务源码或 `.env`。

**最新 OCR 真实测试补充：** 已验证当前 Key 能调用云端 OCR，5 张公开样本（4 中文）默认首次 4/5 成功；一张出租车发票 30 秒超时。90 秒诊断取得正确关键字段，临时关闭思考后同图 2.84 秒成功。新增 O02 / Medium 待处理：OCR 未显式关闭默认高强度思考，可能使有效图片超时。用户本轮要求先测试，尚未改业务源码或 `.env`，建议修正该参数并复验后冻结真实 AI 演示。详见 [真实 OCR 测试记录](ocr_live_test_report.md)；下文“真实调用未验收”属于此前代码接入阶段，字段提取/前端完整云端链路仍待验证。

**当前代码回归达到候选交付标准，建议冻结候选；真实云端 AI 功能仍待密钥验收。** 后端 **258 passed**，核心包 **290 passed**，前端 **lint 与完整 build 均通过**。前一阶段离线检查 **638 项断言**、真实 HTTP fake 联调 **18 项**及中文双凭证/人工确认/409/刷新/ZIP/中断的浏览器证据保留。随后用户授权 DeepSeek 视觉 API OCR，新增 128 项核心与后端回归，并实际验证缺 Key 的 503 与草稿保留；密钥只保存在后端 `.env`，前端无 Key 录入功能。本机 Key 字段已有值，但未验证有效性或调用收费服务，不能把 MockTransport 或 fake 闭环作为真实识别验收。详细范围见 [final_test_report.md](final_test_report.md) 与 [云端 OCR 接入记录](cloud_ocr_test_report.md)。

原 5 项 High 均关闭。最终阶段处理了请求/日志/上传边界、读取快照、核心确认恢复、AI 来源与金额、前端有界等待、检查模式、OpenAPI 声明及日期问题；R01–R19 的已确认故障点均有修复证据。R20 的 router 偏移与测试盲区已收敛，保留具体基础设施依赖和旧核心图片 IO 的明示单体取舍。公开部署、可信身份、真实外部模型、完整刷新下的未知写操作恢复及导出任务恢复仍需单独验收，不能宣布生产环境无条件冻结。

初审确认 **20 项问题：Critical 0、High 5、Medium 12、Low 3**，这些是历史发现数量，不是当前未修复数量。新增依赖检查确认 braces 开发依赖公告，上游暂无补丁；生产 npm 依赖 audit 未检出已知漏洞。具体风险范围和剩余限制在第 8 节最终验收中说明。

已有实现的优势是明确的：API/local 模式有显式边界，未发现 API 失败后偷偷读取 localStorage；人工确认与 AI 候选分开；SQLite 正常写事务有回滚与 revision 条件更新；上传依据实际图片内容校验；用户文件名不参与存储键和 ZIP 路径；金额输入按十进制字符串和 BigInt 转换。

### 审查范围和依据

| 范围 | 本轮实际审查内容 |
| --- | --- |
| `src/buycare/` | application、modules、ports、storage/OCR/LLM adapters、核心测试；重点确认跨文件提交与提取来源验证 |
| `aftercare-assistant/backend/app/` | api/routers/deps/exception_handlers、application、modules、repositories、integrations、jobs、schemas、core、main |
| backend 工程 | migrations、requirements、README、全部 API 测试及测试底座 |
| `aftercare-assistant/frontend/` | src/services/stores/types/utils、storage、config、composables、相关弹窗与工作区、scripts、package/lock、构建配置 |
| 契约 | `aftercare-assistant/docs/openapi-v1.json`、`api-contract-v1.md`；与运行应用生成的 OpenAPI 和实际响应比较 |
| 第一轮结论 | [已归档的第一轮报告](../archive/project-docs/test_round1_report.md) 作为背景，未将其“未发现缺陷”作为本轮结论依据 |

项目中 modules/application/repositories/integrations 位于 `backend/app/` 下，并非 backend 根目录下的独立目录。前端 services/stores/types/utils 位于 `frontend/src/` 下。

遵循 `aftercare-assistant/AGENTS.md`，前端审查使用项目本地 Vue、Pinia、Apple design 技能及必要参考。AGENTS 中旧的“仅脚手架阶段”描述不限制本次用户明确授权的完整只读审查。

### 执行环境与限制

- Windows；Python 使用项目 `.venv/Scripts/python.exe`（3.11）。
- Node **v24.19.0** 本轮可用。环境最初没有 npm，使用已有 pnpm 在临时工具目录安装 npm **12.2.0**，随后执行用户要求的 npm 命令。
- 临时前端副本：`C:/Users/admin/AppData/Local/Temp/aftercare-independent-review-20261014/frontend`。npm install、带 `--fix` 的官方 lint 和构建均在副本执行。内容比较确认没有 lint 源码修改；副本后续仅调整 Vite 代理端口供联调。
- HTTP 联调：仅监听 `127.0.0.1`，后端端口 18000，前端端口 15173；数据库和文件位于临时目录，使用合成记录及 fake OCR/提取 provider。
- OCR/DeepSeek 故障探针使用真实适配器及合成输入，外部网络调用由替身代替；**未证明真实云模型、真实 Paddle 服务或外部部署环境端到端可用**。
- 没有做资源耗尽攻击、外部渗透或 Python 完整漏洞审计；最终阶段执行 npm 生产及完整 audit。未验证的内容明确列为覆盖缺口。
- 位置以项目根目录为基准；同一条中省略的目录前缀沿用该条已给出的 backend/app、frontend 或 buycare 上下文。**第 2–7 节保留初审的证据与当时行号，后续不冻结的结论是阶段历史；当前状态以本节及第 8 节“最终项目验收”为准。**

## 2. 后端审查

### 架构边界

现有 HTTP 后端更接近契约建议的 `API/jobs → Application services → repositories/integrations` 单体结构，**不能宣称完全满足严格的端口适配分层**。

| 检查项 | 结论和依据 |
| --- | --- |
| Domain 依赖 FastAPI | 未发现；`app/modules/items/domain.py` 为纯规则与常量 |
| 业务 service 直接调用 HTTP | 未发现；外部模型调用位于 LLM adapter |
| 业务代码直接创建数据库连接 | 未发现；SQLite 连接集中在 `app/repositories/database.py:43` |
| router 含业务逻辑 | 存在少量偏移：购买日期规则在 `api/routers/items.py:47,94`、`confirm.py:33`；凭证内容路由在 `files.py:78` 直接读取仓储、判断归属和处理原件缺失（R20） |
| Application 对基础设施的依赖 | services 直接依赖具体仓储/存储类和响应 DTO；ExportService 直接构建 ZIP/HTML，是可用的单体取舍，但不是完全解耦的 ports 架构 |
| 核心模块直接文件 IO | `src/buycare/modules/evidence/service.py:95,117` 直接读取字节并使用 Pillow；源码已说明是既有冻结端口下的取舍，应记录为边界偏差 |
| 架构测试覆盖 | 根目录 boundary 测试仅扫描 `src/buycare`；未约束新增 `backend/app`，且未检测 `Path.read_bytes` |

### revision、事务与一致性

正常写入的 revision 比较与更新处于 `BEGIN IMMEDIATE` 写事务中，SQL 更新也包含 expected revision 条件。现有测试及本轮回归支持正常冲突返回 409、失败回滚、不重复增加事件的结论。**没有证据表明正常并发写保护全面失效。**

已确认的遗漏是：

- 幂等占位、业务写入、成功响应缓存分属不同事务；业务成功后的失败不能安全恢复（R03）。
- 任务状态持久化了，但执行回调仅在内存中，进程重启没有恢复（R04）。
- 文件写入发生在补偿 try 之前，部分写入失败可留下孤儿文件（R10）。
- 多实例共享 SQLite 时，多条只读 SELECT 没有同一快照（R11）。
- `buycare` 独立确认流程跨多个 JSON 文件提交，可出现确认版本与档案版本分裂（R12）；当前 HTTP ConfirmService 不经过此路径。

文件先保存、数据库失败时，上传已有补偿删除；revision 冲突的清理测试也通过。但“文件保存过程中失败”和“进程在不同提交阶段退出”未被原测试证明安全。导出生成文件与任务成功状态也是分步提交，应一并纳入恢复验收。

### AI 流程

AI 结果保存在 extraction job 中，不直接写 Item，不直接改变 status/revision。非法 JSON、顶层错误结构、空响应与超时的适配器探针进入错误路径；现有 API 测试确认提取失败不修改 Item。

仍存在候选验证问题：纯空白引用可通过来源核验、UTF-16 长度规则未统一、旧核心规则拒绝零元候选（R13）；默认 fake 多凭证 block ID 碰撞导致有效候选全部消失（R14）。这些问题发生在候选层，**本轮没有观察到 AI 自动覆盖业务档案**。

## 3. 前端审查

### 动态检查结果

下表保留第一阶段的结果。第二阶段 lint/build 的失败已消除，当前结果见第 8 节；R16 的两组官方 lifecycle 脚本配置问题未纳入本阶段修改。

| 命令/检查 | 本轮结果 |
| --- | --- |
| `npm install` | 成功，安装 300 packages；出现 lucide-vue-next 弃用提示，未将提示本身认定为漏洞 |
| `npm run lint` | 退出码 0；在隔离副本执行，未改产品源码 |
| `npm run build` | **失败**：两处 TS2322，`WRITE_ERROR` 不属于 ApiErrorCode（R01） |
| build 中的 `vite build` | 产物生成成功；这不能代替整个 build 的成功判定 |
| 单独 `vue-tsc -p tsconfig.scripts.json` | 退出码 0 |
| `npm run check:validate` | 71 passed，0 failed |
| `npm run check:storage` | 61 passed，0 failed |
| `npm run check:api` | 103 passed，0 failed |
| `npm run check:extraction` | 第一段 64 passed；随后 lifecycle 脚本失败，后续 `&&` 脚本未在该命令中运行（R16） |
| `npm run check:export` | 前两段 71、50 passed；随后 lifecycle 脚本失败，后续 `&&` 脚本未在该命令中运行（R16） |
| lifecycle 正确模式包装器 | extraction 34 passed；export 58 passed；不修改脚本源码 |
| 单独 verify-model 检查 | 54 passed，0 failed |
| 单独 confirmation-operation 检查 | 13 passed，0 failed |
| 单独 download-url 检查 | 10 passed，0 failed |
| `npm run check:live` | 真实 HTTP，18 项通过，0 失败 |

两个 lifecycle 脚本失败的原因是独立 Node 进程没有设置 API 模式，而不是“不活动界面仍在轮询”。为区分测试配置与产品错误，额外执行：

```javascript
// Node 启动包装器；未修改产品代码或测试文件
globalThis.__FORCE_DATA_MODE = 'api'
await import('./scripts/extraction-lifecycle-check.mjs')
await import('./scripts/export-lifecycle-check.mjs')
```

### 真实浏览器验证

使用 `VITE_DATA_MODE=api` 与隔离合成数据完成：

1. 添加“中文浏览器审查台灯”，价格 0.29 元，页面显示 ¥0.29。
2. 刷新详情页，从服务端重新获取列表和档案，金额与字段保持。
3. 通过真实文件选择器上传 `中文凭证.png`，页面凭证数量更新为 1。
4. 发起单文件 fake 提取，候选与原文依据显示；没有点击采用候选，原名称和金额保持。
5. 人工确认后状态变 confirmed；实际数据库为 `price_in_cents=29, revision=3`。
6. 创建导出并实际下载 ZIP；解包包含原图、manifest、report；文件 SHA-256 和字节数均匹配。
7. 停止隔离后端后尝试编辑。页面显示非 JSON 502 错误，保留“未提交的网络故障草稿”，没有宣称保存成功或降级为本地写入。

真实浏览器只证明这些步骤在开发服务器中可执行，不消除正式 build 失败。未完成双页签竞争、悬挂连接下的整套 UI 操作、真实生产会话、移动端和多浏览器验收。

### API 模式、状态和类型

- 使用的是统一原生 **fetch** 封装，不是 axios；不应因未使用 axios 本身判错。
- API 模式 initialize/add/update/upload/confirm 明确走后端，失败无 localStorage 隐式回退。local 模式由配置显式选择，默认 local 已在 `.env.example` 标注。
- API 写入成功才更新 Pinia；失败保留旧 items；请求序号与 revision 防止详情和列表的旧响应覆盖新写入。
- 已有 401、409、422、500、503 错误映射和 422 字段名转换；普通断网返回网络错误。永久 pending 请求的可恢复取消路径不足（R15）。
- DTO 在服务层有运行时验证，任务与物品归属也有校验；未发现 any 滥用或使用 v-html 渲染用户内容。但实际类型检查发现 R01，不能仅凭静态印象认定类型安全通过。
- 金额的十进制字符串/BigInt 路径表现正确，null 与 0 分开处理。早期年份的两套日期规则存在差异（R19）。
- 提取 jobId 可通过路由恢复；导出任务刷新后恢复是 [已归档的 FE-007 交接记录](../archive/frontend-docs/fe-007-handoff.md) 第 48 行已记录的限制。本轮列为验收缺口，不伪装为新发现。

## 4. 安全审查

下表为第一阶段的安全证据。R02/R05 已修复，R08 任务错误响应已脱敏；未将日志部分或生产身份接入配置误标为全部完成。

| 主题 | 实际结论 |
| --- | --- |
| 文件类型 | 检查实际 JPEG/PNG/WebP 内容及损坏图片，不只看扩展名；存在像素限制 |
| 文件大小 | 超限返回 413，但全量读取发生在限制前；实测 11 MiB 已完整读入后才拒绝（R09） |
| 路径穿越 | Windows 探针中 `../`、`..\\`、绝对路径和盘符相对路径被存储路径校验拒绝；中文目录往返成功 |
| 文件名与 ZIP | 上传显示名不决定磁盘路径；ZIP 路径使用 fileId；下载使用 UTF-8 filename；报告 HTML 转义。未发现上传名导致路径穿越或 ZIP Slip |
| ZIP 完整性 | 原件缺失被静默跳过，但清单仍列出，任务仍成功（R05）；这是完整性问题，不是路径漏洞 |
| 资源归属 | 仓储存在 owner_id 条件，但当前“用户身份”来自任意非空 cookie，可伪造（R02） |
| AI 自动写库 | 未发现；候选必须经用户最终确认才写 Item |
| AI 引用/字段校验 | 已确认 R13、R14，不可将已有来源验证测试通过等同于全部引用可信 |
| 普通 500 响应 | 通常返回通用信息及 body.requestId，不直接返回 traceback；过长 requestId 可使错误处理器也失败（R07） |
| 任务错误与日志 | 任务轮询实测返回 Windows 文件系统绝对路径；logger.exception 日志含源码绝对路径（R08） |

**泄漏证据的边界：** 本轮确实观察到绝对路径泄漏；没有观察到真实 API Key、用户手机号或完整 OCR 文本被日志输出。不能将合成异常字符串探针写成真实用户信息已泄漏。模型错误与任务异常原样传播的设计仍需收敛，避免日后第三方错误文本带入敏感内容。

cookie 写请求的 Origin 校验是可选配置，默认关闭；本轮没有将它单独计为已证实 CSRF 漏洞。公开部署前须与真实会话验证一起验收来源校验，不能以 README 中“清空开发用户”作为已完成安全部署的依据。

## 5. API一致性

下表保留第一阶段对比。第二阶段已修复 R02/R04/R05 的相关行为，契约文件本身没有修改；R06/R07/R13/R17/R18 仍需后续处理。

**11 个路径、13 个 HTTP 操作均已实现，没有发现契约接口缺失。** 通常的成功/错误 JSON 为 camelCase，正常链路的成功状态 200/201/202 与契约一致。错误码、requestId 和下载 MIME 在正常已覆盖路径上能够工作。

但“接口存在”与“完整契约一致”不同：

| 对比项 | 结果 |
| --- | --- |
| PATCH 的字符串 null | 契约禁止；schema 接受，实际写库触发 500（R06） |
| PATCH 空 changes | 契约 minProperties=1；实际 `{}` 返回 200（R06） |
| expectedRevision 类型 | 契约整数；实际 JSON 的 true、1.0、字符串 "1" 均被接受（R06） |
| multipart revision | 特殊 Unicode 数字与极长数字触发 500，而不是校验错误（R06） |
| 会话真实性 | 契约要求所属会话用户；代码把 cookie 字符串当用户 ID（R02） |
| 任务重启恢复 | 契约要求终结或恢复中断任务；代码没有实现（R04） |
| ZIP 快照原件 | 契约要求打包原文件；缺失时仍成功且 manifest 不一致（R05） |
| AI 候选字段 | 契约复用最终字段规则；空引用、UTF-16 长度与 0 元存在差异（R13） |
| 429 Retry-After | 前端读取 JSON 顶层字段，未读取标准响应头（R18） |
| 自动生成的 OpenAPI | 没有声明 session security；错误只声明默认 422，结构为 FastAPI HTTPValidationError，实际为项目错误信封（R17） |

运行时生成的 OpenAPI 中，GET /items 仅声明 200；POST /items 仅声明 201/422；其他操作也基本只声明成功和默认 422。代码确实能返回 401/404/409/413/415/500/503，但这些没有正确进入生成文档。**这是文档与生成客户端的契约缺陷，不代表所有错误运行时都未实现。**

`backend/tests/test_openapi_contract.py:23` 主要检查路径方法及 operationId，没有对请求限制、security、错误 schema 和响应状态作完整比较。第一轮通过这组测试不足以证明契约完全自洽。

## 6. 测试覆盖分析

### 现有与新增验证应如何解读

本轮执行后端原有全部 100 条 API 用例，结果 `100 passed in 4.20s`；根目录核心测试通过，独立收集确认 138 条。没有删除、放宽或改写测试。

API 测试底座 `backend/tests/support.py:33` 将 anyio 线程执行替换为同线程执行，并直接驱动 ASGI。它能验证真实路由和业务，但后台回调在测试调用内完成，不能充分模拟独立 worker、真实并发、连接中断或请求返回后进程退出。第一轮“并发幂等”结果不应扩展为已经验证所有进程间时序。

本轮额外故障注入针对真实服务/仓储，异常替身仅用于控制故障时点；数据全部在临时环境。探针不属于已提交的新回归测试，后续修复应把对应场景固化为测试。

| 盲区 | 已覆盖 | 未覆盖或仍有缺陷 | 建议增加的测试 |
| --- | --- | --- | --- |
| 1. Windows | 本轮 Windows 实际运行、中文上传/下载、存储路径拒绝、真实 ZIP 下载 | 长路径、ACL 拒绝、磁盘满、Windows 原子替换与锁冲突 | 文件系统错误矩阵，验证无孤儿文件和安全错误消息 |
| 2. 中文文件名 | API 往返、UTF-8 Content-Disposition、浏览器中文选图和上传 | 极长名、emoji 混合名、同名文件、组合 Unicode | UTF-16 长度、下载名、manifest 与 ZIP 内容一致性 |
| 3. 中文路径 | 受控存储中文目录往返已验证 | 完整服务根目录/DB/导出目录均为中文的部署未完整验收 | 中文工作目录下的启动、上传、重启、导出全链路 |
| 4. 大文件 | 现有超 10 MiB 返回 413；本轮确认 11 MiB 全量读取 | 流式边界缺失；未做峰值内存或并发超大文件压测 | 恰好 10 MiB、max+1、分块 body、读取字节上界和受控内存检测 |
| 5. 异常中断 | 普通业务异常回滚、revision 冲突清理 | 提交后幂等缓存失败、半截文件、queued/processing 重启、核心跨文件半提交 | 精确故障点注入及独立进程终止/重启恢复 |
| 6. 网络失败 | fetch 拒绝、错误码映射、浏览器真实后端停机保留草稿 | 永久 pending 无取消、提交成功但响应丢失、跨刷新丢失操作键 | 悬挂 POST、取消、同 key 恢复、刷新后核实提交结果 |
| 7. 浏览器刷新 | 本轮普通 API 档案刷新；提取通过路由 jobId 恢复 | 导出刷新恢复未实现；未完成所有活动任务的刷新验收 | queued/processing/terminal 各状态刷新、直接进入详情/任务链接 |
| 8. 并发请求 | revision 冲突、进行中占位、前端响应乱序脚本 | 正式线程池/多进程时序、多实例只读快照、两个浏览器页签 | 真实双请求同时写、两个容器共享 DB、重复任务领取、双页签冲突 |
| 9. 时间边界 | Asia/Shanghai 今天、未来日期、有效日历、导出过期普通路径 | 午夜切换、恰好 expiresAt、24h 幂等边界、早期年份规则不一致 | 注入时钟跨上海午夜及精确过期边界，统一早期年份校验 |
| 10. 金额精度 | null/0、整数分、输入范围、BigInt 转换、浏览器 0.29 元落库为 29 分 | AI 零元被降为未知；外部模型特殊金额与非有限数未全面验收 | AI 0 元、0.01、上限、分以下小数、NaN/Infinity/指数表示的拒绝或归一化 |

额外优先补充：伪造/过期/撤销会话、错误响应脱敏、纯空白引用、多文件 1/2/5 选择、缺失原件 ZIP、运行时 OpenAPI 与冻结契约的完整 schema 比较。

## 7. 发现问题

最后真实环境复核新增问题如下，详见 [完整复现与范围](final_real_environment_review.md)。其后 R01–R20 为初审阶段的历史发现。

| 编号 | 等级 | 已证实问题 | 位置 | 当前状态 |
| --- | --- | --- | --- | --- |
| R21 | High | 真实字段提取出站提示缺固定字段名/语义/值格式；延长诊断后真实 JSON 的 29 个字段名全部非法，AI 任务失败；默认 30 秒超时亦已复现 | `src/buycare/adapters/llm/deepseek.py:39,92,191` | 未修复，阻塞完整 AI 冻结；失败不污染 Item |
| R22 | Medium | 两次 JSON CLI 并发创建都成功，最终资料库只保留 1 个档案 | `src/buycare/adapters/storage/dossier_repo.py:39` | 未修复，仅独立 JSON CLI，HTTP SQLite 不受此路径影响 |
| R23 | Low | 40MP 边界超限 PNG 在安全 415 前触发含库安装路径的 stderr 告警 | `backend/app/integrations/storage.py:45` | 未修复；无 Key、原件路径或客户端泄漏 |

O02 的 OCR 思考/等待风险仍保留，D01 的已知开发依赖公告仍未有上游补丁。没有把客户端基础 DTO 加固建议当成已证实攻击漏洞。

等级口径：Critical 为已证实的灾难性问题；High 为交付阻断或严重完整性/安全问题；Medium 为重要边界、恢复或工程质量问题；Low 为影响有限的契约/规范偏差。没有为了数量将未验证的假设列为缺陷。

### High

#### R01 — 官方前端 build 被类型错误阻塞（已修复）

- **位置：** `aftercare-assistant/frontend/src/stores/extraction.ts:26`、`src/stores/export.ts:33`；`src/types/api.ts:115`。
- **复现：** 安装依赖后执行 `npm run build`。两处返回类型为 ApiError 的对象使用 `code: 'WRITE_ERROR'`，但 ApiErrorCode 不包含该值。实际得到两条 TS2322，type-check 退出 2，整个 build 退出 1。
- **影响：** 无法按官方命令完成正式交付构建。Vite 单独生成文件不能视为全部通过。
- **修复建议：** 明确本地能力错误与 API 错误的类型归属，统一 Store 返回类型；重新执行完整 build。没有在只读阶段代为修复。

#### R02 — 清空开发用户仍不能获得真实会话隔离（已修复）

- **位置：** `aftercare-assistant/backend/app/api/deps.py:30`；`backend/README.md:43`。
- **复现：** `dev_user_id=None`；无 cookie 查询返回 401，但直接提供 `aftercare_session=known_victim`，该用户列表读取 200，对其档案 PATCH 200 并提升 revision。没有合法会话签发或验证步骤。
- **原因：** 非空 cookie 直接当 owner_id，无签名、会话查询、过期或撤销校验；开发模式也允许 cookie 覆盖固定开发用户。
- **影响：** 公开部署时可冒用已知用户标识读取/修改资料。仓储 owner_id 条件本身不能补足身份验证。
- **修复建议：** 开发模式固定测试身份；生产模式验证服务端会话并绑定用户，未实现时拒绝作为真实资料服务启动。README 应明确实际限制。
- **适用范围：** 真实/公开部署前必须修复。契约允许 loopback 隔离合成演示，因此不把“缺少登录界面”单独认定为本期违规。

#### R03 — 业务提交与幂等成功记录之间存在不可恢复窗口（已修复）

- **位置：** `aftercare-assistant/backend/app/application/idempotency.py:49`；过期重新执行分支 `:69`。
- **复现：** 对真实 ItemService.create 的幂等 `_store` 阶段注入失败。业务表已有 1 件，幂等仍 in_progress；立即同键重试为 REQUEST_IN_PROGRESS；将占位时间调整为过期，再用同键同体重试，业务表变成 2 件。
- **影响：** 数据已保存但客户端看到失败；同键不能及时恢复，过期后可重复新增。进程在业务提交后、成功记录写入前退出也有同一窗口。
- **修复建议：** 业务写入与幂等完成记录同事务，或持久化可恢复操作结果；过期占位不能直接推定从未执行。文件操作应具有对应恢复记录。

#### R04 — 中断的任务在重启后永久占用物品（已修复）

- **位置：** `backend/app/api/routers/extractions.py:43`、`exports.py:43`；`application/container.py:49`；活动任务检查 `extraction_service.py:67`、`export_service.py:61`。
- **复现：** 创建真实 queued 导出但不运行内存回调；用相同数据库重建应用。旧任务仍 queued，申请新导出得到 JOB_IN_PROGRESS。processing 同样没有恢复入口。
- **影响：** 重启/退出/执行中断后该物品识别或导出长期无法重试；同键重放旧响应也不会重新排队。
- **修复建议：** 实现启动恢复或过期任务明确失败；领取任务需原子转换，配合租约/中断状态。最低实现可按契约将中断任务标为 WORKER_RESTARTED 并允许重试。

#### R05 — 原始凭证缺失仍导出成功，清单与实际 ZIP 不符（已修复）

- **位置：** `aftercare-assistant/backend/app/application/export_service.py:175`、`:186`、`:192`。
- **复现：** 上传原图后仅删除临时环境中的原件，再创建导出。任务 succeeded、下载 200；ZIP 只有 manifest.json/report.html；manifest.files 仍列缺失的 evidence 文件，note 为空，报告无缺失提醒。
- **影响：** 项目核心证据包不完整，却给出成功结果；用户不能据清单确认真正附带的原始材料。
- **修复建议：** 缺任何快照原件时明确失败。若产品允许部分导出，须明确缺失状态/清单，manifest 只能陈述实际打包内容，并检验实际字节数与 SHA-256。

### Medium

#### R06 — 请求校验允许契约禁止的值，部分最终触发 500

- **位置：** `backend/app/schemas/item.py:89`、`:100`；其他任务 expectedRevision 也使用非 strict int；`api/routers/files.py:42`。
- **复现：** PATCH changes.merchant/name/category=null 均接受到业务层，随后触发 SQLite NOT NULL 错误，返回 500；空 changes={} 返回 200；expectedRevision=true、1.0、"1" 均返回 200；multipart expectedRevision="²" 或 5000 位数字实际返回 500。
- **影响：** 无效客户端输入变成内部错误，schema 与契约不符。探针未观察到这些失败写入污染档案；事务回滚是有效的。
- **修复建议：** 区分缺省与显式 null，只允许金额/日期 null；要求非空 changes；revision 使用严格整数；表单 revision 限制 ASCII 十进制和长度，并捕获转换异常，统一返回 422。

#### R07 — 未校验的 requestId 可使错误处理器本身失败

- **位置：** `backend/app/main.py:46`；`schemas/common.py:16,28`；`api/exception_handlers.py:34`。
- **复现：** GET /health 携带 129 字符 X-Request-Id。中间件原样接收，而成功/错误信封限制 128。成功构造失败后，错误处理器仍使用同一个非法 ID，再次 ValidationError；ASGI 未能发出统一 JSON 错误响应。
- **影响：** 一个外部 header 即可破坏正常健康检查及统一错误边界。普通未处理异常的 500 也缺 X-Request-Id header，尽管 body 有 requestId。
- **修复建议：** 在入口验证/归一化外部 ID，不合法时生成安全 ID；错误处理器不应依赖未经校验的输入，并保证所有错误路径的关联 ID 可用。

#### R08 — 任务错误与日志泄漏绝对路径（任务响应已修复，日志部分待处理）

- **位置：** `backend/app/application/extraction_service.py:132,145`；`export_service.py:131`；`api/exception_handlers.py:81`。
- **复现：** 用同名普通文件占据 exports 目录，真实 Windows 文件系统错误原样进入轮询 error.message；OCR 读取缺失原图的 Image.open 错误同样带绝对路径。未处理异常日志 traceback 含源码绝对路径。
- **影响：** 客户端可见内部目录；截断 300 字符并非脱敏。当前没有真实 Key/手机号/完整 OCR 日志泄漏证据。
- **修复建议：** 客户端使用固定安全消息、错误码与关联 ID；日志按需求脱敏和限制访问，不直接序列化任意 provider/文件系统异常原文。

#### R09 — 10 MiB 限制在完整接收读取后生效

- **位置：** `backend/app/api/routers/files.py:47`；`integrations/storage.py:35`。
- **复现：** 上传 11 MiB，追踪 UploadFile.read：调用 size=-1，完整返回 11,534,336 字节，之后才 413；上传内容还先参与请求哈希。
- **影响：** 超限响应没有约束临时存储与内存占用；并发大请求有资源耗尽风险。本轮没有运行破坏性的耗尽压测。
- **修复建议：** 服务入口/代理限制 body，应用最多读取 max+1 或分块计数并提前终止；避免在 async 上传路由内直接执行重型同步解码和数据库流程。

#### R10 — 写文件中途失败会留下未登记半截文件（随 R03 修复）

- **位置：** `backend/app/application/upload_service.py:68`；`integrations/storage.py:91`。
- **复现：** 真实文件写入一半后注入磁盘写入错误；凭证数据库记录为 0，但磁盘留下 78 字节的 .png。save 位于补偿 try 之前。
- **影响：** 磁盘满/写入中断后损坏文件和未登记资料积累；已有 revision 冲突清理用例不能覆盖此故障时点。
- **修复建议：** 临时文件写入、原子替换，整个保存纳入补偿；启动或维护流程识别孤儿文件，保证不误删已有资料。

#### R11 — 多实例读取可能混合两个 revision 的数据

- **位置：** `backend/app/repositories/database.py:73`；`application/items_service.py:79`。
- **复现：** 两个容器共享 SQLite；第一个读 Item 行后，第二个上传完成并将 revision 升至 2；第一个继续读 files/events，返回 revision=1、files=1、events=1，实际 DB 为 revision=2。
- **影响：** 多 worker/多实例响应可组合不同版本的档案与凭证。单实例进程内锁可避免该交错，风险范围须明确。
- **修复建议：** 多条只读查询使用显式事务快照；并增加实际共享库并发读取测试。

#### R12 — 核心包确认流程跨文件半提交后无法原样重试

- **位置：** `src/buycare/application/confirm_and_calculate.py:119,126`；`modules/review/service.py:115`。
- **复现：** review 保存成功后对 dossier 保存注入异常，review_version=1、dossier_version=0；重试原草稿得到 VersionConflictError，重新提取仍以落后的档案版本生成草稿。
- **影响：** 独立 buycare/CLI 路径版本分裂。**当前 HTTP ConfirmService 使用 SQLite 独立实现，不受此路径直接影响。**
- **修复建议：** 为确认、档案、期限保存建立统一提交或可恢复日志；至少保证故障后可以完成/恢复，不永久卡在版本冲突。

#### R13 — AI 候选未完整复用最终字段和引用规则

- **位置：** `src/buycare/modules/extraction/service.py:220,229`；`backend/app/integrations/extraction_pipeline.py:50,124`；前端拒绝点 `src/services/api/extractions.ts:43,54`。
- **复现一：** 正确 file/block，quote 仅含空格和 Tab，候选 fabricated_name；空白归一化为空串，子串判断恒真，任务 succeeded 且无 warning，前端拒绝空引用。
- **复现二：** 31 个 😀 的商品名被后端保留为成功候选；Python 字符数 31，但 UTF-16 单位 62，前端拒绝超过 60。
- **复现三：** 带合法原文的 amount=0 被旧核心 amount>0 规则降为未知；最终金额契约和前端允许 0。
- **影响：** 缺来源候选可通过、合法零元被丢弃、服务器成功结果被前端整份拒绝；三个探针的 Item 均未自动修改。
- **修复建议：** 归一化引用后必须非空；兼容层采用统一 UTF-16 和金额规则；增加最终候选契约验证，不必为 HTTP 兼容直接破坏旧核心规则。

#### R14 — 默认 fake 模式多凭证提取丢失全部有效候选

- **位置：** `src/buycare/adapters/ocr/fake.py:53`；`modules/extraction/service.py:125,215`。
- **复现：** 同一物品上传两图；选一图有名称、商家、金额、日期、时长候选；同时选两图，九字段全部 null，并出现七条来源验证失败 warning。
- **原因：** 每图都使用 b1..b6，来源核验仅按 blockId 建字典，后图覆盖前图。
- **影响：** 默认比赛联调模式的多凭证路径失效。真实 Paddle 的 blockId 带 evidenceId 前缀，不能描述为所有真实 OCR 均失败。
- **修复建议：** 按 (evidenceId, blockId) 索引，或明确全局唯一 ID 约束；测试 1/2/5 文件与同名块。

#### R15 — 悬挂写请求缺少用户退出和恢复路径

- **位置：** `frontend/src/services/http.ts:165,226`；`stores/items.ts:176,307,356`；`components/items/ItemFormDialog.vue:27,48`；`components/evidence/EvidenceUploadDialog.vue:66,214`；`views/ItemsWorkspace.vue:349`。
- **复现：** 导入真实 Pinia/items/http，令保存 POST 保持 pending；saving=true 不复位，fetch 的 signal 为 undefined。代码没有应用层超时，保存/上传中弹窗禁止关闭，路由守卫禁止离开。
- **影响：** 悬挂连接使工作区不能取消当前操作或继续其他档案；120 秒任务提示只覆盖创建后轮询，不覆盖写入 POST。完整悬挂 UI 未在真实浏览器做延时压测，本结论基于真实 Store 探针与 UI 禁用条件。
- **修复建议：** 有界等待与可取消、可恢复状态；保留原请求/幂等键，取消只代表停止等待，不能推定服务端没有成功。

#### R16 — 官方 lifecycle 检查未进入 API 模式

- **位置：** `frontend/scripts/extraction-lifecycle-check.mjs:5,52`；`export-lifecycle-check.mjs:5,60`；`src/config/data-mode.ts:13`。
- **复现：** npm run check:extraction/export 均在“不活动界面不轮询”处失败。jiti 中 import.meta.env 不存在，脚本未设置强制 API 模式，Store 在发 POST 前按 local 模式返回错误。
- **影响：** 官方回归命令不能通过；后续 && 检查不执行。不是产品轮询错误。
- **修复建议：** 每个独立进程自行设置模式并断言 setup。通过无源码修改的启动包装器重跑，真实生命周期分别 34/58 项通过。

#### R17 — 运行时 OpenAPI 丢失会话声明和统一错误契约

- **位置：** `backend/app/api/routers/items.py:29,39`（其他 routers 同类）；`api/deps.py:23`；`tests/test_openapi_contract.py:23`。
- **复现：** 读取实际 app.openapi()：components 没有 securitySchemes，业务操作没有 session security；错误状态未完整声明，自动 422 引用 HTTPValidationError，而实际处理器返回 ErrorEnvelope。
- **影响：** /docs 与冻结机器契约不一致；生成客户端不能正确表达认证及错误。已有路径检查发现不了这种偏差。
- **修复建议：** 声明 cookie 安全方案及公用错误 responses/schema；用解析后的 schema/security/status 对比，不把仅路径存在视为契约完成。API 实际响应中的 R06/R07 需另行修复。

### Low

#### R18 — 429 的标准 Retry-After 响应头被丢弃

- **位置：** `frontend/src/services/http.ts:109`。
- **复现：** 真实 HTTP 模块接收 429 错误信封及 Retry-After:60，ApiError 的状态/code/requestId 正确，但 retryAfter 缺失；实现只读取 JSON 顶层 retryAfter。
- **影响：** 服务/代理启用限流后不能按契约限制过早重试；当前后端未证明已启用实际限流，因此范围限定为收到 429 时的客户端行为。
- **修复建议：** 读取标准 header，显示等待期限，按 Retry-After 控制重试。

#### R19 — 新增/编辑和确认的早期年份校验不一致

- **位置：** `frontend/src/utils/validate.ts:128`；`storage/items-storage.ts:29`；对照 `utils/verification.ts:18`。
- **复现：** 真实验证函数对 0001-01-01、0099-12-31 判“日期不存在”，0100-01-01 合法；确认校验已使用 setUTCFullYear 正确处理。
- **影响：** 0–99 年被 Date 构造器解释为 1900–1999 年，形成真实但日常影响有限的契约差异。
- **修复建议：** 复用统一日历验证，覆盖存储、录入和确认，不维护多套边界规则。

#### R20 — 分层边界存在偏移，现有边界测试不能约束全部后端

- **位置：** `backend/app/api/routers/items.py:47,94`、`confirm.py:33`、`files.py:78`；`src/buycare/modules/evidence/service.py:95`；`tests/unit/test_dependency_boundaries.py:24`。
- **事实：** router 包含日期业务判断和直接仓储归属/文件处理；核心 evidence module 直接文件 IO/Pillow；HTTP Application 直接依赖具体基础设施；边界测试仅检查旧核心目录，漏 Path.read_bytes。
- **影响：** 后续规则可能在不同入口重复，架构约束的测试结论超出实际范围。没有据此推断额外运行故障或安全漏洞。
- **修复建议：** 先明确允许的单体依赖规则，把业务校验和读取用例集中到 Application；扩大架构测试范围。无需为比赛全面重构成微服务或重写所有接口。

## 8. 建议

**本次更新建议：** 使用 [新版 OCR 和密钥设置流程](ocr_import_settings_report.md) 做用户真实测试，再决定冻结。Key 状态不等于有效性；完整刷新不能恢复未提交草稿/未知写入操作快照；CLI 若交付应先处理 R22。下文“优先修复 R21/O02”等建议属于修复前历史阶段，不再代表当前待办。

**最后真实验收的当前建议：** 优先修复 R21 的出站字段契约并处理 O02 的等待/思考模式，再真实跑通候选生成、人工采用、确认及 ZIP 链路；CLI 纳入交付则处理 R22 或明确单写入限制，R23 做局部告警安全拒绝。当前人工流程通过，完整真实 AI 功能不建议冻结。以下第二阶段及早期最终阶段判断保留为历史证据，不能覆盖 [最后真实验收](final_real_environment_review.md) 的失败结论。

### 第二阶段：5 项 High 修复与回归

| 问题 | 实际修复 | 当前位置 | 回归证据 |
| --- | --- | --- | --- |
| R01 | 两个 Store 本地模式拒绝使用既有 BAD_REQUEST，保留 status=0，不扩展 API 错误联合；新增独立 local-mode 检查并隔离继承的 API 环境 | `frontend/src/stores/extraction.ts:25`、`export.ts:32`、`scripts/local-mode-check.mjs` | 本地提取/导出创建、重试、恢复、下载拒绝，不发 HTTP、不改任务状态；9 项通过；正式 build 通过 |
| R02 | HMAC-SHA256、恒定时间签名比较、Unix expiry；缺失/过短 secret、明文/篡改/过期/错密钥统一 401；开发身份固定，cookie 不能覆盖 | `backend/app/core/sessions.py:51`、`api/deps.py:24`、`core/config.py` | `tests/test_auth_sessions.py` 新增 17 条；原跨用户读取/文件 404 断言改用合法签名后保留 |
| R03 | 业务与成功缓存共用最外层事务；嵌套保存点和回滚补偿；占位 UUID attempt token，成功写入/释放按 state+token 条件执行；旧无 token 记录拒绝盲目过期重做 | `application/idempotency.py:35`、`repositories/database.py:69,117`、`idempotency_repository.py`、`upload_service.py`、`migrations/0002_idempotency_attempt.sql` | `tests/test_high_idempotency.py` 15 条：缓存/最终提交/序列化失败，上传与确认回滚，两类 job 回滚，丢响应重放，并发请求，过期接管两种清理时序，旧库迁移及并发容器迁移一次 |
| R04 | 数据库按进程持有 OS 文件锁；真正重启恢复旧 queued/processing 为 failed / WORKER_RESTARTED，终态保留；同进程共享所有权，不误恢复活跃任务；queued→processing 原子领取 | `jobs/runtime.py:20,48`、`application/container.py:64`、两类 job repository/service | `tests/test_high_jobs_exports.py` 中真实子进程重启、活跃另进程拒绝、同进程容器、两类并发回调，共 5 条 |
| R05 | 原件缺失、字节数或 SHA-256 不符则失败，manifest 只列实际写入内容；失败产物清理；失败下载沿现有错误信封返回安全任务错误 | `application/export_service.py:158,187,203` | 同文件缺失/等长篡改/截断 3 条，修复原件后新任务成功；IO/历史错误脱敏 3 条；正常 ZIP 内容与清单/hash/大小一致 |

上述 backend 位置省略 `aftercare-assistant/backend/app/`，frontend 位置省略 `aftercare-assistant/frontend/`。第 7 节的初审现象与复现保留，不能将历史描述误读为修复后的现状。

随本次提交闭环完成的必要补偿：R10 的部分写入失败清理已有回归；两类任务异常不再向客户端透传 str(exc)，新增提取异常脱敏回归 1 条。R08 的日志 traceback 部分仍未关闭。除这些紧邻故障闭环的处理，没有扩展其他业务功能或全面重构。

### 修复后最终检查

| 检查 | 最终结果 |
| --- | --- |
| 后端全部测试 | **144 passed in 7.39s**，原 100 + 新增 44（认证 17、幂等 15、任务/导出 12） |
| 根目录核心包全部测试 | **138 passed in 0.61s** |
| 前端 npm install | 成功，依赖已是最新锁定安装；未改变依赖声明或锁文件 |
| 前端 npm run lint | **退出码 0**；隔离副本自动修复后与当前源文件内容比较无差异 |
| 前端 npm run build | **退出码 0**；含两项 vue-tsc 和 Vite 构建，VITE_DATA_MODE=api |
| 新增 npm run check:local-mode | **9 passed，0 failed**；即使继承 VITE_DATA_MODE=api 也自行隔离为 local |
| npm run check:api | **103 passed，0 failed** |
| npm run check:live | **18 项通过，0 失败**；真实 HTTP/fake provider 闭环，使用新临时数据库和原件 |
| 契约变动 | `api-contract-v1.md`、`openapi-v1.json` 未修改；无新增 API 路由/字段/状态 |

测试使用独立临时目录与 `-p no:cacheprovider`；前端副本与当前源码逐文件内容一致。原目录的 node_modules/dist 没有作为交付源提交。第二阶段没有声称重新跑过全部真实浏览器场景；第一阶段的浏览器结果保留，当前功能变更由新增回归与真实 HTTP 链路复验。

### 部署与升级边界

- 单一数据库只允许一个后端进程，不支持 `--workers > 1`；第二进程明确启动失败。OS 锁随进程退出释放，新进程方可恢复旧任务。同进程多个容器共享锁，但 R11 的多容器读取快照问题仍未修复。
- 生产需显式清空 BUYCARE_DEV_USER_ID，配置至少 32 字节随机 BUYCARE_SESSION_SECRET，完成可信身份接入、HttpOnly/Secure/SameSite 与 Origin 配置。没有新增登录/签发 HTTP 接口；签名 cookie 的可信签发 helper 仅供服务端身份接入。签名不加密身份，无单会话撤销能力；生产接入与配置须独立验收。
- 内部 attempt token 迁移在写事务中检查并自动补列，保留旧数据，多个同进程容器并发升级也只迁移一次。修复前无 token 的 in_progress 可能已有业务提交，409 明确要求先核对资料；不能直接删除占位再盲目重试。新增回归验证重复初始化、并发升级和旧记录保留。
- 文件与数据库跨介质无法在硬终止时自动变成同一物理事务；本次验证普通异常/最终提交失败的补偿、业务幂等原子性和任务重启恢复。硬终止的孤儿文件维护仍属后续运维验收，不能宣称文件系统也具有数据库事务原子性。

### 是否可以冻结

**High 修复阶段可以验收完成；正式比赛交付版本仍不建议冻结。** 剩余 11 项 Medium 与 3 项 Low 不是本轮新制造的问题，也没有因 High 全部关闭而消失。

下一批优先处理：R06/R07 输入和错误边界、R13/R14 AI 候选与默认多凭证、R16 官方检查命令配置；再完成 R17 契约生成文档、R15 悬挂请求恢复和 R09 上传资源边界。真实生产身份接入、外部 OCR/LLM 与部署配置另行验收。R12 可按是否交付独立 CLI 路径确定批次，R11 按明确的单容器运行范围评估；这些范围必须写进交付说明。

本阶段最终结论：**5 项 High 均已修复，每项均有回归证据；后端与核心测试、前端 lint/build 通过；保持现有架构和 API 契约；暂不建议正式冻结。**

### 最终项目验收：剩余问题修复与文件整理

本节替代上文第二阶段的冻结结论。用户进一步授权最终测试和完善后，完成以下收敛；没有制作 Docker，也未移动源代码、设计文件、Git 元数据或用户运行资料。

| 编号与初审等级 | 当前处理与回归证据 |
| --- | --- |
| R01–R05 / High | 已关闭；签名会话、事务幂等、进程锁/任务恢复、原件完整性及前端类型回归均保留，最终全量再次通过 |
| R06 / Medium | 已关闭；JSON revision 只允许正整数，拒绝 bool/float/string；PATCH 禁止空对象和字符串字段显式 null；multipart revision 有界 ASCII 数字；混合空白/BOM 文本修剪，空名称在各写入口拒绝。`backend/tests/test_api_boundaries.py` |
| R07 / Medium | 已关闭；纯 ASGI 请求上下文为正常及异常响应设置安全 requestId 和 X-Request-Id，限制恶意/超长输入；500 也保留 CORS 头。相同 API 边界测试 |
| R08 / Medium | 已关闭；任务和未知异常使用安全消息；日志仅输出随机诊断 ID/异常类型，无任意异常原文或 traceback，并阻止异常透传到 Uvicorn 日志。API 边界及 High 任务测试 |
| R09 / Medium | 已关闭已证实资源边界；总 body=max_image_bytes+64KiB，分块与 Content-Length 都受限；读取 max+1，失败立即关闭临时文件，解码/哈希/数据库在线程执行。API 边界测试及实际事件循环心跳检查 |
| R10 / Medium | 已关闭；整个保存纳入补偿，嵌套事务最终回滚清理本次新文件。High 幂等测试；硬终止孤儿维护仍属运维边界 |
| R11 / Medium | 已关闭；正常多条 SELECT 使用显式读事务/WAL 快照，活跃写事务继续复用连接。`backend/tests/test_read_snapshots.py` 两个真实交错用例 |
| R12 / Medium | 已关闭；核心确认使用 OS/线程锁与原子持久化 intent，固定同次确认 ID/版本/时间；同草稿失败重试补全 review/dossier/deadline，拒绝变更意图和旧版本覆盖。`tests/integration/test_confirm_recovery.py` 包括真实子进程中断恢复；不自动处理历史无 intent 数据 |
| R13 / Medium | 已关闭；归一化引用必须非空（含 U+FEFF/BOM），文本及引用统一处理混合首尾空白/BOM；UTF-16 与最终候选类型一致，合法零元保留；按 Decimal 系数/指数精确构造分，拒绝非零分以下尾数/非有限数/极端指数，不受全局舍入精度影响。核心 extraction 和 backend AI 回归 |
| R14 / Medium | 已关闭；来源按 (evidenceId, blockId) 索引，重复输入去重，同文件重复块明确拒绝；1/2/5 图回归及中文双凭证浏览器闭环通过 |
| R15 / Medium | 已关闭原无限锁住故障；连接及响应体完整等待有 30/90 秒上限，取消和迟到响应有回归；当前操作保留幂等键/快照，不自动重试写请求。`frontend/scripts/http-resilience-check.mjs`；完整刷新持久恢复仍未实现，保留限制 |
| R16 / Medium | 已关闭；两个独立 lifecycle 入口自行设置 API 模式并断言；官方 extraction/export 命令全链通过 |
| R17 / Medium | 已关闭；真实 APIKeyCookie security、统一错误模型/状态、operationId 和二进制 MIME 声明来自运行 FastAPI 路由；无伪造后处理 spec，冻结契约文件不变。OpenAPI 与 API 边界测试 |
| R18 / Low | 已关闭；解析 Retry-After 秒数/HTTP 日期，同方法与路径在等待期拒绝过早重试，HTTPException 保留响应头。前端 resilience 与 backend API 边界测试 |
| R19 / Low | 已关闭；新增统一 UTC 日历供录入、确认和存储校验，早期年份一致。`frontend/scripts/calendar-check.mjs` 13 项及已有 validate/storage 回归 |
| R20 / Low | router 的业务与基础设施偏移已修复，日期/文件归属读取/health 归 Application，并扩展 HTTP router 和核心依赖测试；旧 EvidenceService 图片 IO 及单体具体依赖为明示接受范围，没有全面 ports 重构 |

文件整理前的最终验收为核心 **163 passed**（上阶段 138 + 新增 25），后端 **243 passed**（上阶段 144 + API 边界 44、AI 候选 53、读快照 2）。前端 lint/build 和全部脚本 **638 项断言**通过，真实 HTTP **18 项**通过，BOM 补丁后再次通过闭环，并另验真实 HTTP 空名称拒绝、数量不变和合法文本修剪。本次浏览器验证不依赖第一阶段记录：中文名称/金额刷新、多凭证上传和原图、AI 不覆盖人工草稿、人工确认、409 保留草稿及另一客户端字段、实际 ZIP 下载与逐原件 hash/大小、502 失败无本地回退均已复验。

金额最终探针曾确认 28 位 Decimal 全局精度可把非零分以下尾数舍入成合法分、把极小指数映为零，极大指数抛 Overflow；最后补精确系数检查及低/正常 context 回归，再重跑全部后端。ZIP 金额是明确标注单位的整数分，浏览器 0.29 元对应 HTML 29 分；没有将单位表示差异误报为业务问题。

最后只读复核还确认了 U+FEFF/BOM 在 Python/JavaScript 空白规则中的差异。补丁统一 API 文本与候选的首尾修剪，并扩展核心来源归一化；新增 4 条真实 API 和 17 条真实管线回归，覆盖仅 BOM 名称/引用/文本、任意混合首尾空白以及合法内部字符保留。此后重新执行全部核心、后端和真实 HTTP 检查，上述数字为最终结果。

**新增 D01：开发依赖公告（项目暴露评估 Medium，上游公告 High）。** npm 完整 audit 的 4 个 High 条目归因于同一个 braces 递归 glob 栈耗尽问题，经 eslint-config/fast-glob/micromatch 引入；生产依赖 audit 为 0，上游暂无补丁。当前工具输入为可信仓库 glob，未发现业务 API 输入可达。保留可信检查输入，待补丁后更新复验，不运行强制 audit fix。[GHSA-vfj7-8cjw-p6xm 官方公告](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm)。

项目整理增加统一 README 与 `scripts/verify-project.ps1`，并补忽略规则。完整交付必须包含父级核心包和 pyproject，单打包已有 Git 子目录不足以启动。核心 `confirmation-intents` 与锁是恢复数据，不能当作缓存删除。测试依赖、样本库与浏览器样本保留在临时目录，未混入源码。

**最终判断：本地、单后端进程、fake provider 的比赛演示范围可以冻结候选；该范围没有尚未修复的 Critical/High 或必须先解决的运行阻塞。** 真实云模型/生产可信身份未验证、完整刷新后的未知写操作与导出任务恢复、开发依赖未有补丁及跨介质硬终止维护列为明确交付边界。若比赛要求外部真实 AI 或公网用户系统，先验收这部分再宣布正式交付。Docker 继续等待用户命令。

### 后续文件整理与 OCR 实况核查

按用户进一步指令归档 38 个历史文件，移动前后 SHA-256 全部一致；当前源码、核心契约、API 契约、品牌素材、IDE 环境和持久化数据保留。已更新活动入口和历史引用，详见 [文件整理记录](project_cleanup_report.md)。

当前有效 OCR/提取为 fake，项目环境未安装 PaddleOCR/PaddlePaddle，也未配置 DeepSeek 密钥；fake OCR 忽略图片像素，因此先前测试只证明演示流程。**本地 PaddleOCR 不需要云 OCR API Key；DeepSeek 结构化提取需要服务端 Key。** 真实依赖、模型加载、识别准确率和外部提取仍未验收，见 [OCR 实况](ocr_status.md)。

新增 O01 / Medium（已修复）：`src/buycare/adapters/ocr/paddle.py` 将新结构的识别文本与未过滤检测框 dt_polys 配对，隔离的官方结构探针得到错误位置；数组字段使用 `or` 也不适合 NumPy。已优先读取 rec_polys，缺失/None 才回退，并避免数组布尔判断。新增 14 项适配器回归，不改构造/识别入口和业务 API；未安装 SDK、下载模型或调用收费服务。补丁后核心全量 **177 passed in 1.54s**，后端 **243 passed in 10.07s**。源码以外的归档不影响现有前端运行，前端代码及锁文件未因本次整理变化。

### 后续 API OCR 接入与最终复验

用户选择云端方案后，默认 OCR 改为 `deepseek_vision`，使用官方支持图像输入的 `deepseek-flash`；OCR 和 DeepSeek 字段提取共用后端 `.env` 中的 Key。普通安装无需 Paddle 或模型下载，旧本地适配器仅保留显式兼容入口。前端只增加图片发往云端和对照原件核对提示，没有密钥录入或浏览器存储。

本机 `.env` 初始化时用空 Key，收尾只检查到字段已有值，保留已有配置并确认被 Git 忽略；不输出密钥，也未验证该值有效性。隔离的空 Key 场景验收显式覆写环境为空，未调用收费服务。

新增适配器 108、核心配置 5、HTTP 集成 15 项回归，共 128 项；最终核心 **290 passed**、后端 **258 passed in 13.34s**，前端 lint/build 通过。检查真实图像格式、中文路径、有界读写、严格 JSON/完成状态、源文件引用、安全错误、缺 Key 明确 503 与不回退 fake，成功及失败不直接修改 Item。另有 3 项空行保活/期限内成功/迟到结果拒绝回归；同步 HTTP 阻塞读取可能等当前 I/O 超时才返回，不保证精确 30 秒强制中断或取消远端处理。

真实本机 HTTP/浏览器验证空 Key 时可人工保存和上传中文凭证，开始提取显示未配置，0.29 元、名称及所选文件保留，requestId 与响应头一致；没有进行真实收费调用。视觉接口没有可信逐行框，适配器使用全图框、score=0；来源匹配只验证 OCR 文本，不保证转写准确，人工核对仍必要。官方能力和配置详见 [OCR 说明](ocr_status.md)。

**当前结论：代码候选可冻结，未发现新增必须修复的 Critical/High；真实云端识别、额度和耗时待填 Key 验证后再宣布完整 AI 功能交付。** 生产身份及原有运维边界继续保留，Docker 等待命令。

### 2026-10-20 名称/规格与删除功能复验

修复旧提示允许名称与 SKU 重复、清晰颜色/短型号/独立属性被过滤，并将规格缺失提示统一为“无法提取规格信息，请手动填入”。新增单票及整件物品删除，保留现有正常接口字段，补充 revision/幂等、失败补偿、真实进程中断、旧缓存不得复活条目、相关原件和 ZIP 清理等回归。独立复核发现的同根暂存恢复及未登记 ZIP 残留两项边界均已修复。

最终后端 **965 passed**、启动 **8 passed**、前端 **824 passed**；lint、两份 TypeScript 检查和 API 模式生产构建通过。真实云端与浏览器采用合成凭证，名称/规格、政策显示、确认保存和刷新，以及两种删除均通过；私人订单未重新上传、真实用户资料未参与删除。完整范围、证据和继续真实测试的方法见 [规格与删除功能验收](ocr_spec_and_delete_report.md)。这些结果不替代其他低清或多商品订单的人工核对，历史未解决边界继续保留。
