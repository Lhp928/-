<!-- 从原工作区 README 迁移；命令均在 backend 目录执行。 -->

# BuyCare 核心命令行工具

下面保留独立核心包的使用方法。核心 CLI 使用 JSON 存储；Web 后端使用 SQLite，两条入口的资料库没有自动迁移或同步。

## 功能

单用户、本地运行的命令行工具，核心链路：

```
创建购买档案 → 导入凭证图片 → OCR → AI 结构化候选 → 用户确认/修改/补充 → 期限计算 → 保存并可重读
```

## 快速开始

### 环境要求

- Python 3.11+
- [uv](https://github.com/astral-sh/uv)（推荐）或 pip

### 安装

```bash
# 使用 uv（推荐）
uv venv .venv --python 3.11
.venv\Scripts\activate
uv pip install -e .

# 或使用 pip
python -m venv .venv
.venv\Scripts\activate
pip install -e .
```

### 显式 fake 演示模式（无需网络/密钥）

```bash
# 1. 创建购买档案
python -m buycare.demo --mode fake init --product "智能手表X1运动版" --merchant "星辰数码旗舰店" --amount 1299.00

# 2. 导入凭证图片并生成待核对 JSON
python -m buycare.demo --mode fake process --dossier <dossier_id> --image receipt.png

# 3. 编辑待核对 JSON（置 selected=true 并补齐缺失字段），然后确认
python -m buycare.demo --mode fake confirm --draft var/review/<draft_id>.json
```

### real 模式（DeepSeek 视觉 OCR + 字段提取）

```bash
# 普通安装已包含云端 OCR 依赖，不需要本地模型
pip install -e .

# 配置密钥
# CLI 和 Web 均从 backend 目录运行并读取该目录的 .env；两者数据格式不互通。
# .env 不存在时才参考 .env.example 创建，保留已有配置。
# 在服务端 .env 填入 BUYCARE_DEEPSEEK_API_KEY，不放进前端。

# 使用 --mode real
python -m buycare.demo --mode real init --product "智能手表X1运动版"
python -m buycare.demo --mode real process --dossier <id> --image receipt.png
python -m buycare.demo --mode real confirm --draft var/review/<draft_id>.json
```

## 架构

```
demo（解析输入 + 展示）
  └── application（编排用例）
        ├── process_evidence     导入凭证 → OCR → 提取 → 生成待核对草稿
        └── confirm_and_calculate  确认草稿 → 保存事实 → 计算期限 → 持久化
              └── modules（业务逻辑，互不 import）
                    ├── dossiers   购买档案
                    ├── evidence   凭证图片
                    ├── extraction OCR + AI 结构化提取
                    ├── review     待核对 / 确认
                    └── deadlines  期限计算（纯规则，零依赖）
              └── ports（协议接口）
                    └── adapters（实现 ports，在 bootstrap 注入）
                          ├── storage  本地 JSON 原子写
                          ├── ocr      DeepSeek Vision / Fake / 可选旧 Paddle
                          └── llm      DeepSeek / Fake
```

### 关键设计约束

- **业务模块不 import adapters / paddleocr / openai**，不读 .env；既有 EvidenceService 在冻结端口下保留图片读取与 Pillow 校验，属于已记录的架构取舍
- **跨模块协作由 application 编排**，模块间不互相 import service
- **bootstrap 是唯一组装点**，real 模式缺依赖/Key 明确失败，禁止静默回退 fake
- **金额用 Decimal**，落盘用明确字符串
- **AI 候选与人工确认分别保存**，重新提取不覆盖已确认信息
- **期限计算纯规则、零依赖**，1 个月 ≠ 30 天，缺起算日 → PENDING

核心确认流程在 `var/confirmation-intents/` 保存恢复记录，并使用确认锁。普通失败或进程中断后，重试同一份草稿会完成原确认版本；改变草稿或已经存在更新版本时拒绝覆盖。该目录中的 JSON 和锁文件属于持久化数据，不能作为缓存清理。升级前没有恢复记录的历史半提交资料须先人工核对。

## 测试

```bash
# 全量测试
python -m pytest tests -v

# 仅单元测试
python -m pytest tests/unit -v

# 仅集成测试
python -m pytest tests/integration -v

# 依赖边界测试
python -m pytest tests/unit/test_dependency_boundaries.py -v
```

## 配置

通过环境变量或 `.env` 文件配置（前缀 `BUYCARE_`）：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `BUYCARE_ROOT_DIR` | `./var` | 数据根目录 |
| `BUYCARE_OCR_PROVIDER` | `deepseek_vision` | 云端 OCR；可显式使用 `fake` 测试或旧 `paddle` |
| `BUYCARE_OCR_MODEL` | `deepseek-flash` | 支持图像的 OCR 模型，不能用文本模型代替 |
| `BUYCARE_OCR_TIMEOUT` | `30` | 单图 OCR 结果等待预算（秒），不自动重试；同步阻塞返回边界见 OCR 说明 |
| `BUYCARE_EXTRACTION_PROVIDER` | `deepseek` | 提取提供方：`fake` / `deepseek` |
| `BUYCARE_DEEPSEEK_API_KEY` | — | DeepSeek API 密钥 |
| `BUYCARE_DEEPSEEK_MODEL` | `deepseek-flash` | OCR 文本的结构化提取模型 |
| `BUYCARE_DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | DeepSeek API 地址 |
| `BUYCARE_DEEPSEEK_TIMEOUT` | `30` | 请求超时（秒） |
| `BUYCARE_DEEPSEEK_MAX_RETRIES` | `2` | 最大重试次数 |
| `BUYCARE_MAX_IMAGE_BYTES` | `10485760` | 图片最大字节数（10 MiB） |
| `BUYCARE_MAX_IMAGE_PIXELS` | `40000000` | 图片最大像素数 |

## 项目结构

```
src/buycare/
  config.py              应用配置（唯一读 .env 的地方）
  bootstrap.py           唯一组装点（创建 adapters 并注入）
  demo.py                命令行演示入口
  application/           用例编排层
  modules/               业务逻辑层（5 个独立模块）
  adapters/              适配器层（storage / ocr / llm）
tests/
  unit/                  单元测试
  integration/           集成测试（端到端 fake 流程）
  fixtures/              测试工具
docs/
  core_architecture.md   架构与冻结接口契约
```
