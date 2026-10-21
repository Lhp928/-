# 项目文件整理记录

**最新启动入口：** 按用户补充要求已提供根目录 `一键启动.bat`，自动检查并补装环境后启动两端。原手动命令作为调试备用。见 [一键启动验收](one_click_start_report.md)。

## 2026-10-15 最新决定：本机安装与独立项目目录

用户已改为 **不使用 Docker，按 requirements 安装依赖**；下面的 Docker 方案比较和环境删除属于此前历史记录，不再作为当前启动要求。当前文件整理、依赖安装与验收详见 [独立目录整理记录](standalone_project_report.md)。

`src/buycare`、pyproject 和全部 Python 测试迁入本项目 backend；审查、OCR、测试文档迁入本项目 docs；统一验收脚本迁入 scripts。上级目录只留入口说明、用户原截图和 IDE 工作区资料，不作为后端运行依赖。用户截图、现有密钥和业务数据保留；曾创建的 `.dockerignore` 已移除，未创建 Dockerfile/Compose 或运行 Docker。

以下记录按当时状态保留，旧目录示意和“需包含上级核心包”的结论已由本次独立目录布局取代。

## 2026-10-15：移除可重建环境，准备后续 Docker 测试

按用户明确指令删除本地依赖环境，未制作 Dockerfile/Compose、未构建或启动 Docker，也未重新安装依赖。新增根 `.dockerignore`，供未来以完整工作区为构建上下文时排除密钥、依赖、生成物、业务资料、IDE 数据、截图及历史素材；这些排除规则没有移动或删除原文件。

已删除 28 个生成目录：项目 `.venv`、`src/buycare.egg-info`、24 处源码/后端测试 `__pycache__`，以及本任务安装的临时前端副本 `node_modules` 和 `dist`。合计文件逻辑大小 **244,176,145 字节，约 244.18 MB / 232.87 MiB**；不是操作系统剩余空间实测值。工作区前端本来就没有 node_modules/dist，未虚报该部分删除。

删除前逐一验证绝对目标范围和重解析点，未发现链接；只对上述白名单操作。依赖清单、前端锁文件、后端 `.env`、前端 `.env.local` 和 7 张原截图共 14 个文件，操作前后 SHA-256 一致。外部 uv 基础 Python、Codex 运行时、全局 Node、IDE、源码、测试、归档及所有业务/恢复数据均保留。

Windows 环境的第三方包版本与删除记录保存于 [环境清理清单](environment_cleanup_2026-10-15.json)。该版本清单用于追溯，不作为 Linux requirements 锁文件。根 `requirements.txt`、`pyproject.toml`、backend requirements、前端 package.json/package-lock 都保留。清理后本机直接运行必须先按 README 重建依赖；本轮没有把环境删除后无法直接执行测试误写为代码回归失败。

### 两种安装方式与最终空间

`requirements` 规定安装什么，容器启动脚本规定何时安装；启动时自动下载完全可以执行 `pip install -r requirements.txt`，前端使用 `npm ci`。不需要在镜像中复制 Windows `.venv` 或 node_modules。

在保留同样 Python/Node 运行时、同样项目依赖、相同缓存清理策略的前提下：

| 比较项 | 容器启动时按清单安装 | 镜像构建时按清单预装 |
| --- | --- | --- |
| 初始镜像 | 不含项目依赖，较小 | 包含依赖，较大 |
| 首次启动 | 需要联网下载、安装 | 依赖已经可用 |
| 全部安装后，项目相关 Docker 总占用估算 | **约 0.5–1.0 GB** | **约 0.5–1.0 GB** |
| 依赖所在位置 | 容器可写层或专用依赖卷 | 镜像层 |
| 主要差别 | 初始下载与启动时机 | 安装发生在构建时；不会因为使用 requirements 就省掉依赖本身 |

上述是方案估算，不是已构建镜像的实测结果；不含 Docker Desktop/WSL2、业务凭证和持续增长的导出/缓存。项目侧建议预留 2–3 GB 用于构建、运行和短期缓存，上传资料所需空间另计。

依据：删除前本机 `.venv` 为 57,972,948 字节，前端 node_modules 为 185,411,825 字节，dist 仅 293,891 字节。这些是 Windows 文件大小，仅用于依赖规模参考。实时读取官方 registry 的 linux/amd64 manifest，`python:3.11-slim-bookworm` 压缩层合计 49,907,229 字节，`node:24-bookworm-slim` 为 81,007,152 字节，未去重合计约 130.91 MB；压缩下载量不能当作解压后的落盘占用。没有仅因两个层大小相同就把它们认定为可去重层。[Python 官方镜像](https://hub.docker.com/_/python)，[Node 官方镜像](https://hub.docker.com/_/node)。

如果进一步使用多阶段构建，让 Node 只负责编译，运行时仅保留 Python 后端和前端静态文件及其服务器，运行镜像可另估 **约 0.2–0.4 GB**。这是减少保留组件的优化，不能与“相同组件、仅改变安装时机”混为一谈；宿主机留下的 Node 构建镜像和构建缓存仍须另计。

如果用户比较的是完全不用 Docker、只在本机按清单安装，当前依赖文件实测合计约 **243.38 MB**（Python 57.97 + 前端 185.41），另加已有 Python/Node 基础运行时和缓存；不能拿这个数与包含 Linux 基础层的 Docker 总占用直接等同。

首次启动安装的方案可以把依赖放入命名卷，后续检查清单变化再安装，避免每次重启重复下载。数据卷独立保留 SQLite、原件与导出，不和可重装依赖混在一起。[Docker 官方卷说明](https://docs.docker.com/engine/storage/volumes/)。这仍是待实现要求，本轮未创建容器启动安装脚本，也未把未来行为描述成已验收。当前未检测到可用 Docker 命令，精确镜像与运行占用须后续 Docker 实测。

本次清理没有修复或改变上一轮 R21–R23/O02 的业务问题，最后真实验收结论继续适用。以下内容为 2026-10-14 的历史整理记录。

日期：2026-10-14。按用户要求减少当前目录中的历史资料干扰，保留完整运行工作区和可恢复的开发记录；Docker 尚未制作。

## 截图恢复更正

用户指出截图原位置消失后，已将全部 7 张原截图从归档复制恢复到工作区根目录 `截图/`，保留原文件名，恢复前后与原清单的 SHA-256 全部一致。归档副本保留，无截图丢失。此前将用户截图视为可移动的参考资料不合适；后续整理保留用户截图的原位置，未经明确指定不再移动或删除。

下文 38 文件归档数量是此前操作的历史记录；当前截图已经恢复，不能据此认为根目录截图仍然缺失。

## 实际整理

- 将 4 份已完成的根目录阶段记录、6 份前端阶段文档、20 个设计文件、7 张参考图和 1 份早期 DOCX 指南移入 `aftercare-assistant/archive/`，共 **38 文件、2,712,221 字节**。
- 移动前后逐文件 SHA-256 一致；历史正文、原型内部相对资源和 DOCX 内嵌媒体保留。原位置与新位置记录在 [归档清单](../archive/manifest-2026-10-14.json)，入口见 [归档索引](../archive/README.md)。
- 原根目录截图转入归档后仍只供本地参考，增加对应 Git 忽略规则，避免位置整理使个人截图被误提交。
- 更新当前 README、审查报告引用和目录说明；补 OCR 实况说明，纠正根 `.env.example` 将 OCR provider 写成 `real` 的旧注释，实际选项为 `fake/paddle`，提取为 `fake/deepseek`。没有改变默认 provider。
- 清理 11 个本次生成的 Python 缓存目录；两处旧 `.pytest_cache` 普通权限无法访问，经额外权限校验目标后已删除。操作仅针对已确认的生成缓存，未修改其他目录权限或业务数据。

## 保留依据

| 保留项 | 原因 |
| --- | --- |
| `src/buycare/`、根 `tests/`、Web backend/frontend | 当前运行源码与回归入口；Web 后端依赖父级核心包，不能单独移走 |
| `docs/core_architecture.md` | 当前核心模块和期限测试仍引用其协议；已标注核心范围，不能当作纯旧文档删除 |
| Web `docs/api-contract-v1.md`、`openapi-v1.json` | 冻结 API 契约，测试直接读取，保持原位且内容不变 |
| 根 `pyproject.toml`、两处 requirements | 分别承担包元数据/可选依赖、直接安装清单、后端安装及测试依赖，不按内容重合误删 |
| frontend `base.css`、favicon、brand-mark、sample-items | 当前样式、图标、导航和 local 模式仍引用；未发现可删除的 HelloWorld 类脚手架残留 |
| deliverables 的品牌 SVG/512px PNG | 当前对外交付素材；SVG 与运行版本仅换行不同，用途不同；原型设计画布也不同，未发现可直接删除的字节重复文件 |
| `.venv/`、`.agents/`、`.arts/`、`.codeartsdoer/`、`.vscode/` | 现有运行环境、项目技能或 IDE 上下文；不靠删除环境来“瘦身”。IDE 临时包和索引交由对应工具管理，增加根忽略规则排除 `.arts/.codeartsdoer` |
| 密钥配置、SQLite、凭证、导出、confirmation-intents/锁 | 私有配置或持久化/恢复数据，未作为无用文件删除或移动 |

未发现真正重复的公开文档、截图或设计资源；这次没有为了减少文件数删源码、测试、品牌资产或恢复数据。归档属于位置整理，不表示释放等量磁盘空间。

## 当前交付布局

```text
project/
  README.md / pyproject.toml / requirements.txt / .env.example
  src/buycare/                 必需核心包
  tests/                       核心回归
  scripts/                     统一验收入口
  docs/                        当前审查、验收、OCR、整理记录和核心协议
  截图/                       已恢复的 7 张用户原截图，保留原文件名
  aftercare-assistant/
    frontend/                  当前 Vue 应用
    backend/                   当前 FastAPI 后端
    docs/                      两份冻结 API 契约
    deliverables/              当前品牌素材
    archive/                   历史文档、设计、参考截图与早期指南
```

运行代码和测试不读取 archive。源码交付需包含父级核心包及 pyproject；安装环境、IDE 元数据、缓存、密钥和私有业务资料不作为源码包内容。历史资料可随开发工作区保留，不是 Web 服务运行依赖。

## 验证

归档哈希、当前 Markdown 本地链接、原型资源引用、冻结契约内容及前端源码未变分别核对。OCR 适配器发现的结果坐标映射问题已修复并增加 14 项回归，核心全量 **177 passed**、后端全量 **243 passed**；结果见 [最终测试记录](final_test_report.md)。前端代码未因整理或 OCR 修复改变，沿用此前 lint/build 和 638 项检查的通过结果，未重复无关检查。
