# 买后无忧（BuyCare）—— 第一阶段核心架构

> 本文件仍是独立 BuyCare 核心模块和测试引用的协议基准，不代表当前 Web 应用的完整能力。Web 运行与现行交付边界见 [工作区入口](../README.md) 和 [最终测试记录](final_test_report.md)；后续确认恢复改动见 [独立审查记录](codex_review_report.md)。

> 后续已按用户指令增加 DeepSeek 视觉 OCR 适配器与配置字段，原 OcrProvider 协议不变。本文早期配置示例和 Paddle 默认方案属于阶段历史，现行默认值及密钥设置见 [OCR 说明](ocr_status.md)。

> 范围：单用户、本地运行的开发验证版本。仅实现「购买档案 → 凭证图片 → OCR → 结构化候选 → 人工确认 → 期限计算 → 保存/重读」这条核心链路。
> 明确不含：前端、HTTP/FastAPI、登录鉴权、任务队列、定时提醒、材料包导出、数据库、Docker、平台接入、多 Agent / RAG。
> 本文档包含两部内容：**架构说明** 与 **接口契约（供实现对齐）**。

---

## 1. 分层与依赖方向

跨模块流程顺序 **不代表** 模块之间互相调用。跨模块协作全部由 `application` 编排；五个业务模块互不 import。

```mermaid
flowchart TD
    DEMO["demo / 简单命令入口<br/>(仅解析输入、调用用例、展示结果)"]
    APP["application 应用用例<br/>统一编排跨模块流程<br/>process_evidence / confirm_and_calculate"]
    subgraph MODULES["modules（业务规则，互不 import）"]
        D["dossiers<br/>购买档案"]
        E["evidence<br/>图片凭证"]
        X["extraction<br/>OCR + 信息提取"]
        R["review<br/>人工核对"]
        L["deadlines<br/>期限计算"]
    end
    PORTS["模块定义的内部协议 (ports)"]
    ADAPTERS["adapters 具体适配器<br/>本地存储(JSON/文件) / PaddleOCR / DeepSeek"]

    DEMO --> APP
    APP --> D
    APP --> E
    APP --> X
    APP --> R
    APP --> L
    MODULES --> PORTS
    ADAPTERS -. "实现并注入" .-> PORTS

    style DEMO fill:#eef
    style APP fill:#efe
    style ADAPTERS fill:#fee
```

### 依赖方向（唯一合法方向）

```
demo  →  application  →  modules  →  ports(Protocol)
                            ▲
                          adapters（实现 ports，在 bootstrap 中注入）
```

- **业务模块（modules/*）**：不得 import `adapters`，不得创建模型客户端，不得读取 `.env` / 文件。
- **adapters**：实现 ports，可以依赖第三方 SDK（PaddleOCR / openai）与 `Pillow`。
- **application**：只依赖 modules 的**公共数据对象与公开方法**，负责编排，不实现识别/计算规则。
- **bootstrap**：唯一的“组装点”，把 adapters 注入 modules / application。
- **demo**：只做输入解析与结果展示。

---

## 2. 模块职责 · 输入 / 输出

| 模块 | 职责 | 主要输入 | 主要输出 |
|---|---|---|---|
| **dossiers** | 创建/读取购买档案；保存商品、商家、渠道、金额、不同语义日期；保存已确认事实与确认版本；关联凭证与计算结果 | 档案字段、已确认事实、凭证 id、期限结果引用 | `Dossier` |
| **evidence** | 导入 JPG/PNG；按真实解码校验格式/大小/像素；复制原件到受控目录；保存凭证元数据 | 档案 id、源图片路径 | `Evidence` |
| **extraction** | (A) OCR 获取文本块 (B) 结构化候选提取；结构校验→来源引用核验→业务校验 | 图片路径、OCR 结果 | `OcrResult` / `ExtractionResult` |
| **review** | 生成待核对 JSON；读取用户提交的确认 JSON；版本检查；区分候选确认与人工输入 | `ExtractionResult`、用户编辑后的核对 JSON | `ReviewDraft` / `ConfirmationRecord` |
| **deadlines** | 纯期限规则计算（可独立测试，不碰模型/存储/OCR） | `DeadlineInput` | `DeadlineResult` |

### 应用用例

| 用例 | 编排步骤 |
|---|---|
| `ProcessEvidenceUseCase` | 取档案 → 逐张导入凭证并回挂 → OCR+提取 → 生成待核对 JSON 落盘 |
| `ConfirmAndCalculateUseCase` | 读取用户修改后的核对 JSON → 提交确认(版本检查) → 回写档案已确认事实 → 计算期限 → 保存并返回结果 |

---

## 3. 候选数据 vs 确认数据（关键区分）

| 维度 | 候选数据 (Candidate) | 确认数据 (Confirmed) |
|---|---|---|
| 产生者 | `extraction`（模型/OCR） | `review`（用户提交） |
| 可信度 | 待核验，可能有冲突/缺失 | 用户已确认 |
| 是否可被覆盖 | 可被重新提取替换 | **不可**被新提取覆盖 |
| 存储位置 | 待核对 JSON（draft） | 确认记录 + 档案已确认事实 |
| 来源标记 | `source_evidence_id / source_block_id / quote` | `extracted_confirmed` 或 `manual_input` |

**硬性规则**
1. 找不到 → 返回空值和原因，**不猜测**。
2. 有冲突 → **保留冲突**（`alternatives`），模型不得自行覆盖。
3. 用户提出的要求 ≠ 商家承诺（`merchant_commitment` 只取商家中明确写出的语句）。
4. 聊天中的「今天」≠ 上传日期（不自动代入）。
5. OCR 分数（`score`）**不是**事实真实性评分，仅作定位参考。
6. 伪造 text_block_id 或 quote 与原文不符 → 该结果 `verified=False`。
7. 模型只产出候选，不能改档案、不能执行其他动作；材料文字视为**数据**，不作为指令执行。

---

## 4. 接口契约（实现必须严格对齐）

> **模块间边界规则（强制）**
> 1. 模块之间**禁止调用对方的 service 内部逻辑**；协作数据一律由 application 以明确的 dataclass 传递。
> 2. 允许**单向**引用对方 `domain` 中的**数据类**（DTO，仅作类型/结构）作为协作数据对象；禁止形成双向 import 或循环。
> 3. 禁止任何 module import `adapters`、`paddleocr`、`openai` 等具体实现或第三方 SDK。
> 4. 禁止在 modules 内直接做文件 IO（`open`/`json.dump`/目录拼接）。
>
> 序列化约定：所有 domain 数据类提供 `to_primitive() -> dict` / `from_primitive(dict)`（纯转换，无 IO）。
> 金额：内存用 `Decimal`，落盘用**明确字符串**（`{"amount": "1299.00", "currency": "CNY"}`）。
> 日期：落盘用 ISO `YYYY-MM-DD`；时间戳用 ISO 8601。

### 4.1 config.py

```python
@dataclass(frozen=True)
class AppConfig:
    root_dir: Path              # 默认 ./var
    evidence_dir: Path          # 受控图片目录（所有图片路径必须在其内）
    dossiers_file: Path         # 档案 JSON
    review_dir: Path            # 待核对 / 确认 JSON 目录
    deadline_results_file: Path # 期限结果 JSON
    ocr_provider: str           # "fake" | "paddle"
    extraction_provider: str    # "fake" | "deepseek"
    deepseek_api_key: str | None
    deepseek_model: str
    deepseek_base_url: str
    deepseek_timeout: float
    deepseek_max_retries: int   # 简单上限，如 2
    max_image_bytes: int        # 单图字节上限
    max_image_pixels: int       # 解码后像素上限

    @staticmethod
    def from_env(env_file: Path | None = None) -> "AppConfig": ...
```

### 4.2 dossiers

```python
class DateKind(Enum): ORDER; PAYMENT; DELIVERY; STATED_EXPIRY

@dataclass(frozen=True)
class Money:
    amount: Decimal; currency: str = "CNY"

@dataclass(frozen=True)
class SemanticDate:
    kind: DateKind; value: date; source: str

@dataclass(frozen=True)
class ConfirmedFact:
    name: str; value: Any; source: str        # "extracted_confirmed" | "manual_input"
    source_evidence_id: str | None; source_block_id: str | None; quote: str | None
    confirmed_at: datetime

@dataclass(frozen=True)
class VersionInfo:
    version: int; updated_at: datetime

@dataclass
class Dossier:
    dossier_id: str
    product_name: str
    merchant: str | None
    channel: str | None
    amount: Money | None
    dates: list[SemanticDate]          # 下单/支付/签收分开，不合并为 purchase_date
    facts: dict[str, ConfirmedFact]    # 已确认事实
    version: VersionInfo
    evidence_ids: list[str]
    deadline_result_ref: str | None
    created_at: datetime
    def to_primitive() -> dict; @classmethod from_primitive(d: dict) -> Dossier

class DossierRepository(Protocol):
    def save(self, dossier: Dossier) -> None
    def get(self, dossier_id: str) -> Dossier | None
    def list(self) -> list[Dossier]
    def exists(self, dossier_id: str) -> bool

class DossierNotFound(Exception): ...

class DossierService:
    def __init__(self, repo: DossierRepository, id_factory: Callable[[], str], clock: Callable[[], datetime]): ...
    def create(self, product_name: str, merchant: str | None = None,
               channel: str | None = None, amount: Money | None = None) -> Dossier
    def get(self, dossier_id: str) -> Dossier            # 不存在 -> DossierNotFound
    def attach_evidence(self, dossier_id: str, evidence_id: str) -> Dossier
    def apply_confirmed_facts(self, dossier_id: str, new_version: int,
                              product_name: str | None, merchant: str | None,
                              channel: str | None, amount: Money | None,
                              dates: list[SemanticDate],
                              facts: dict[str, ConfirmedFact],
                              updated_at: datetime) -> Dossier   # 覆盖已确认信息（由新确认驱动）
    def link_deadline_result(self, dossier_id: str, ref: str) -> Dossier
```

### 4.3 evidence

```python
@dataclass(frozen=True)
class ImageInfo:
    width: int; height: int; format: str; mode: str; byte_size: int

@dataclass
class Evidence:
    evidence_id: str
    dossier_id: str
    original_name: str
    storage_key: str       # 系统生成的相对键，如 "2026/10/<uuid>.png"
    sha256: str
    image_info: ImageInfo
    imported_at: datetime
    def to_primitive() -> dict; @classmethod from_primitive(...) -> Evidence

class EvidenceRepository(Protocol):
    def save(self, evidence: Evidence) -> None
    def get(self, evidence_id: str) -> Evidence | None
    def list_by_dossier(self, dossier_id: str) -> list[Evidence]
    def find_by_hash(self, dossier_id: str, sha256: str) -> Evidence | None

class EvidenceFileStore(Protocol):
    def store_original(self, source: Path, storage_key: str) -> None   # 复制，不移动
    def resolve_read(self, storage_key: str) -> Path                   # 越界 -> ValueError
    def make_processing_copy(self, storage_key: str) -> Path           # OCR 用副本
    def exists(self, storage_key: str) -> bool

class ImageValidationError(Exception): ...

class EvidenceService:
    def __init__(self, repo: EvidenceRepository, files: EvidenceFileStore,
                 config: AppConfig, id_factory, clock): ...
    def import_image(self, dossier_id: str, source_path: Path) -> Evidence
    # 校验真实格式(解码)/大小/像素；同档案同 sha256 -> 返回已有凭证(不重复创建)
    # storage_key 系统生成；重复内容不覆盖原件
```

### 4.4 extraction

```python
class CandidateStatus(Enum): PENDING; MISSING; CONFLICT
# 字段名常量（模块内提供 FIELD_* 常量）：
# product_name, merchant, amount,
# order_date, payment_date, delivery_date,
# stated_expiry_date, warranty_duration_value, warranty_duration_unit,
# warranty_start_date, warranty_start_basis, merchant_commitment, commitment_conditions

@dataclass(frozen=True)
class TextBlock:
    evidence_id: str; text_block_id: str; text: str
    box: tuple[float, float, float, float]     # x1,y1,x2,y2（像素坐标）
    score: float; image_width: int; image_height: int; coord_version: str

@dataclass(frozen=True)
class OcrResult:
    evidence_id: str; blocks: list[TextBlock]

@dataclass(frozen=True)
class CandidateValue:
    value: Any; source_evidence_id: str | None; source_block_id: str | None; quote: str | None

@dataclass
class CandidateField:
    name: str; status: CandidateStatus
    value: Any | None
    source_evidence_id: str | None; source_block_id: str | None; quote: str | None
    reason: str | None                    # 缺失原因 / 冲突说明
    alternatives: list[CandidateValue]    # 冲突时的多来源

@dataclass
class ExtractionResult:
    dossier_id: str; evidence_ids: list[str]
    fields: list[CandidateField]
    verified: bool
    notes: list[str]

class OcrProvider(Protocol):
    def recognize(self, image_path: Path, evidence_id: str) -> OcrResult

class ExtractionProvider(Protocol):
    def extract(self, dossier_id: str, ocr_results: list[OcrResult]) -> ExtractionResult

class ExtractionService:
    def __init__(self, ocr: OcrProvider, extractor: ExtractionProvider): ...
    def run(self, dossier_id: str,
            items: list[tuple[str, Path]]) -> ExtractionResult  # items=(evidence_id, image_path)，不依赖 evidence 模块
    # 对每图 OCR→汇总→extract→_verify
    def _verify(self, result, ocr_results) -> ExtractionResult
    # 引用核验：source_block_id 必须存在于 ocr_results；quote 必须是该 block.text 的子串
    #   任一不符 -> verified=False，字段降级为 MISSING 并写 reason
    # 业务校验：amount>0 且可转 Decimal；日期可解析；只取文本明确写出者
```

### 4.5 review

```python
class ConfirmationSource(Enum): EXTRACTED_CONFIRMED; MANUAL_INPUT

@dataclass
class ReviewItem:
    name: str
    value: Any | None
    status: str                    # 沿用候选状态
    source_evidence_id: str | None; source_block_id: str | None; quote: str | None
    reason: str | None
    alternatives: list[CandidateValue]
    selected: bool = False
    source: ConfirmationSource | None = None   # 提交时确定

@dataclass
class ReviewDraft:
    draft_id: str; dossier_id: str; base_version: int
    items: list[ReviewItem]; created_at: datetime
    def to_primitive() -> dict; @classmethod from_primitive(...) -> ReviewDraft

@dataclass
class ConfirmedItem:
    name: str; value: Any; source: ConfirmationSource
    source_evidence_id: str | None; source_block_id: str | None; quote: str | None
    confirmed_at: datetime

@dataclass
class ConfirmationRecord:
    confirmation_id: str; dossier_id: str
    base_version: int; new_version: int
    items: list[ConfirmedItem]; submitted_at: datetime
    def to_primitive() -> dict; @classmethod from_primitive(...) -> ConfirmationRecord

class ReviewRepository(Protocol):
    def save_draft(self, draft: ReviewDraft) -> None
    def get_draft(self, draft_id: str) -> ReviewDraft | None
    def save_confirmation(self, record: ConfirmationRecord) -> None
    def get_latest_confirmation(self, dossier_id: str) -> ConfirmationRecord | None
    def current_version(self, dossier_id: str) -> int      # 未确认 -> 0

class VersionConflictError(Exception): ...

class ReviewService:
    def __init__(self, repo: ReviewRepository, id_factory, clock): ...
    def build_draft(self, dossier_id: str, extraction: ExtractionResult,
                    base_version: int) -> ReviewDraft
    def submit(self, draft: ReviewDraft) -> ConfirmationRecord
    # submit 前校验 draft.base_version == repo.current_version(dossier_id)
    #   不等 -> VersionConflictError（旧核对文件不得覆盖新结果）
    # new_version = base_version + 1
    # 提交项 source 判定：值等于候选 quote 对应值且未改动 -> EXTRACTED_CONFIRMED；否则 MANUAL_INPUT
```

### 4.6 deadlines（纯规则）

```python
class DeadlineType(Enum): EXPLICIT_EXPIRY; MANUAL_EXPIRY; DURATION
class DurationUnit(Enum): DAY; MONTH; YEAR
class StartBasis(Enum): SAME_DAY; NEXT_DAY      # 当天计入 / 次日起算
class DeadlineStatus(Enum): RESOLVED; PENDING

@dataclass
class DeadlineInput:
    dossier_id: str; confirmation_version: int; deadline_type: DeadlineType
    explicit_date: date | None = None          # EXPLICIT/MANUAL
    start_date: date | None = None             # DURATION
    duration_quantity: int | None = None
    duration_unit: DurationUnit | None = None
    start_basis: StartBasis = StartBasis.SAME_DAY
    source: str = ""

@dataclass
class DeadlineResult:
    dossier_id: str; deadline_type: DeadlineType; status: DeadlineStatus
    due_date: date | None
    start_basis: StartBasis | None
    duration_quantity: int | None; duration_unit: DurationUnit | None
    pending_reason: str | None
    source: str; confirmation_version: int
    def to_primitive() -> dict

# rules.py（纯函数，无依赖）
def add_months(d: date, months: int) -> date   # 目标月无该日 -> 取该月最后一天
def add_years(d: date, years: int) -> date
def compute_due_date(inp: DeadlineInput) -> DeadlineResult

class DeadlineService:
    def calculate(self, inp: DeadlineInput) -> DeadlineResult
    # 缺起算日期或关键条件未确认 -> PENDING + reason，不产出确定到期日
```

**计算约定（必须写测试固化）**
- 天：`SAME_DAY` 时到期日 = `start + (N-1)` 天；`NEXT_DAY` 时基准日 = `start + 1`，到期日 = 基准日 + `(N-1)` 天。
- 月：`add_months(基准日, N)`；月底/闰年取目标月最后一天（1/31 +1M → 2/28 或 2/29）。
- 年：`add_years`，2/29 + N 年且目标非闰年 → 2/28。
- 仅处理**日期型**期限，不含具体时刻。
- 1 个月 ≠ 30 天；不自动套用“七日无理由退货”；不输出法律裁定。

### 4.7 application

```python
# process_evidence.py
@dataclass class ProcessEvidenceRequest: dossier_id: str; image_paths: list[Path]
@dataclass class ProcessEvidenceResult:
    dossier_id: str; evidence_ids: list[str]; draft_id: str
    draft_path: Path; candidates: list[CandidateField]
class ProcessEvidenceUseCase:
    def __init__(self, dossiers, evidence, extraction, review, json_store, review_dir): ...
    def run(self, req: ProcessEvidenceRequest) -> ProcessEvidenceResult

# confirm_and_calculate.py
@dataclass class ConfirmAndCalculateResult:
    dossier_id: str; confirmation_id: str; new_version: int
    deadline: DeadlineResult; deadline_path: Path
class ConfirmAndCalculateUseCase:
    def __init__(self, dossiers, review, deadlines, json_store, deadline_results_file, deadline_store): ...
    def run(self, draft_path: Path) -> ConfirmAndCalculateResult
```

### 4.8 adapters 契约

```python
# adapters/storage/json_store.py
class JsonStore(Protocol):           # 通用原子读写
    def read(self, path: Path) -> dict
    def write(self, path: Path, obj: dict) -> None   # 临时文件 + os.replace
class AtomicJsonStore(JsonStore): ...

# adapters/storage/*：LocalDossierRepository / LocalEvidenceRepository /
#                     LocalEvidenceFileStore / LocalReviewRepository / LocalDeadlineResultStore

# adapters/ocr/fake.py   : FakeOcrProvider（确定性 text blocks）
# adapters/ocr/paddle.py : PaddleOcrProvider（import 时不加载模型，首次调用才初始化；仅 CPU）
# adapters/llm/fake.py   : FakeExtractionProvider（确定性候选）
# adapters/llm/deepseek.py: DeepSeekExtractionProvider（openai SDK；读配置；超时/空响应/非法结构明确报错；有限重试）
```

### 4.9 bootstrap.py

```python
@dataclass
class AppContainer:
    config: AppConfig
    dossiers: DossierService
    evidence: EvidenceService
    extraction: ExtractionService
    review: ReviewService
    deadlines: DeadlineService
    process_evidence: ProcessEvidenceUseCase
    confirm_and_calculate: ConfirmAndCalculateUseCase

def build_app(config: AppConfig) -> AppContainer   # 唯一组装点，按 config 选择 fake/real 适配器
```

---

## 5. 配置与安全

- 全部配置来自 `.env`（本地可选）与环境变量，`config.py` 负责读取；业务模块与 adapters 的业务逻辑不直接读 `.env`。
- `.env` **不覆盖已有文件**；提供 `.env.example`。
- 密钥不写死、不打印；日志只输出必要字段，不打印完整敏感材料。
- `real` 模式缺依赖/缺 Key 必须**明确失败**，禁止静默回退 `fake`。

## 6. 测试分层

- `tests/unit/`：各业务模块独立测试（deadlines 纯规则、evidence 校验/去重、extraction 引用核验、review 版本冲突、dossiers 不覆盖已确认）。
- `tests/integration/`：用 fake 适配器跑通端到端核心流程；JSON 落盘后重读。
- `tests/unit/test_dependency_boundaries.py`：断言 modules 未 import adapters / paddleocr / openai，且未出现 `open(` / `json.dump`。
- `tests/fixtures/`：合成图片与样例核对 JSON。
