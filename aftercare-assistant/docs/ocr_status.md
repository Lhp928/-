# DeepSeek 云端 OCR 配置与验收范围

**2026-10-19 更新：** 另测5张公开中文订单及2张用户订单，补修规格来源、主品政策、金额遮挡与保险标签。7图前端确认刷新和75项API/SQLite核对通过；跨块标题、低清香型仍需人工处理，不承诺自动全识别。最终后端852、前端767、启动8及lint/build通过。见[逐图验收](model_policy_extraction_report.md)；以下分类和接入说明保留历史状态。

**分类补充：** 视觉模型现按未分类、数码、家电、家居、其他提供可编辑建议，后端已接通既有 category 字段，且与原文分离并核验商品依据；当前后端 627、前端 755、启动 8 项检查通过，公开中文图真实映射数码通过。最新证据见 [分类验收](ocr_import_settings_report.md)，下文为各历史阶段记录。

**2026-10-15 更新：** 已接入新增物品 OCR 与侧栏“OCR 设置”；Key 可从页面保存/删除，后端持久到 `.env`，刷新/重启后正确保留或清除。R21/O02 请求缺陷已修复，公开中文发票真实核心单例通过；最新 584/8/744 回归、真实浏览器证据与边界见 [本次验收](ocr_import_settings_report.md)。下文计数、“未做真实调用”等为此前接入阶段状态。

更新日期：2026-10-14。

**完整云端链路现状：** 单独 OCR 可真实识别，但最后正式构建浏览器的 OCR→字段提取任务失败，原档案保持不变。字段提取默认等待超时，临时延长后返回不符合内部字段白名单的真实 JSON，记录为 R21 / High 待修复；尚不建议冻结完整 AI 版本。见 [最终真实环境验收](final_real_environment_review.md)。以下单独 OCR 成功不表示完整提取流程通过。

**最新真实验收：** 用户授权联网 OCR 后，已测试 5 张公开图片（4 张中文），真实 Key 和服务可用。当前默认配置首次 4/5 成功，出租车发票一次 30 秒超时；90 秒诊断和临时关闭思考后均成功，后者耗时 2.84 秒。建议 OCR 显式关闭思考，本轮测试未改业务源码或 `.env`。详细结果与剩余边界见 [真实 OCR 测试记录](ocr_live_test_report.md)。下文“没有真实调用”描述的是此前接入阶段。

**默认方案已改为 DeepSeek 视觉 API OCR，密钥只读取后端 `.env`。** 初始化模板使用空 Key；收尾检查发现本机 Key 字段已有值，已原样保留，未显示或提交，未验证该值有效性。不需要安装 PaddleOCR、PaddlePaddle 或下载本地模型；普通安装已包含 HTTP 客户端。前端本轮没有 API Key 录入或存储功能。

DeepSeek 官方 `deepseek-flash` 支持图像输入；项目按 Chat Completions 格式提交本地图片的 base64，不公开原件 URL，也不调用文件上传接口。[官方图像文档](https://api-docs.deepseek.com/zh-cn/guides/vision/)。

## 配置位置

Web 后端从 `aftercare-assistant/backend/` 启动，读取该目录的 [`.env`](../backend/.env)。已准备模板，用户后续自行填写 Key 后重启后端：

```dotenv
BUYCARE_OCR_PROVIDER=deepseek_vision
BUYCARE_OCR_MODEL=deepseek-flash
BUYCARE_OCR_TIMEOUT=30
BUYCARE_EXTRACTION_PROVIDER=deepseek
BUYCARE_DEEPSEEK_API_KEY=
BUYCARE_DEEPSEEK_MODEL=deepseek-flash
BUYCARE_DEEPSEEK_BASE_URL=https://api.deepseek.com
```

OCR 和字段提取共用一个服务端 Key，不放入 `VITE_*`、前端源码或浏览器存储。`.env` 已被 Git 忽略，可提交的 `.env.example` 也只有空 Key。已有环境变量优先于文件，修改后须重启进程。未配置时提取返回既有 `503 AI_UNAVAILABLE`，不回退 fake；人工录入、凭证保存、核对和材料导出仍可用。

前端 `.env.local` 仅设置 `VITE_DATA_MODE=api`，没有密钥，通过本项目 `/api/v1` 接口访问后端。独立 CLI 从工作区根目录运行时读取根 `.env`；`--mode real` 选择云端 OCR 和提取，`--mode fake` 为显式合成演示。

## 业务流程与能力边界

```text
所选凭证原图 → DeepSeek 视觉转文字 → DeepSeek 结构化候选 → 对照原图人工确认
```

保持原 OcrProvider 协议和业务 API 契约。每张图独立 OCR，生成稳定 file/block 来源，再复用已有字段提取流程。AI 成功和失败都不直接修改 Item，候选仍须用户核对。

视觉接口没有可信逐行像素框，适配器使用全图范围、score=0，不伪造精确位置或置信度。来源验证只证明候选引用出现在 OCR 文本中，不保证转写与图片逐字相同；金额、日期和承诺仍须对照原件。

## 请求与失败边界

- 实际 JPEG/PNG/WebP 校验，有界文件读取；默认单图 10 MiB、40MP，单边最多 8192px。保留原图，不写识别副本。
- 每请求一张图，只放 user 内容块，original 细节；base64 请求保持在 48 MiB 以下。
- 支持 deepseek-flash 及官方兼容旧视觉别名，拒绝文本模型作 OCR。出站不跟随重定向、不读取环境代理、不自动重试。
- 响应上限 1 MiB，必须完整结束且是严格 JSON lines，检查条数、UTF-16 长度、BOM 空白和总文本；未完成或非法输出失败。
- 超时、401、429、5xx 使用安全错误；不输出远端正文、完整 OCR、图像 base64、密钥或文件绝对路径。HTTP 层继续使用既有任务错误结构。

OCR 结果等待预算默认 30 秒；对响应体每个原始块检查期限，持续空行保活不会无限等待，超过期限才收到的 JSON 不会作为成功结果采纳。同步读取已经阻塞时，可能等当前 I/O 超时结束才返回，因此不是精确 30 秒强制中断，也不代表取消服务端处理或计费。官方有空行保活行为，已补对应回归。[官方等待说明](https://api-docs.deepseek.com/quick_start/rate_limit/)。

多凭证分次 OCR 后再提取，图片输入会计入 API 用量；本轮没有调用收费服务。[官方图像用量说明](https://api-docs.deepseek.com/guides/vision/#token-usage)。

## 已验证与待验证

核心 **290 passed**、后端 **258 passed**。新增适配器 108、核心配置 5、HTTP 集成 15 项回归，全部使用合成数据和 MockTransport，验证两图来源、严格输出、超时和错误、缺 Key 与不污染旧档案；包含持续空行保活、迟到 JSON 拒绝和期限内正常响应 3 项回归。前端 lint/build 通过。

真实本机 HTTP/浏览器确认空 Key 下显示未配置，人工录入及凭证保存可用，原名称、0.29 元和文件保留，无伪装成功或 fallback。没有向 DeepSeek 发送本轮测试图、安装本地模型或做真实云端成功调用。

**真实连通性、账户权限/额度、识别效果和耗时需有效 Key 验收。** 本机配置字段非空不证明 Key 有效；当前模拟响应回归不能称为真实识别成功。详细证据见 [云端 OCR 接入记录](cloud_ocr_test_report.md)。

旧 fake provider 保留供明确离线测试。旧 Paddle 适配器仅兼容既有配置，大依赖属于单独 `[paddle]` extra；云端 `[ocr]` extra 只包含 HTTP 依赖。Docker 仍等待用户命令。
