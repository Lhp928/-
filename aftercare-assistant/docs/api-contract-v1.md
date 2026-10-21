# 售后有据：前后端接口交付说明 v1

日期：2026-10-11。后端：Python / FastAPI。配套机器文档：`openapi-v1.json`。

**状态：负责人制定的待实现接口契约，可据此并行开发；不是现有后端已经实现的接口。** 目前前端使用 Pinia + localStorage，B2 仍在收尾。本文件不修改已有前端，不要求等待所有接口完成后再联调。

## 1. 先交付什么

| 批次 | 范围 | 交付结果 |
|---|---|---|
| P0，先做 | 健康检查；物品列表、新增、详情、修改 | 前端能真实录入、刷新读取、查看和修改一条物品 |
| P1，随后 | 图片凭证上传/查看；AI 提取任务；人工核对 | 上传图片 → 提取候选信息及原文依据 → 用户确认入库 |
| P2，最后 | 证据 ZIP 导出任务与下载 | 原始图片、档案说明、时间线和清单打包下载 |

本期不做订单平台同步、支付、短信/微信推送、复杂权限、PDF 输入、自动维权或法律判断。AI 提取结果不能自动覆盖档案，也不能直接标记“已核对”。

今晚前端目标：收尾 B2；完成添加/修改表单、列表和详情闭环；随后完成上传与核对页面的状态和 API 适配。接口未接通的入口显示明确说明，不伪造识别、上传或保存成功。整体前端完成时间仍取决于实际实现与联调，不能只以页面数量认定完成。

## 2. 通用约定

- 基础路径 `/api/v1`，本地后端约定 `http://127.0.0.1:8000`。前端通过 Vite 代理 `/api`，部署优先使用同源反向代理。
- JSON 字段统一 camelCase；FastAPI/Pydantic 内部可以 snake_case，但请求和响应必须使用本文名称。
- JSON 请求为 `application/json`；文件上传为 `multipart/form-data`；下载返回二进制。
- 所有 ID 为不透明字符串；前端不得解析其格式或自己生成服务端资源 ID。
- 金额为人民币整数分：`null` 表示未知，`0` 是有效金额。允许范围 0–99,999,999，拒绝字符串、布尔值、小数、NaN/Infinity；不以 Python 的隐式类型转换放过非法输入。
- 购买/截止日期为 `YYYY-MM-DD` 或 null；日期须实际存在。购买日期不得晚于 Asia/Shanghai 当天，截止日期可在未来。时间戳使用带时区的 RFC 3339 字符串，统一输出 UTC `Z`。
- 文本先 trim，长度按 UTF-16 code unit 计算，以兼容当前前端 JavaScript 的 `.length`；正常中文每字为 1，补充平面字符如部分 emoji 为 2。字符串内容以纯文本处理。
- POST 创建物品、上传、创建识别任务、确认和创建导出任务必须带 `Idempotency-Key`（UUID 字符串）。同用户、同方法、同路径、同 key 的相同请求，24 小时内返回原结果；不同请求返回 409 `IDEMPOTENCY_CONFLICT`。并发占位与写入要原子化。仅保留成功结果；进行中的同 key 返回 409 `REQUEST_IN_PROGRESS`。验证/执行失败后允许同 key 重试。
- 对涉及既有物品的写操作，携带 `expectedRevision`。服务端在事务中比较并更新 revision；不匹配返回 409 `REVISION_CONFLICT`。重试同一成功请求时先判定幂等记录，不得因旧 revision 拒绝已完成请求。
- API 运行模式不自动初始化合成样本。演示种子数据须由后端显式导入并标记 `source: sample`；空列表就是空列表。

### 2.1 访问范围

业务接口按当前会话所属用户隔离，文件、识别任务、导出任务同样校验归属。不暴露模型密钥、磁盘路径或公开永久文件地址。

OpenAPI 预留 HttpOnly 会话 cookie `aftercare_session`。登录/会话签发入口不属于 P0，本地联调可在仅监听 loopback 的开发模式中注入固定测试用户；这个绕过只能用于隔离的合成数据环境。公开部署真实资料前必须提供会话签发、过期处理和所有权校验。前端请求使用 credentials，跨域联调时后端仅允许明确的前端 origin；使用 cookie 的写请求还需校验 Origin。不要把后端模型密钥放入 VITE 环境变量。

### 2.2 成功和失败响应

除文件下载外，成功统一为：

```json
{"data": {"id": "item_demo"}, "requestId": "req_demo"}
```

失败必须返回相应 HTTP 状态码，不能总是 200：

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "请修正表单错误",
    "fieldErrors": {"purchaseDate": "购买日期不能是未来日期"},
    "details": {}
  },
  "requestId": "req_demo"
}
```

`fieldErrors` 和 `details` 无内容时为 `{}`，不是 null。FastAPI 默认的 `detail: [...]` 验证响应必须通过异常处理器转成上述结构。服务端未知异常返回通用信息与 requestId，不输出堆栈。

| HTTP | code 示例 | 前端处理 |
|---|---|---|
| 400 | BAD_REQUEST | 显示请求格式错误 |
| 401 | UNAUTHENTICATED | 提示会话失效，保留未提交草稿 |
| 404 | NOT_FOUND | 不存在或不属于当前用户的资源统一返回此状态 |
| 409 | REVISION_CONFLICT | 保留草稿，重新读取详情后由用户决定，不自动覆盖 |
| 409 | IDEMPOTENCY_CONFLICT / REQUEST_IN_PROGRESS | 保留输入；进行中请求使用同 key 重试 |
| 409 | JOB_IN_PROGRESS / ITEM_LIMIT_REACHED | 显示说明；活动任务 ID 放在 details.jobId |
| 410 | EXPORT_EXPIRED | 重新申请导出 |
| 413 / 415 | FILE_TOO_LARGE / UNSUPPORTED_FILE_TYPE | 提示更换文件 |
| 422 | VALIDATION_ERROR | 按字段就近显示错误 |
| 429 | RATE_LIMITED | 按 Retry-After（秒）后重试，不循环轰炸 |
| 503 | AI_UNAVAILABLE | 服务未配置/不可用，不生成模拟成功结果 |
| 500 | INTERNAL_ERROR | 提示失败，可携带 requestId 反馈 |

## 3. 数据模型与前端映射

### 3.1 Item：完整物品档案

完整、可校验字段定义见 OpenAPI 的 `Item`。所有响应字段均存在，无内容按下表使用空串、null 或空数组。

| 字段 | 类型/含义 |
|---|---|
| id | 服务端生成字符串 |
| name | trim 后 1–60 字符 |
| model / merchant | 字符串，最多 60 字符，可为 `""` |
| category | 新增/修改限定 未分类、数码、家电、家居、其他；旧合成样本允许层级文案 |
| priceInCents | 整数分或 null |
| purchaseDate | ISO 日期或 null |
| status | pending / confirmed；confirmed 仅表示用户核对，不等于完整、真实或法律核验 |
| source | manual / sample；先手动创建再应用 AI 建议，仍为 manual，AI 来源另存于识别任务 |
| missing | 字符串，本期默认 `""`，不能凭空生成缺失结论 |
| quote | 商家承诺原文/用户录入内容，最多 500 字符，未知 `""` |
| duration | 时长原文，最多 120 字符；未知 `""`，不据此自动算截止日期 |
| deadline | 已明确记录的截止日期，ISO 或 null；新增默认 null |
| icon / art | 兼容现有枚举；手动新增固定 package / generic |
| files | EvidenceFile 数组，未知/无文件 `[]` |
| events | TimelineEvent 数组，无实际事件 `[]` |
| revision | 从 1 开始的正整数；档案字段修改、上传、核对均递增；只读查询和 AI 候选提取不递增 |
| createdAt / updatedAt | UTC 时间戳 |

新建默认：pending、manual、package、generic；missing/quote/duration 默认空串，deadline 为 null，files/events 为 `[]`。名称外的字段允许缺省，默认值见请求模型。禁止请求端设置 id/source/status/files/events/revision/icon/art 等只读字段，未知字段返回 422。

服务端不得信任浏览器 localStorage 的样本或数据来源声明。迁移本地数据不在一期范围内，不自动批量上传。

### 3.2 EvidenceFile / TimelineEvent

EvidenceFile：`id/name/kind/mimeType/sizeBytes/sha256/uploadedAt`。kind 为 receipt、warranty、chat、screenshot。内容通过鉴权接口获取，不把图片 base64 放进 Item。

TimelineEvent：`id/date/title/note`。date 是实际业务操作在 Asia/Shanghai 的日期。仅记录确实发生的上传、档案修改、用户核对；不得将“用户核对”写成“商家确认”。手动新建的 events 仍为空。后台日志如有 created 事件，不必直接映射到展示时间线。

### 3.3 前端适配点（后续开发，不在本次修改代码）

| 当前前端 | API 约定 / 适配方式 |
|---|---|
| 草稿 price/date | 提交前映射为 priceInCents/purchaseDate；严格十进制转整数分，不用浮点金额直接请求 |
| 字段错误 price/date | 将 API 的 priceInCents/purchaseDate 映射回输入框；confirm 的 fields 前缀也要去掉 |
| deadline 样本为中文文案 | API 必须 ISO；在 API→视图转换时格式化，保留原始 DTO 供编辑/提交，不能把中文再发回 API |
| 本地 Item 没有 revision | 新建 API DTO 类型，保存服务端 revision 并提交 expectedRevision，不能随意填 1 |
| files 只有 id/name/kind | 展示可继续使用这些字段，原始 DTO 保留文件元信息 |
| events 没有 id | 接入后使用服务端事件 id 为列表 key |
| localStorage 保存 | API 模式下以服务端为准，写成功后更新 Pinia；失败不能回退到本地并宣称云端已保存 |
| 搜索/筛选来自路由 | 一期 GET /items 获取完整集合，继续在工作区派生筛选；不要另建一份列表状态 |
| 合成数据文案 | 按 source 区分，凭证、时间线和页脚不能把真实录入统称为合成样本 |

## 4. 接口清单

所有路径均以 `/api/v1` 开头；详细请求/响应 schema 和例子见 OpenAPI。

| 优先级 | 方法与路径 | 成功状态 | 用途 |
|---|---|---|---|
| P0 | GET /health | 200 | 进程和数据库是否可用；无会话要求 |
| P0 | GET /items | 200 | 当前用户全部物品，包含全局状态计数 |
| P0 | POST /items | 201 | 手动新建 |
| P0 | GET /items/{itemId} | 200 | 完整详情 |
| P0 | PATCH /items/{itemId} | 200 | 修改基础字段 |
| P1 | POST /items/{itemId}/files | 201 | 上传单张图片，并返回更新后的 Item |
| P1 | GET /items/{itemId}/files/{fileId}/content | 200 | 查看/下载原文件 |
| P1 | POST /items/{itemId}/extractions | 202 | 创建 AI 提取任务 |
| P1 | GET /extractions/{jobId} | 200 | 查询提取状态/结果 |
| P1 | POST /items/{itemId}/confirm | 200 | 用户核对字段并明确确认 |
| P2 | POST /items/{itemId}/exports | 202 | 创建证据 ZIP 导出任务 |
| P2 | GET /exports/{jobId} | 200 | 查询导出状态 |
| P2 | GET /exports/{jobId}/content | 200 | 下载 ZIP |

### 4.1 P0 基础接口

GET /health：返回 `data.status: ok` 和 `data.database: ok`；数据库不可用返回 503。此接口不探测模型余额或暴露配置。

GET /items：返回 `data.items` 完整数组和 `data.counts: {all,pending,confirmed}`。一期不分页、不接收搜索参数，最多允许每个用户创建 500 件；达到上限 POST 返回 ITEM_LIMIT_REACHED，不能静默截断列表。排序：purchaseDate 降序、null 最后；相同日期按 createdAt 升序、再按 id 升序。counts 对应返回的全部物品。无数据返回空数组和三个 0。

POST /items 的完整示例（其他可选字段缺省等同示例默认值）：

```json
{
  "name": "阅读台灯",
  "model": "",
  "category": "家居",
  "merchant": "",
  "priceInCents": 32900,
  "purchaseDate": "2026-10-01",
  "quote": ""
}
```

GET 详情和 POST/PATCH 的成功 data 都是完整 Item，便于前端替换 store 中对应记录。

PATCH 请求包含 `expectedRevision` 和非空 `changes`，只支持上述七个基础字段。缺省字段保持原值；null 只允许金额/日期，不得用 null 清空字符串；字符串使用 `""`。实际有字段变化时状态设 pending，revision +1，并增加“修改档案”事件；无变化返回原 Item，不增加事件或 revision。修改不是核对。

```json
{"expectedRevision":1,"changes":{"merchant":"木白家居","priceInCents":null}}
```

### 4.2 上传与原图

POST /items/{itemId}/files 的 multipart 字段：`file`（单文件）、`kind`、`expectedRevision`（表单中的十进制正整数字符串）。Idempotency-Key 放请求头。

一期仅接受 JPEG、PNG、WebP；每个文件最大 **10 MiB = 10,485,760 bytes**。服务端校验实际类型并拒绝损坏图片，不能只相信扩展名。kind 与现有枚举一致。上传成功须文件落盘/对象存储成功、数据库元信息事务成功后返回 `data: {file, item}`；失败不新增凭证/事件，不改变 revision。需要清理本次失败产生的孤立临时文件，不能删除原有资料。

新文件使 item.status 变 pending、revision +1，增加实际“上传凭证”事件。原文件保持不变，OCR 可生成内部衍生图，不能替换原证据。重复同一上传通过幂等键避免重复记录，上传指纹包含文件字节哈希、原始文件名、kind 和 expectedRevision。

GET content：默认 inline；`?download=true` 时 attachment。返回正确 MIME、Content-Disposition、X-Content-Type-Options: nosniff、Cache-Control: private, no-store。路径中的 itemId/fileId 必须匹配且属于当前用户，不允许客户端传服务器磁盘路径。

### 4.3 AI 提取任务

先创建物品，再上传凭证，然后发起识别；一期不做“无物品先上传”。请求：

```json
{"expectedRevision":2,"fileIds":["file_demo"]}
```

每次选择 1–5 个不同 fileId，全部属于该物品。任务固定当前 item revision 和文件快照。已有 queued/processing 提取任务时返回 409 JOB_IN_PROGRESS，details.jobId 指向该任务。启动前就知道服务未配置，返回 503 AI_UNAVAILABLE；已入队后失败则在任务中表示，不伪造成功候选。

返回和查询 data 都是 ExtractionJob：`id/itemId/itemRevision/status/result/error/createdAt/updatedAt`。状态为 queued → processing → succeeded 或 failed；result 仅 succeeded 时非 null，error 仅 failed 时非 null。后台重启不能永远停在 processing；一期可将被中断任务标为 failed / WORKER_RESTARTED，允许用户重新发起。

result 包含 `fields`、`warnings`。fields 固定九个键：name/model/category/merchant/priceInCents/purchaseDate/quote/duration/deadline。每个键为 `{value, evidence}`：无可信结果 value=null、evidence=[]；有值时 evidence 至少一条 `{fileId, quote}`，quote 为图中提取的对应原文（1–500 字符）。不得把模型解释当原文。字符串长度、分类、整数分和日期规则与最终字段一致。

例如 `priceInCents: {value:32900, evidence:[{fileId:"file_demo", quote:"实付款 ¥329.00"}]}`。姓名、电话等不需要的内容不进入候选字段。不要向前端伪造百分比置信度。

deadline 仅在凭证明确出现截止日期时提取；只有“保修 12 个月”时填 duration，deadline 保持 null。不根据购买日自动推算。识别任务只保存候选，不改变 Item 的任何字段、status 或 revision。AI 输出必须经过服务器结构和语义校验，再成为候选。

前端每 2 秒轮询，仅在任务页面可见时进行，离开页面停止；终态停止。等待超过 120 秒显示“仍在处理，可稍后查看”，不把客户端等待超时改成服务器 failed。重新提交失败任务使用新 Idempotency-Key，不覆盖旧任务。

### 4.4 人工核对

POST /items/{itemId}/confirm 请求包含：

- expectedRevision：当前详情版本。
- fields：用户最终确认的完整九个字段；name 必填，其余规则同上；金额/日期未知为 null，可选文本未知为空串。
- extractionJobId：没有使用提取任务时为 null；否则必须是同物品已成功的任务。
- usedSuggestionFields：明确采用且保留原值的 AI 字段名数组，默认 []。非空时必须提供 extractionJobId，服务端核对值与任务候选完全一致且带原文依据；修改过的字段按用户录入处理，不继承 AI 原文归因。

若提取任务的 itemRevision 与 expectedRevision 不一致，返回 409 REVISION_CONFLICT，用户重新识别或改为手动核对，不能悄悄使用过期任务。表单显示确认范围和未知字段；点击明确“确认信息”后才发送。

事务成功后更新字段、status=confirmed、revision+1，记录“用户核对信息”，返回完整 Item。confirmed 允许仍有未知字段，不宣称商家已承诺、证据已鉴真或法律结论已核实。上传新凭证或修改基础字段会重新变为 pending。

### 4.5 导出证据包

POST /items/{itemId}/exports：`{"expectedRevision":3,"format":"zip"}`。创建时冻结该 revision 的字段、事件和原文件列表；生成期间物品变化不影响这个快照。每物品至多一个活动导出任务，多次新 key 申请返回 JOB_IN_PROGRESS。

任务 data：`id/itemId/itemRevision/status/error/createdAt/updatedAt/expiresAt`，状态同识别任务；成功时 expiresAt 为创建下载产物后 24 小时的 UTC 时间戳，其他状态为 null。

ZIP 包含 `report.html`（UTF-8 档案说明和真实事件时间线）、`manifest.json`（文件名、原始显示名、SHA-256、字节数）、`evidence/{fileId}.{ext}` 原文件。报告中对用户内容进行 HTML 转义，不运行外部脚本；只打包属于该快照的文件，路径不能由上传文件名直接决定。无凭证也可导出说明，但明确注明“未附原始凭证”。本期不生成 PDF、不作法律有效性保证。

下载未完成任务返回 409 EXPORT_NOT_READY；失败任务下载返回同错误；过期返回 410 EXPORT_EXPIRED。成功返回 application/zip 二进制和 attachment 文件名；JSON 错误仍为通用错误结构。前端不能把 JSON 错误保存为 .zip。

## 5. FastAPI 后端落地建议

先用单体服务，不为本次比赛引入微服务。可用 SQLite 加本地私有文件目录完成本机联调；数据库和文件目录都必须持久化，不能放临时目录。部署时再决定是否换托管数据库/对象存储，HTTP 契约保持不变。

```text
backend/
├── app/
│   ├── main.py                # 创建应用、注册路由/异常处理/生命周期
│   ├── api/                   # HTTP 参数、会话依赖、调用 service；不写业务规则
│   ├── schemas/               # Pydantic 请求/响应模型；camelCase 别名、严格验证
│   ├── services/              # 物品、凭证、核对、任务、导出业务与事务边界
│   ├── repositories/          # 数据库读写；不依赖 HTTP
│   ├── models/                # 持久化模型
│   ├── integrations/          # OCR/模型供应商适配；密钥只在服务器
│   ├── jobs/                  # 调用 services 执行任务；不复制规则
│   └── core/                  # 配置、错误、会话、文件存储适配
├── migrations/                # 数据库结构变更
├── tests/                     # 真实 service/API 测试，模型和文件 I/O 使用替身
├── .env.example               # 变量名称与非敏感示例，不含真实密钥
└── README.md                  # 启动、数据库初始化、测试、联调说明
```

依赖方向 api/jobs → services → repositories/integrations；schemas/core 为通用基础，禁止 repository 回调路由。数据库至少覆盖 items、evidence_files、timeline_events、extraction_jobs、export_jobs、idempotency_records；文件关系和 job 均保留 owner_id，写操作使用事务。

FastAPI 文件上传使用 UploadFile + Form，不能同时把文件当 multipart 又期待普通 JSON body。后台执行可以从小规模 BackgroundTasks 起步，但任务状态须写数据库，进程退出后的恢复策略按 4.3 执行。耗时本地 OCR 不阻塞事件循环；需要扩展时再替换任务执行器，不改前端轮询接口。

官方参考：[文件上传](https://fastapi.tiangolo.com/tutorial/request-files/)、[后台任务](https://fastapi.tiangolo.com/tutorial/background-tasks/)、[异常处理](https://fastapi.tiangolo.com/tutorial/handling-errors/)。以上架构和业务行为为本项目约定，不是 FastAPI 默认提供的功能。

## 6. 前后端联调与验收顺序

1. 后端先提供 P0 的运行地址、启动命令和实际 OpenAPI；不要等待 AI 模块。
2. 前端服务增加显式 local/api 两种适配，页面仍通过 composable/store/service 调用；切换模式清楚标识，不混合本地和远程档案。默认模式在联调任务中再指定。
3. 联调一条人工物品：新增返回 201 → 详情 → 列表 → 刷新 → 修改；金额 null/0 分别验证，失败保留草稿，旧 revision 修改返回 409。
4. 上传真实的合成测试图片，检查请求大小/类型失败、文件归属、同 key 重试不重复。
5. 识别任务成功/失败/超时，结果没有自动写 Item；每个采用字段可查原文，人工确认后才变 confirmed。
6. 导出使用确认后的 revision；ZIP 能打开，文件 SHA-256 匹配原文件，中文报告可读。
7. 后端至少检查：未知字段拒绝、严格整数分、坏日期、跨用户资源不可读、写失败不出现半条记录、幂等/版本冲突、任务重启恢复、模型响应不合法。测试导入实际代码，不复制业务逻辑。

本次文档只定义契约。后端完成每批后交付实际示例响应与运行方式；双方如需变更字段，先同步本说明与 OpenAPI，再改实现。今晚优先完成可联调的闭环，不把所有 P1/P2 的页面存在误称为全部接口已接通。

## 7. 可直接交给后端开发者的第一批任务

```text
使用 Python / FastAPI 实现售后有据后端，先交付 P0。
先阅读 docs/api-contract-v1.md 和 docs/openapi-v1.json。

本批只实现 GET /health、GET/POST /items、GET/PATCH /items/{itemId}。
保持约定的 JSON 字段、默认值、错误结构、revision 和新增幂等行为。
采用持久化数据库；先用 SQLite 即可。只在隔离的本机开发模式注入测试用户。
不要自动向数据库填入四条前端样本，不实现模型、上传、导出或复杂登录系统。
不修改 frontend、design 或前端未提交文件。若使用同一仓库，通过独立工作目录/分支开发，
不要在前端工作目录直接切换分支。

交付可运行代码、.env.example、数据库初始化方式和 README 启动命令。
必须验证：新增后重启仍存在、空列表、null/0 金额、非法日期/字段、版本冲突、
同幂等键重复请求不重复新增、同 key 不同请求返回冲突、数据库失败不产生半条记录。
测试调用真实路由/service，数据库使用隔离测试库；不复制另一套业务实现。
生成实际 OpenAPI，与交付契约核对。用十行左右说明运行方式、检查结果和遗留问题。
完成 P0 就交给前端联调，然后再开始 P1。
```

## 8. 本次文档校验记录

- OpenAPI 为 JSON 格式，3.0.3；11 个路径、13 个 HTTP 操作、23 个 schema。
- 已检查 JSON 可解析、全部本地 `$ref` 可解析、路径参数完整、operationId 唯一、内置请求/响应示例与声明类型一致。
- 尚未执行真实 FastAPI 服务联调，也未用第三方 OpenAPI 验证器进行完整规范验证。服务实现后的自动生成文档仍需与契约对照。

## 9. 本机 OCR API Key 设置（2026-10-15 增补）

本节为用户明确要求的功能增补；原有 11 条路径、13 个操作及其字段保持不变。新增 `/settings/ocr-key`，均位于 `/api/v1` 下，沿用现有成功/错误信封与 `requestId`。增补后共有 12 条路径、16 个操作。

| 方法 | 请求 | 成功响应 `data` |
| --- | --- | --- |
| GET | 无请求体 | `{ "configured": boolean }` |
| PUT | `{ "apiKey": string }` | `{ "configured": true }` |
| DELETE | 无请求体 | `{ "configured": false }` |

三个操作均返回 200 和 `Cache-Control: no-store`；不返回完整密钥、掩码尾号或密钥摘要。PUT 请求体上限为 2048 字节；去除密钥首尾空白后须为 8–512 位可见 ASCII 字符，不限制 `sk-` 前缀。仅保存配置，不调用收费模型，不表示云端已验证该密钥可用。

该设置是本机实例配置：仅 loopback 客户端、loopback Host 与已启用的固定开发用户可操作，生产签名用户模式不开放实例密钥管理。PUT/DELETE 必须携带可信 `Origin`；默认接受本机 5173 前端、后端同源页面，以及显式配置的前端来源。缺失、`null` 或不受信任来源返回 403 `FORBIDDEN`，此限制不依赖全局 `BUYCARE_ENFORCE_ORIGIN` 开关。GET 可不带 Origin，但仍执行本机与开发模式权限检查。

后端私有 `.env` 是界面管理密钥的唯一持久位置。保存使用同目录临时文件与原子替换，保留其它配置；替换或删除时移除全部同名 `BUYCARE_DEEPSEEK_API_KEY` 赋值，包括 `export`、重复行及带引号多行值，并清理本组件因异常中断遗留的私有临时副本。密钥不会写入数据库、业务档案、浏览器持久存储或日志。配置文件内容局部合并，不把文件密钥注入进程环境变量；密钥按字面值读取（包括 `${...}`），不执行变量插值，因此保存的值不会在重启时改变，删除后也不会从旧进程值恢复。

保存后更新运行时 OCR/提取提供方；删除后清除当前密钥与云端提供方，新任务返回原有 503 `AI_UNAVAILABLE`，尚未开始识别的旧任务失败且不改 Item。已取得提供方快照的运行中任务可完成，已发送的云请求无法撤回。显式 fake 模式仅用于合成测试，不代表真实 OCR 可用。

若系统环境变量显式提供了该密钥（包括空值），界面 PUT/DELETE 返回 409 `KEY_MANAGED_EXTERNALLY`，避免声称删除成功却在重启后恢复；需要操作方移除该环境变量并重启。未提供可管理配置文件的自定义启动方式返回 409 `KEY_STORAGE_UNAVAILABLE`。非法值返回 422 `VALIDATION_ERROR`，过大请求返回 413 `REQUEST_TOO_LARGE`，原子保存失败返回安全的 500 `INTERNAL_ERROR`，保留原配置与运行状态。


## 8. 单张凭证删除（2026-10-20 增补）

此节在既有 v1 路径与字段上追加功能。`DELETE /items/{itemId}/files/{fileId}` 使用 JSON 请求 `{"expectedRevision": 3}`，须携带 UUID `Idempotency-Key` 和当前会话。expectedRevision 必须为 JSON 正整数，禁止字符串、小数、布尔值与 null。同用户、方法、路径和 key 的相同成功请求重放原 200；相同 key 不同请求为 409 IDEMPOTENCY_CONFLICT，进行中为 409 REQUEST_IN_PROGRESS。执行失败可用原 key 重试。

成功返回 `{"data":{"deletedFileId":"file_demo","item":完整Item},"requestId":"req_demo"}`。仅删除该物品的指定上传凭证，保留其他凭证、物品全部已确认字段和 status；revision +1、更新 updatedAt，追加真实“删除凭证”事件。最后一张凭证也可删除，不删除物品。前端以返回的完整 item 更新状态，不在错误时预先移除文件。

物品/文件不存在、跨用户或 fileId 不属于该 itemId 均返回 404 NOT_FOUND。旧 revision 为 409 REVISION_CONFLICT。该物品有 queued/processing 提取或导出任务时为 409 JOB_IN_PROGRESS（details.jobId），待任务结束后再删除。401/403/400/422/429/500 沿用统一错误信封及 requestId。

删除会令引用该凭证的旧提取任务 failed、result=null、error.code=EVIDENCE_REMOVED；包含该原件的旧导出任务同样 failed 且旧 ZIP 不再可下载（409 EVIDENCE_REMOVED）。其他不包含该凭证的历史导出保持有效。须在当前 revision 重新提取/导出。已下载、已在响应传输中的副本不能撤回；用户已核对进档案的信息不会随原件删除而清空。

文件先在同一私有存储目录原子移动到 `.deleting/evidence` 或 `.deleting/exports`，数据库和成功幂等记录一起提交后清理。两种资源的恢复命名空间分开，允许原件和 ZIP 使用同一存储根。任何提交前异常恢复文件并回滚记录、revision、事件及任务失效。启动首进程持锁恢复中断操作：数据库仍引用的文件恢复，已提交删除的暂存清理。提交后磁盘清理失败不伪报业务回滚；私有暂存不对 API 开放，下次启动重试清理。删除缺失原图的坏记录仍可成功。该操作不是磁盘安全擦除，也不删除用户另存的副本。


## 9. 整个物品删除（2026-10-20 增补）

`DELETE /items/{itemId}`，JSON 请求 `{"expectedRevision":3}`，当前会话及 UUID `Idempotency-Key` 必填。expectedRevision 为严格 JSON 正整数。成功 200：`{"data":{"deletedItemId":"item_demo"},"requestId":"req_demo"}`；同 key、同 body 重放原 200，不因物品已不存在而拒绝成功请求的重试。同 key 不同 body 返回 409 IDEMPOTENCY_CONFLICT，进行中返回 409 REQUEST_IN_PROGRESS。

只删除当前用户指定物品以及该物品的全部凭证原件、时间线、提取任务、导出任务和 ZIP。其他物品及其关联资料不变；列表统计反映删除结果。无凭证或原件已缺失的物品也可删除。不存在或跨用户为 404 NOT_FOUND；旧版本为 409 REVISION_CONFLICT；任一 queued/processing 提取或导出任务为 409 JOB_IN_PROGRESS（details.jobId），需任务结束后重试。已删除物品/关联任务的读取为 404。前端先二次确认，成功后移除该项并清理相关缓存，未知网络结果保留原 key/revision 重试。

文件删除沿用第 8 节的同盘私有暂存、最外事务提交清理及启动恢复机制。子表先于物品删除，数据库写入、旧缓存失效和当前删除成功响应一起提交；提交前任一失败恢复原件和 ZIP，回滚所有表及缓存变更。该操作不提供回收站或磁盘安全擦除；已下载或正在传输的副本无法撤回。

删除还会清理旧创建、上传、核对、提取、导出及单凭证删除请求缓存中关联该物品的完整响应正文。为避免旧创建 key 在删除后重新创建物品，保留仅含不透明 key、请求哈希及状态的失效记录；相同旧请求重试返回 **410 RESOURCE_REMOVED**（“相关物品已删除，原请求不能重放”），不同请求复用旧 key 仍为 409 IDEMPOTENCY_CONFLICT。失效记录不因原幂等 TTL 经过而恢复执行。当前整物品删除请求自身仍保留仅含 deletedItemId 的 200 幂等结果；其他物品的创建缓存不失效。此规则为旧写操作增加 410 错误边界，不改变其正常请求、成功 DTO 或其他错误。

删除整物品或单凭证时，也清理所属导出任务在“ZIP 写完、状态登记前”硬中断留下的固定 `jobId.zip`；仅从该物品的真实任务 UUID 和受控导出根定位，不扫描删除其他物品或任意 ZIP。记录路径与固定路径一致时只暂存一次。
