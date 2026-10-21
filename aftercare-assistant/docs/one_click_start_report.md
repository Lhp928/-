# 一键启动与自动环境准备验收

## 2026-10-15 启动提示修正

本节是截图反馈后的最新补充；下文首次验收计数按原阶段保留。

- 图标库按官方迁移说明从废弃的 `lucide-vue-next@1.0.0` 改为 `@lucide/vue@1.0.1`。使用最小稳定补丁版，34 个现用图标的 SVG 几何与 size/strokeWidth/color/aria 属性对照一致；未扩展功能或修改其它依赖版本。[官方迁移说明](https://lucide.dev/guide/vue/migration)
- 安装状态改为区分依赖/安装生命周期与普通开发、检查命令。仅添加检查命令或修改 package.json 格式不再引起 npm ci；锁文件、安装钩子、运行环境变化或依赖缺损仍会重新安装并检查。旧 v1 健康状态可迁移到 v2，不因新增检查脚本盲目重装。
- 已有 Node 但缺 npm 时明确提示补装 npm 工具的原因；健康、缺损、安装配置变化三种信息分开。保留真实 npm 警告与失败输出，不过滤错误来伪装无警告。
- 前端安装提示使用完整行 Console.WriteLine，下载时暂不绘制 PowerShell 进度条，避免状态文本与进度重绘混用；创建配置提示改为启动后可从 OCR 设置录入 Key。
- 截图中的成对中文在 PS5.1 下 pipe / ConPTY、Write-Host / Console.WriteLine 的 4 组隔离对照中均未复现，预期行各输出一次。源码是 UTF-8 BOM，没有重复字符串或双写路径。本轮是兼容加固，**不能声称已经复现并根治用户终端的中文重绘问题**，需在该终端重启观察。

验证：前端安装 helper **51 项断言通过**；BAT/Windows Job **8 项通过**；当前前端 lint/build 通过，隔离副本真实 npm ci 成功且无旧包 deprecated 提示，完整离线检查 **744 项通过**。缺 npm 回归的安装命令使用合成 CLI，网络边界被替换，不把该用例冒充真实 registry 安装；真实 ci 另在隔离副本完成。

独立新 Vite 进程在临时端口 18573 的首页、AppNavigation.vue、ItemsToolbar.vue 和优化后的图标模块均为 200；进程结束后已确认端口释放。该副本的 API 代理未配置为本次后端入口，health 为 502，不将这条模块烟测计作 API 成功验收。证据：TEMP `aftercare-icon-migration-282edcc6ce0a40fabc3d01c1783127ea/vite-smoke-result.json`。中文输出对照证据：TEMP `aftercare-output-probe-20261015-fa70ec3d/`。

中途一次对运行中的前端执行 npm ci 遇到被占用的 rolldown 原生文件，造成依赖部分缺失；已用 npm install 恢复，当前 lint/build 通过。没有结束用户服务，后续完整 ci 均移至独立副本。现有 Vite 进程保留旧依赖解析缓存，**先保存或取消未提交草稿，正常关闭原启动窗口，再双击一键启动**，使其加载新依赖；不能以首页/API health 200 代替模块解析成功。

同期只读核实用户截图中的“耳机”档案：manual，绑定凭证数为 0，因此核对窗口的 AI 提取不可选。按钮要求 API 模式、非示例、至少一张凭证；Key 保存不直接决定该按钮的禁用状态。本轮没有绕过凭证前提或修改 AI 按钮业务逻辑。

日期：2026-10-15（Asia/Shanghai）。按用户要求：打开入口后检查环境，缺失则自动安装，检查通过再启动前后端。未修改业务架构、API 契约或模型行为，未制作 Docker。

## 使用

在 `aftercare-assistant` 中双击 **一键启动.bat**。首次准备需要联网，保持窗口打开；准备完成后自动打开 http://127.0.0.1:5173 。已有环境健康时不重复安装。

按 Q、回车或 Ctrl+C 停止；关闭控制窗口也会终止本次启动的前后端。浏览器留给用户自行关闭。启动失败保留窗口显示原因，服务日志位于 `.runtime/backend.log`、`.runtime/frontend.log`。首次缺 backend/.env 时才从模板创建；已有配置绝不覆盖，API Key 仍由用户填写。

## 检查与安装规则

| 对象 | 行为 |
| --- | --- |
| Python | 验证 Python 3.11+；无合格安装时借助 uv 下载到项目 .runtime/python，不修改系统 PATH/注册表 |
| uv | 优先复用现有；缺失时下载固定官方 Windows wheel，核验内置 SHA256 后仅提取 uv.exe |
| backend/.venv | 检查解释器与前缀；损坏环境先备份到 .runtime/backups，再创建新环境 |
| 后端依赖 | 检查 requirements/pyproject 哈希、版本约束、imports、pip check、本地 app/buycare 路径与 SQL；缺失/损坏/清单变化则安装 requirements 与本地包 |
| Node | 按 package.json engines 验证；缺失则下载官方 Node 24 Windows ZIP，核验官方 SHASUMS256 后解压到项目 .runtime/runtimes/node |
| 前端依赖 | 检查 manifest/锁文件及已安装依赖和工具；缺失/损坏/清单变化时 npm ci，保留锁文件，安装后再次检查 |
| npm | 环境健康时不要求 npm；确需安装且缺 npm 时使用已校验官方 Node ZIP 自带 npm，不依赖历史临时工具 |
| .env/业务资料 | 只在缺少 .env 时创建模板，不读取密钥做收费测试；环境修复不删除或搬移 var/业务原件 |

安装状态仅在成功验证后记录；失败不伪造成功。两个安装 helper 使用文件锁，总启动入口另持有项目命名 Mutex，防止重复窗口同时安装或启动。

## 服务协调

Python 控制器直接启动 uvicorn 与 Vite，固定各自工作目录，前端明确使用 API 模式。先等待后端健康，再启动前端并检查其 API 代理；同时核对监听端口属于本次服务。仅检查到任意 HTTP 200 不能视为成功。

本次服务被挂入独立 Windows Job Object，进程挂起创建后分配再运行，覆盖 Python venv 重定向器及其后代。关闭或强制终止控制器时由 Windows 清理该 Job；不按名称或陈旧 PID 批量杀进程。占用 8000/5173 的已有服务保留，浏览器也不在服务 Job 中。[微软 Job Objects 说明](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)。

## 验收

机器记录：[one_click_verification_2026-10-15.json](one_click_verification_2026-10-15.json)。

| 检查 | 实际结果 |
| --- | --- |
| 当前项目总 BAT 入口 | 通过；从其他工作目录、仅系统 PATH（无 Python/Node/npm 命令）执行，环境检查→真实服务→代理健康→停止完整通过 |
| 已有健康环境 | 两端确认复用，无重复 pip/npm 安装 |
| 缺后端环境 | 中文空格隔离目录实际创建 venv、安装 36 项依赖及 editable 包；再次强制禁止安装仍检查通过 |
| 缺 uv | 实际下载官方 0.12.10 wheel、核验固定 SHA、项目内提取并运行 |
| 缺前端依赖/npm | 隔离中文目录实际下载官方 Node ZIP 并核验、使用自带 npm，真实 npm ci 安装 300 包成功 |
| 前端环境回归 | 38 个断言通过，包括健康跳过、损坏修复、清单变化、中断重试、stderr 警告和错误 SHA 拒绝 |
| 后端环境回归 | 3 个断言组通过，包括错误 SHA、哈希变化触发安装和中断状态保护 |
| BAT/PowerShell 入口回归 | 2 项通过：中文/空格/特殊字符路径，首次配置创建、既有配置保留、失败退出与不启动服务 |
| Windows 进程生命周期 | 6 项真实进程用例通过：中文/空格/引号、挂起分配顺序、端口归属、外部服务保留、后代清理、控制器强制结束 |
| 启动边界探针 | 8 个检查通过：重复窗口拒绝、两端口占用不误杀、前端启动失败清理后端及监听 |
| 自动浏览器动作 | 实际服务就绪后调用正确 URL；浏览器动作 mock，未在验收时打开用户浏览器 |
| 最终统一回归 | 后端 548 passed；前端 638 断言，lint/build 均通过；另有启动器 8 项回归全部通过（Job 6 + BAT 入口 2） |
| 配置/截图/契约 | 11 文件保护哈希最终核对；业务源码和锁文件保持原样 |

全量检查命令仍为 scripts/verify-project.ps1。环境 helper 的隔离回归可分别运行 scripts/tests/test-ensure-backend.ps1、test-ensure-frontend.ps1；前端完整 ZIP 分支需提供已校验官方 Node ZIP，缺少该参数时明确跳过该部分。

## 实测边界

- 未重新在线下载 CPython 本体：本机已有合规 uv Python，安装 CLI 参数已依据实际 uv help 核对。下载分支已实现，不能写成已在线实测成功。
- 本沙箱 Windows Schannel 下载受限；已有 Node 的默认 TLS HTTPS 下载回退已实测成功，没有关闭证书校验。完全无 Node 的分支使用已经真实下载并核验的官方 ZIP 模拟传输，验证安装与错误 SHA 拒绝；不把模拟传输描述成新机器首次联网验收。
- 真实 API Key、用户资料与模型请求未用于本轮；所有服务探针显式 fake，资料库为独立测试目录。
- 上一轮 R21/O02 等真实 AI 问题未因启动器改变而修复，完整 AI 冻结结论继续沿用 [最后真实环境审查](final_real_environment_review.md)。

本轮下载来源为 [uv 官方 PyPI 元数据](https://pypi.org/pypi/uv/0.12.10/json)、[Node 官方版本目录](https://nodejs.org/dist/v24.22.0/) 与其 [SHA256 清单](https://nodejs.org/dist/v24.22.0/SHASUMS256.txt)。临时验收依赖和下载副本的大文件已清理，当前真实环境和必要小型证据保留。
