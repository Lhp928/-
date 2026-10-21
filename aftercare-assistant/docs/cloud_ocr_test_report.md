# DeepSeek 视觉 OCR 接入记录

日期：2026-10-14。用户授权改用 API OCR，密钥后续填写 `.env`，前端 Key 输入另行考虑。

**最后完整验收未通过 AI 闭环：** 正式构建页面中的真实 OCR→字段提取任务失败，新增 R21 / High 和默认等待风险待处理；人工流程及数据保护正常。详见 [最终真实环境验收](final_real_environment_review.md)。本报告的接入回归与随后单独 OCR 结果保持为阶段证据。

**后续真实测试已执行：** 本文表格保留代码接入阶段记录。当前真实 OCR 请求已验证，中文金额和日期可识别，但默认 30 秒出现一次超时，关闭思考仅做了受控诊断，未改业务源码。最新证据见 [真实 OCR 测试记录](ocr_live_test_report.md)。

## 实现结果

新增 `DeepSeekVisionOcrProvider`，复用既有 OcrProvider/提取用例、同一 DeepSeek Key 与 base URL，默认 `deepseek_vision + deepseek` 和 `deepseek-flash`。CLI real 模式也选择云端；显式 fake 与旧 Paddle 兼容入口保留。云端常规安装不含本地模型。

原 HTTP 路由、camelCase 字段、任务状态、错误码和人工确认行为保持不变，冻结契约未改。前端只补云端图片处理提示，不增加 Key 表单或 Store 状态。后端 `.env` 已生成空密钥模板，前端 `.env.local` 只有 API 数据模式。

## 验收证据

| 检查 | 结果 |
| --- | --- |
| 核心全量 | **290 passed**，原 177 + 适配器 108 + 配置 5；保活期限补丁后完整重跑 |
| 后端全量 | **258 passed**，原 243 + 集成 15；保活期限补丁后完整重跑 |
| 前端 lint | 通过，Oxlint/ESLint 退出码 0 |
| 前端 build | 通过，两项 vue-tsc 与 Vite；API 模式 |
| 真实 HTTP，空 Key | 503 AI_UNAVAILABLE、requestId/头一致、Item 不变 |
| 真实浏览器，空 Key | 新增 0.29 元档案、上传中文文件名 PNG，提取显示未配置，草稿和文件保留 |
| 真正 DeepSeek 调用 | **未执行**；本机 Key 字段已有值但有效性未验收，不声称真实识别通过 |

回归检查请求格式、真实图像类型、中文路径、有界输入/响应、超时、无重试/重定向、密钥与异常安全、JSON/完成状态、BOM/Unicode和多图来源。HTTP 集成使用实际 OCR 和实际字段提取适配器，仅传输由 MockTransport 替代；两张图的候选引用各自文件，成功/失败均不改变 Item/revision。缺 Key 不产生任务、不调用云端、不回退 fake。

最后补充 3 项总结果期限回归：持续空行保活到期失败、超过期限返回的完整 JSON 拒绝、期限内空行后正常 JSON 成功。当前同步 HTTP 读取在阻塞时可等该次 I/O 超时才返回，不能称为精确 30 秒强制中断；期限后的数据不采纳，也不声称已取消远端处理。

截图：`C:/Users/admin/AppData/Local/Temp/aftercare-final-20261014/cloud-ocr-not-configured.png`，全部为合成数据。服务仅监听 loopback，资料使用隔离临时目录，验收后关闭。

收尾检查只确认本机后端 `.env` 的 Key 字段非空，不输出内容；保留该文件，不覆盖已有配置。空 Key 验收通过隔离环境显式设为空值完成，与本机后续填写内容分开。Git 已忽略后端 `.env` 和前端 `.env.local`，可提交示例的 Key 保持空白。

## 交付边界

功能代码、配置入口与回归可以验收；真实服务可用性、额度和识别质量待填 Key 验证。视觉转写没有可信逐行坐标，使用全图范围和 score=0；引用匹配不是鉴真证明，保留人工核对。

操作步骤和限制见 [OCR 说明](ocr_status.md)。上一阶段结果见 [最终测试记录](final_test_report.md)，后续云端接入以本记录为准。密钥不进入前端或版本库；本轮没有安装模型、调用收费 API、部署或制作 Docker。
