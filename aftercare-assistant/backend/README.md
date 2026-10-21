# 售后有据 · HTTP 后端（backend/app）

按前端接口契约（`/api/v1`）实现的 FastAPI 服务，复用 `src/buycare` 的 OCR、DeepSeek
结构化提取与来源核验，提供物品、图片凭证、人工核对和 ZIP 导出用例。HTTP 服务自行管理
SQLite 仓储与受控文件存储，不会仅凭保修时长自动推算或写入截止日期。

## 目录结构

```
backend/
├── app/
│   ├── api/                    # 路由、依赖、安全上下文、上传入口及错误处理
│   ├── schemas/                # HTTP 请求响应模型（camelCase）
│   ├── application/            # 物品、上传、原件读取、提取、核对、导出及共享业务校验
│   ├── modules/items/          # 物品领域规则（revision / status / 事件）
│   ├── repositories/           # SQLite 仓储
│   ├── integrations/           # OCR/提取提供方、契约映射、图片校验和受控存储
│   ├── jobs/                   # 后台任务入口与单进程所有权
│   ├── core/                   # 配置、错误、时间、会话签名和安全 requestId
│   ├── migrations/             # 随 app 包发布的 SQL
│   └── main.py                 # create_app 工厂
├── src/buycare/                # 核心领域与 OCR/LLM 适配器
├── pyproject.toml              # 独立 Python 包安装配置
└── tests/                      # 路由、边界、事务、并发、进程重启等回归
```

依赖方向为 `API/jobs → application`；application 分别调用 `modules/items` 的纯业务规则、
`repositories` 和 `integrations`。Domain 不依赖 FastAPI 或仓储；router 负责请求解析与响应，
购买日期规则、凭证归属和原件读取由 application 执行。当前采用单体结构，application 可直接
依赖具体仓储、存储类和响应 DTO，没有宣称全部基础设施均经独立 ports 隔离。

核心 CLI 的 JSON 档案与 HTTP 后端的 SQLite 档案是独立数据集合，共享提供方代码不代表
共享档案，也没有自动迁移或双向同步。同时运行两条路径时分别配置数据根目录；相对路径
按各自进程的工作目录解析。

## 运行

本机开发单用户模式支持前端“OCR 设置”：GET/PUT/DELETE `/api/v1/settings/ocr-key`，只回配置状态；保存/删除更新启动时读取的私有 `.env` 及后续任务提供方，不需服务重启。设置接口额外校验 loopback、Host 与写入 Origin；系统环境变量管理时拒绝假删除。保存不验证 Key 有效性或额度；生产模式不开放本机设置。详见 [设置验收](../docs/ocr_import_settings_report.md)。

视觉 OCR 在原文 lines 之外可提供五选项分类建议，经过当前图片、商品引用及多图冲突核验，映射为现有 `fields.category`。型号/规格已通过内部 `product_model` 接通现有 `fields.model`；同块已选 SKU 行也可支撑规格，标题截断不阻止独立提取，数量不进入型号。内部新增为 14 个事实字段，旧 13 字段响应和记录仍兼容。独立政策分组保留退货、价保及条件原文，对外汇入既有 `quote`。HTTP 九字段、API 路径和数据库表结构保持；人工确认前不改业务档案。更新提示词后应重启服务并创建新提取任务。长度、冲突、来源及期限边界和实际云端浏览器证据见 [型号与政策验收](../docs/model_policy_extraction_report.md)。

同日7图批测补充：功率、颜色/版本、独立数量后的短规格以及严格同文件括号续行可提供原文来源；不跨图、不任意拼标题或私密字段。金额要求对应真实实付/合计来源，实付遮挡时不用单价/到手价补齐；“3年全保修”反向语序可识别，保险价保保留明确保险标签。后端852项通过；跨块完整名称和低清错字仍需人工核对，详见同一逐图验收报告。

以下命令在本目录 `backend/` 执行。源码、包元数据和依赖清单都在这里，不使用上级工作区：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

已安装环境可直接执行最后一条。也可在项目根运行 `scripts/start-backend.ps1`，该脚本总是先进入 backend，确保读取本目录 .env 和默认 var，不需要激活环境。当前默认云端 OCR 不安装本地模型；旧 Paddle 模式仅保留为显式可选依赖，不在本次安装范围内。

- 默认 `BUYCARE_OCR_PROVIDER=deepseek_vision`，OCR 模型 `deepseek-flash`；提取 provider 默认 `deepseek`。两段复用 `BUYCARE_DEEPSEEK_API_KEY`，仅保存在后端 `.env`，留空时 `/extractions` 返回现有 `503 AI_UNAVAILABLE`，不会回退 fake。
- `BUYCARE_OCR_TIMEOUT` 默认 30 秒；云端 OCR 不自动重试，超时或远端错误进入任务失败，保留 Item 原数据。测试时显式设置两个 provider 为 `fake`，不调用云服务。详细配置和未验收边界见 [OCR 说明](../docs/ocr_status.md)。
- 同一数据库只支持一个后端进程，不使用 uvicorn 多 worker；第二个进程启动会明确失败。同进程多个应用容器可共用该数据库。
- 真正进程重启后，旧 queued/processing 提取或导出任务转为 `failed / WORKER_RESTARTED`，保留历史任务，允许用新幂等键重新发起；同进程仍在运行的任务不会被另一个容器误判为中断。
- `BUYCARE_EXTRACTION_PROVIDER=deepseek` 且配置 `BUYCARE_DEEPSEEK_API_KEY` 时接入真实模型；
  未配置时提取接口返回 `503 AI_UNAVAILABLE`。
- `BUYCARE_DEV_USER_ID` 仅用于本地隔离合成数据的开发模式，始终注入固定用户，cookie 不能切换身份。
- 生产必须显式清空 `BUYCARE_DEV_USER_ID`，配置至少 32 字节的随机 `BUYCARE_SESSION_SECRET`；密钥只保存在服务端。缺失/过短密钥及明文、篡改、过期 cookie 均返回 `401 UNAUTHENTICATED`。
- 仍使用 `aftercare_session` cookie。当前不提供登录/会话签发路由；可信身份接入在验证用户身份后，才可调用 `app.core.sessions.issue_session_cookie(user_id, secret, expires_at=UTC Unix 秒)` 签发。对外设置 cookie 必须使用 HttpOnly、Secure、SameSite，并将 cookie 到期时间与签名的 expiry 一致；使用 cookie 的写请求须启用来源校验并配置明确的 `BUYCARE_FRONTEND_ORIGIN`。
- 签名 cookie 不加密身份，也没有单会话撤销功能；过期或轮换签名密钥使会话失效。现有明文开发 cookie 不能用于生产。公开真实资料部署仍需完成可信身份接入及上述 cookie/来源配置；清空开发用户本身不足以完成部署。

## 测试

仍在 backend 目录执行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

`tests/support.py` 保留了针对早期受限 Windows 环境的同步 ASGI 兼容层，默认将线程执行
内联；它能执行真实路由、中间件与异常处理，但不能单独代表真实网络或线程调度验收。
并发、进程重启和线程执行边界由对应回归分别检查。本轮环境已支持真实 loopback HTTP
服务及浏览器联调，不能继续将历史限制描述为当前服务不可运行。

Windows 若测试临时目录写权限受限，可为 pytest 指定新建可写的专用 `--basetemp` 目录，
不要使用业务数据目录。测试结果和本轮真实联调范围见项目根 `docs/codex_review_report.md`；
核心包测试已合并至本目录 tests/unit、tests/integration，与 HTTP 测试使用同一个 tests 包和 pytest 入口。

## 契约要点

- Base Path `/api/v1`，字段 camelCase。
- 成功：`{"data":{},"requestId":"xxx"}`；失败：`{"error":{code,message,fieldErrors,details},"requestId":"xxx"}`。
- 普通 API 成功及错误响应带 `X-Request-Id`。客户端 ID 仅接受 1–128 个可见 ASCII 字符，
  其他值换成服务端生成 ID；500 仍保留安全信封与关联头。未知异常日志仅记录服务端随机
  diagnosticId 和异常类别，不输出原文、密钥、手机号、文件路径或 traceback；不会把异常
  原文重新抛给 ASGI 服务器记录。
- 运行时 `/openapi.json` 通过实际安全依赖和路由声明提供 `sessionCookie`、错误信封/状态及
  二进制下载 MIME；健康检查保持公开，业务接口使用会话验证。
- `PATCH /items/{itemId}` 使用 `expectedRevision` 乐观锁，冲突返回 `409 REVISION_CONFLICT`。
- JSON `expectedRevision` 必须是正整数，布尔值、小数及数字字符串均返回 422。PATCH 的
  changes 必须非空；缺省字段不变，只有金额和日期允许显式 null，文本清空使用空串（名称
  仍须非空）。上传表单 revision 使用最多 19 位的 ASCII 十进制正整数字符串。
- 默认单图上限 10 MiB（10,485,760 bytes），仅接受实际可解码的 JPEG/PNG/WebP，并限制
  像素数。上传入口总请求上限为 `BUYCARE_MAX_IMAGE_BYTES + 64 KiB`，额外空间用于
  multipart 边界、文件名和表单字段；声明长度及无 Content-Length 的分块请求均受限。
  文件读取最多复制上限加一个字节，超限时关闭部分临时文件；哈希、图片解码及上传事务
  在线程中执行。成功或失败都不会全量读取任意大小的上传文件。
- 多条 SELECT 的读取用例使用同一 WAL 事务快照，列表、计数、凭证与事件不会拼接不同
  revision；处于写事务中的读取复用该连接。并发幂等检查另用独立连接读取已提交占位。
- 创建/上传/确认/导出支持 `Idempotency-Key`（同键 24h 重放，异体 `409 IDEMPOTENCY_CONFLICT`，并发 `409 REQUEST_IN_PROGRESS`）。
- 业务写入与幂等成功记录共用最外层事务；占位带内部 attempt token，旧请求清理不会删除过期接管的新请求。启动时自动补充内部数据库迁移列，不改 HTTP 字段。升级前遗留且没有 token 的 `in_progress` 记录不能证明业务是否已经提交，过期也不会自动重做：返回 409，需先核对已有资料与操作结果，再由维护者处理该条记录，不能直接删除后盲目重试。
- 导出逐个校验快照原件的 SHA-256 与字节数；缺失或不一致会明确失败，不提供残缺的成功 ZIP。
- AI 提取只产生候选（含原文依据），**绝不自动写入 Item**；`confirmed` 仅表示用户确认。
