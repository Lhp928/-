# backend 迁移方案（→ aftercare-assistant/backend）

> 状态：**已执行**（2026-10-13）。采用方案 A：`backend/` 已迁移至 `aftercare-assistant/backend/`，`buycare` 已可编辑安装，路径修复与验证均已完成。

## 1. 迁移前检查结论

### 1.1 git 状态

- 当前沙箱**未提供 `git` 命令**，无法执行 `git status` / `git log`。
- 根目录 `project/` 顶层（`backend/`、`src/`、`tests/`、`docs/`、`pyproject.toml`、`requirements.txt`、`README.md` 等）**不在任何可见 git 仓库内**。
- `aftercare-assistant/` **本身是一个独立 git 仓库**（含 `aftercare-assistant/.git`），前端代码受其管理。
- **影响**：把 `backend/` 移入 `aftercare-assistant/` 后，backend 会**进入该独立仓库的工作区**，从此纳入其版本管理。这是本次迁移最主要的语义变化，需要用户确认是否符合预期。

### 1.2 后端启动方式

- 启动命令（当前）：`cd backend` 后
  `uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000`
- 默认端口 **8000**；应用工厂为 `backend/app/main.py:create_app`。
- 前置条件：`buycare` 包可被导入（`uv pip install -e .` 安装 `src/buycare`，或把 `../src` 加入 `PYTHONPATH`）。
- 配置来源：`backend/app/core/config.py` 的 `Settings.from_env()`，环境变量前缀 `BUYCARE_`；`.env` 为**相对当前工作目录**查找。

### 1.3 pytest 配置（两处）

| 位置 | 内容 | 迁移后 |
| --- | --- | --- |
| 根 `pyproject.toml` | `[tool.pytest.ini_options] pythonpath=["src"] testpaths=["tests"] addopts="-q"` | 该配置服务于根 `tests/`（CLI 测试），**不属于 backend** |
| `backend/pytest.ini` | `[pytest] testpaths = tests` | 相对 backend 目录，随目录整体移动，**无需改** |

### 1.4 路径依赖（逐项核实）

| 文件:行 | 依赖 | 类型 | 迁移后是否需改 |
| --- | --- | --- | --- |
| `backend/app/repositories/database.py:16` | `Path(__file__).resolve().parents[2] / "migrations"` | 基于 `__file__` | **否**。移动后 `parents[2]` 仍为 `backend/`，`migrations/` 仍命中 |
| `backend/tests/conftest.py:11-15` | `_ROOT = parents[1].parent`，把 `_ROOT/"src"` 加入 `sys.path` | 相对 `__file__` | **是**。移动后 `_ROOT/"src"` = `aftercare-assistant/src`（**不存在**），`buycare` 实际在 `project/src` |
| `backend/app/core/config.py:92` | `Path(".env")` | 相对**当前工作目录** | 视启动目录而定；从 `aftercare-assistant/backend` 启动则仍可用 |
| `backend/app/integrations/*.py` | `from buycare...` | 跨目录包依赖 | **是（耦合点）**。依赖根 `src/buycare` |
| `backend/README.md:28-36` | `cp backend/.env.example ...`、`uv pip install -r backend/requirements.txt`、`cd backend` | 文档命令 | **是**，路径需更新 |

### 1.5 前端调用后端地址配置（与目录结构解耦）

- `aftercare-assistant/frontend/vite.config.ts`：`server.proxy['/api'].target = 'http://127.0.0.1:8000'`。
- `frontend/.env.example`：`VITE_DATA_MODE=local`（联调时改 `api`）。
- `frontend/src/services/http.ts`：`BASE_URL = '/api/v1'`。
- **结论**：前端通过**网络代理**访问后端，与后端所在目录无关。只要后端仍在 `127.0.0.1:8000` 启动，`npm run dev` 与 uvicorn 即可正常通信，**无需因迁移修改前端**（CORS 由后端 `BUYCARE_FRONTEND_ORIGIN` 控制）。

## 2. 当前结构

```
project/
├── backend/
│   ├── app/          # api/ schemas/ application/ modules/ repositories/ integrations/ jobs/ core/ + main.py
│   ├── migrations/   # 0001_init.sql
│   ├── tests/        # conftest.py support.py test_*.py（共 7 个）
│   ├── .env.example
│   ├── pytest.ini
│   ├── README.md
│   └── requirements.txt
├── src/              # buycare 包（backend 依赖）
├── tests/            # CLI 测试
├── docs/
├── aftercare-assistant/
│   ├── .git/         # 独立仓库
│   ├── frontend/
│   └── ...
├── pyproject.toml
├── requirements.txt
├── README.md
└── _tmp_config_check.py   # 临时脚本（疑似可清理）
```

## 3. 目标结构

```
project/
├── src/              # buycare 包（保持不动）
├── tests/            # CLI 测试（保持不动）
├── docs/
└── aftercare-assistant/
    ├── .git/
    ├── frontend/
    └── backend/      # ← backend 整体迁移至此
        ├── app/
        ├── migrations/
        ├── tests/
        ├── .env.example
        ├── pytest.ini
        ├── README.md
        └── requirements.txt
```

迁移原则：backend **代码结构、模块边界、API 路径、数据模型、测试逻辑均不变**，仅改变物理位置。

## 4. 需要修改的路径清单

| # | 文件 | 现状 | 迁移后修改 |
| --- | --- | --- | --- |
| 1 | `aftercare-assistant/backend/tests/conftest.py:11-15` | `_ROOT/"src"` → `project/src` | 改为指向 `buycare` 真实位置（见方案 A/B） |
| 2 | `aftercare-assistant/backend/README.md` | `cp backend/.env.example`、`-r backend/...`、`cd backend` | 路径前缀改为相对 `aftercare-assistant/backend` |
| 3 | `backend/.env.example` / 根 `.env.example` | 相对路径说明 | 核对 `.env` 查找位置（相对启动 CWD） |
| 4 | `backend/pytest.ini` | `testpaths = tests` | 无需改（相对目录） |
| 5 | `backend/app/repositories/database.py` | `parents[2]/migrations` | 无需改（`__file__` 相对） |

**方案 A（推荐）**：迁移后 `buycare` 通过 `pip install -e .`（在 `project/` 或安装 `src/buycare`）安装为正式包，`conftest.py` 去掉硬编码 `sys.path` 注入，改为依赖已安装包。解耦最彻底。
**方案 B（最小改动）**：`conftest.py` 中把 `_ROOT / "src"` 改为显式指向 `project/src`（如 `parents[3] / "src"`）或读取环境变量 `BUYCARE_SRC`。改动小，但仍保留跨目录硬依赖。

## 5. 风险点

1. **[高] git 归属变化**：`aftercare-assistant/` 是独立 git 仓库，backend 移入后进入其工作区，版本管理语义变化。若 backend 原本应属于根级项目/另一仓库，需先确认。
2. **[高] 跨目录依赖 `src/buycare`**：backend 不迁移 `src/`，`conftest.py` 的 `_ROOT/"src"` 注入在移动后失效，必须修复，否则后端测试无法导入 `buycare`。
3. **[中] `.env` 相对 CWD**：`config.py:92` 以启动目录查找 `.env`。迁移后**必须从 `aftercare-assistant/backend` 目录启动**，否则读不到配置。
4. **[中] 测试执行路径**：根 `pyproject.toml` 的 pytest 配置（`pythonpath=["src"]`、`testpaths=["tests"]`）不会作用于 backend；需在 `aftercare-assistant/backend` 内执行 `pytest`，或显式指定 `backend/pytest.ini`。
5. **[低] 缓存/临时文件**：`backend/.pytest_cache` 建议不迁移；根 `_tmp_config_check.py` 为临时脚本，建议清理（待确认）。
6. **[低] 无 git 命令**：沙箱无法用 `git mv` 保留历史，只能用文件系统移动。如需保留历史须由用户在有 git 的环境操作。

## 6. 迁移后验证清单

- [x] `aftercare-assistant/backend/tests/conftest.py` 路径修复后，在 `aftercare-assistant/backend` 执行 `python -m pytest tests -q` 全部通过（**50 passed**）。
- [x] `GET /api/v1/health` 返回 **200** `{"data":{"status":"ok","database":"ok"}}`（http ASGI 客户端进程内调用，非 socket）。
- [x] 根 CLI 测试 `python -m pytest tests -q` 仍通过（**138 passed**），确认未受影响。
- [ ] 前端 `npm run build`（沙箱**无 Node/npm**，未执行）。
- [x] 从 `aftercare-assistant/backend` 目录启动后端，确认能读到 `.env` 与 `migrations/`。

## 7. 待确认事项

1. backend 移入 `aftercare-assistant/`（独立 git 仓库）是否符合预期？
2. `buycare` 依赖采用**方案 A（安装为包，推荐）**还是**方案 B（改 conftest 路径）**？
3. 是否清理根目录临时文件 `_tmp_config_check.py`？
4. 是否连同 `backend/.pytest_cache` 一并迁移（建议不迁移）？