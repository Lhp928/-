# 第一轮工程测试报告（Round 1）

- 项目：售后有据（Aftercare Assistant）
- 范围：`aftercare-assistant/backend`（FastAPI）+ `aftercare-assistant/frontend`（Vue 3 + TS + Pinia）
- 日期：2026-10-14
- 定位：模拟真实用户 / 测试工程师做一次完整质量验证——发现问题 → 修复 → 补测试 → 出报告。**不新增业务功能、不重构架构、不改 API 契约。**

---

## 1. 测试范围与目标

1. 后端已有用例回归，确认基线全通过。
2. 后端按真实业务场景补充工程测试：健康检查、Item 生命周期、并发幂等、revision 冲突、文件上传边界、AI 提取、Confirm、Export。
3. 前端在 api 模式下走完整用户流程（创建 → 编辑 → 上传凭证 → AI 提取 → 核对确认 → 导出）。
4. 重点排查 10 类隐藏缺陷：local/api 混用、Pinia 状态不同步、409/422/503 错误处理、刷新丢状态、文件路径、Windows 兼容、中文文件名、时区、元→分转换、AI 异常。
5. 输出本报告：环境、命令、数量、问题列表、最终结果、剩余风险。

---

## 2. 测试环境

| 项 | 值 |
| --- | --- |
| 操作系统 | Windows（shell 为 bash，跨 shell 兼容写法） |
| 后端运行时 | `C:\Users\admin\Desktop\project\.venv\Scripts\python.exe`（Python 3.11） |
| 包管理 | `.venv` 内无 pip，使用 `uv.exe`；`buycare` 已 `uv pip install -e` 可编辑安装 |
| 后端测试框架 | pytest（`pytest.ini`） |
| 前端运行时 | **无 Node / npm**（`node -v` → command not found，退出码 127；`frontend/node_modules` 不存在） |
| 前端校验脚本 | `frontend/scripts/*.mjs`（12 个）与 `package.json` 的 `lint`/`build`/`check:*`，**因无 Node 均未执行** |

### 环境限制（影响本轮覆盖）
- **前端 lint / build / 单测无法运行**：沙箱无 Node.js，且仓库无 `node_modules`，无法 `npm install`。前端部分以**完整静态代码审查**替代动态执行，结论标注为静态审查。
- **禁用网络套接字**：沙箱禁 `socket.socketpair`/`AF_UNIX`，后端测试通过 `tests/support.py` 的 `ASGIClient` 在同线程内驱动真实 FastAPI 应用（真实路由/中间件/异常处理，非 mock）。
- **`git` 不可用**：未做 diff 级变更追踪。

---

## 3. 执行命令

```bash
# 后端全量回归
cd aftercare-assistant/backend
"C:\Users\admin\Desktop\project\.venv\Scripts\python.exe" -m pytest tests -q

# 仅本轮新增工程测试
"C:\Users\admin\Desktop\project\.venv\Scripts\python.exe" -m pytest tests/test_round1_engineering.py -q

# 前端（环境不具备，未执行）
cd aftercare-assistant/frontend
npm install && npm run lint && npm run build
```

---

## 4. 测试数量与结果

| 套件 | 用例数 | 结果 |
| --- | --- | --- |
| 后端原有测试（p0/p1/p2/errors/openapi/frontend-contract） | 50 | ✅ 通过 |
| 后端本轮新增 `tests/test_round1_engineering.py` | 50 | ✅ 通过 |
| **后端合计** | **100** | **✅ 100 passed in 17.03s** |
| 前端 lint / build / 动态流程 | 0（无法执行） | ⚠️ 环境受限，改用静态审查 |

### 新增用例覆盖的 8 类场景
1. **健康检查**：统一信封 `{data, requestId}`、`requestId` 回显。
2. **Item 生命周期**：创建默认值、持久化、金额边界（0 / 上限 / 拒绝 bool/字符串/小数）、名称长度 1–60、分类枚举、日期真实性与禁止未来、重复创建、PATCH 无变化、404。
3. **并发幂等**：同 key 重放返回原结果、异体请求 409 `IDEMPOTENCY_CONFLICT`、进行中 409 `REQUEST_IN_PROGRESS`、失败后释放 key 可重试、上传重放。
4. **Revision 冲突（409）**：patch / upload（含清理）/ 提取 / 确认 / 导出五种路径。
5. **文件上传边界**：空文件 415、超限 413、损坏文件 415、GIF 415、`expectedRevision` 非法 422、item 404、**中文文件名往返 + UTF-8 `Content-Disposition` + 下载校验**。
6. **AI 提取**：候选含 evidence、不写 Item、404、重复/空 `fileIds`、`JOB_IN_PROGRESS`、`AI_UNAVAILABLE`（503）。
7. **Confirm**：成功并返回 counts、404、未知 job、未成功 job、`usedSuggestionFields` 需 `extractionJobId`、候选无 evidence、未来日期、非法分类、幂等。
8. **Export**：ZIP 生成往返 + `manifest.json`、无凭证 note、非法格式、404、`JOB_IN_PROGRESS`、下载 404、未就绪 409 `EXPORT_NOT_READY`。

> 说明：新增用例首轮有 12 个失败，原因全部是**测试自身传了非 UUID 的 `Idempotency-Key`**（如 `"key-replay"`），后端 `require_idempotency_key` 以 `UUID` 类型接收 header，故拒绝。改用 `tests/conftest.py#idem` / `tests/support.py#idem_key`（均返回 `uuid.uuid5(NAMESPACE_DNS, seed)`）后全部通过。这是**测试代码问题，不是产品缺陷**。

---

## 5. 重点排查结论（10 类隐藏缺陷）

后端经 100 条真实链路用例未发现缺陷；前端经逐文件静态审查，未发现明确实现缺陷。逐项结论如下：

| # | 缺陷类别 | 结论 | 依据 |
| --- | --- | --- | --- |
| 1 | local/api 混用（API 失败偷读 localStorage） | ✅ 未发现 | 全仓 `fetch(` 仅出现在 `src/services/http.ts`（3 处）；`localStorage` 仅出现在 `src/storage/items-storage.ts`；api 模式下 store 不读写 localStorage，失败不降级本地 |
| 2 | Pinia 状态不同步 | ✅ 未发现 | 写操作统一返回最新 `Item` 并 `applyJob`/替换到 store；弹层用 `sessionSeq` + 目标 id 快照防止旧回调写回 |
| 3 | 409/422/503 错误处理 | ✅ 未发现 | `http.ts#mapErrorCode` 优先取响应体 `code`，可透出 `IDEMPOTENCY_CONFLICT`/`JOB_IN_PROGRESS`/`ITEM_LIMIT_REACHED` 等；各 Dialog/Store 对 `REVISION_CONFLICT` 提供「重新获取最新资料」，对 `JOB_IN_PROGRESS` 用 `details.jobId` 恢复轮询 |
| 4 | 刷新丢状态 | ✅ 符合设计 | 业务状态以服务端为准；本地模式经 storage 层持久化并做结构校验；不一致数据不覆盖原值 |
| 5 | 文件路径 | ✅ 未发现 | 上传 `multipart/form-data`；下载用 `encodeURIComponent` 拼接，`Content-Disposition` 解析取末段文件名 |
| 6 | Windows 兼容 | ✅ 未发现 | 文件名过滤非法字符 `[<>:"\|?*]`，剔除保留名（CON/PRN/…）；下载名去路径分隔符 |
| 7 | 中文文件名 | ✅ 未发现 | 下载用 `filename*=UTF-8''` 解码，失败回退普通 `filename`/固定名；后端用例验证中文名往返与 UTF-8 header |
| 8 | 时区 | ✅ 一致 | 前后端均以 **Asia/Shanghai** 判定「今天」：前端 `todayInShanghai`（`Intl` + `Asia/Shanghai`），后端 `clock.shanghai_today()`（固定 UTC+8）；时间戳统一 UTC `Z` |
| 9 | 元→分转换 | ✅ 未发现 | `validateAndNormalizePrice` 用 **BigInt** 按十进制字符串拆分，规避浮点误差；上限 `999999.99` 元 ⇄ `99,999,999` 分与后端 `PriceField` 一致；编辑回填 `centsToDraftPrice` 与展示 `centsToDecimal` 分离（前者无千分位、后者带千分位） |
| 10 | AI 异常（超时/空结果/非法 JSON） | ✅ 未发现 | 前端对提取/导出响应做运行时 DTO 校验，校验任务归属（itemId/itemRevision/revision+1）；后端 503 `AI_UNAVAILABLE`、空候选、`JOB_IN_PROGRESS` 均有用例覆盖 |

---

## 6. 问题列表

本轮（Round 1）**未发现产品缺陷**，因此无修复项，也无针对产品缺陷的新增测试。审查过程中发现并修正的仅为**新增测试自身**的问题，列此备查：

| 编号 | 分类 | 问题 | 影响 | 处理 |
| --- | --- | --- | --- | --- |
| T-01 | 测试代码 | 12 条新用例传了非 UUID 的 `Idempotency-Key`（如 `"key-replay"`） | 用例被后端 422 拒绝而失败 | 改用 `idem(seed)`/`idem_key(seed)` 生成合法 UUID；已修复 |
| T-02 | 测试代码 | 导出文件名断言使用了错误的 revision 拼接 | 断言失败 | 修正为 `aftercare-{item_id}-r2.zip`；已修复 |

> 遵循「不修改 API 契约 / 不重构 / 不删已有测试 / 不降低校验」的约束，未对产品代码做任何改动。

---

## 7. 最终结果

- **后端**：`100 passed`，覆盖 API 契约、业务链路、边界与异常路径，未发现缺陷。
- **前端**：静态审查未发现明确实现缺陷（架构分层、错误处理、时区、金额换算、中文名、Windows 文件名等均符合预期）；**动态验证（lint/build/端到端流程）因沙箱无 Node 未执行**。

**完成判定**：后端第一轮工程测试通过；前端通过静态审查，动态执行项因环境限制明确记录为未执行。

---

## 8. 剩余风险与后续建议

1. **前端动态验证缺口（高）**：本轮未真正运行 `npm install` / `lint` / `build`，也未在 `VITE_DATA_MODE=api` 下走浏览器端到端流程。**存在节点须在具备 Node 的环境补做**，重点验证 `frontend/scripts/*.mjs` 与 `check:live`。
2. **前端无单测框架（中）**：`utils/validate.ts`、`utils/format.ts`、`services/api/*.ts` 等纯函数/校验逻辑适合单测，但项目当前无前端测试框架，金额换算、日期时区、文件名解析等回归依赖人工/静态审查。
3. **AI 集成依赖外部（中）**：`AI_UNAVAILABLE`、超时与非法 JSON 目前由后端用例覆盖（基于可注入的 provider），但真实 OCR/LLM 服务的不稳定性未做端到端压测。
4. **`npm` 脚本未收录进 CI 说明（低）**：AGENTS.md 记录的命令（`pip install -e .` / `pytest` / `npm`）中前端部分在本机无法落地，建议在具备 Node 的环境补一份可复现的前端校验命令清单。

---

## 附：本轮新增测试文件

- `aftercare-assistant/backend/tests/test_round1_engineering.py`（50 用例，全部通过）

## 附：核心结论摘要

- 后端契约与实现自洽，100 条用例全绿。
- 前端静态实现质量高，10 类高风险点逐项排查未见明确缺陷。
- 唯一实质缺口是**前端动态验证因环境（无 Node）未执行**，需在具备 Node 的环境补测。