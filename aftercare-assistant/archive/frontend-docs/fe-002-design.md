---
title: FE-002-A 手动添加物品 · 原型与架构设计
feature: FE-002-A
status: R4 原型、B1、B2、B3 本地手动添加主流程已验收
---

# 售后有据 · 手动添加物品 设计文档（FE-002-A-R4）

- **Feature 标识**：FE-002-A-R4
- **范围**：手动添加物品表单、交互原型、架构设计
- **视觉依据**：`design/apple-prototype.html`（已验收 FE-001 工作区）
- **本轮交付**：`design/fe-002-create-item.html`（独立原型）+ `docs/fe-002-design.md`（本文）
- **约束**：本轮只做设计，不修改 `frontend/` 业务代码，不安装依赖

---

## 1. 功能范围与字段规则

### 1.1 后续实现范围

打通「手动录入 → 保存 → 列表更新 → 查看详情 → 刷新保留」。

**不涉及**：OCR、文件上传、登录、云同步、编辑、删除、导出。

### 1.2 字段规则

| 字段 | 必填 | 校验规则 | 默认值 | 存储 |
|---|---|---|---|---|
| 物品名称 | ✅ | trim 后 1–60 字符，禁止纯空格 | — | `item.name` |
| 型号 | 否 | ≤ 60 字符，trim | `''` | `item.model` |
| 分类 | 否 | 限定选项：未分类 / 数码 / 家电 / 家居 / 其他 | `'未分类'` | `item.category` |
| 商家 | 否 | ≤ 60 字符，trim | `''` | `item.merchant` |
| 实付金额 | 选填（空白=未知） | 空白→`null`；数字≥0，最多两位小数；上限 999,999.99 元（99,999,999 分）；允许 0 | `null` | `item.priceInCents: number \| null` |
| 购买日期 | 选填（空白=未知） | 有效 YYYY-MM-DD，禁止未来日期（本地日期比较）；空白→`null` | `null` | `item.purchaseDate: string \| null` |
| 商家承诺 | 否 | ≤ 500 字符，trim | `''` | `item.quote` |

### 1.3 自动填充规则（禁止事项）

- **不**根据购买日期或承诺文字自动推算 `deadline` —— 手动保存后 `deadline` 为 `null`，`duration` 为 `''`，`missing` 为 `''`。
- 新物品统一 `status: 'pending'`，不因保存就宣称已核对。
- 新物品无凭证：`files: []`，`events: []` —— 不能伪造上传记录、商家确认或 OCR 结果。
- 未指定分类时使用「未分类」和通用物品图形（`icon: 'package'`，`art: 'generic'`），不画成耳机。
- 数据来源标记：新增 `item.source: 'manual' | 'sample'` 字段，区分手动录入与合成样本。

### 1.4 金额处理

```
UI 输入 → 字符串（允许小数点） → trim
  → 空串 → null（未知）
  → 有效数字 → parseFloat → ×100 → Math.round → 整数分
  → 校验：≥ 0，≤ 99_999_999 分
```

展示层（`ItemOverview.priceLabel`）需兼容 `priceInCents` 为 `null` 时显示「待补充」。

### 1.5 日期处理

- 空白 → `null`（未知）。
- 无效格式 / 未来日期 → 字段错误，不写入 store。
- **日期比较使用本地日期**（`new Date(year, month, day)`），避免 UTC 解析把今天判为未来。
- 排序时 `null` 置底（新→旧，null 排在最后）。

### 1.6 校验与提交行为

- **名称为空时允许点击保存** → 触发校验，聚焦名称字段并显示错误（不通过禁用按钮阻止用户操作）。
- 输入改回初始值后，`isDirty` 应为 `false`（与初始快照比较，而非简单判断是否有过输入）。
- 保存中防止重复提交（按钮 disabled + 文字变化），**保存过程中锁定表单编辑和演示结果选择**。
- 保存时**捕获已校验的草稿快照**，结果读取此快照而非随后被修改的输入。
- 取消/重开表单时，清除未完成的 `setTimeout` 回调（原型专用延迟计时器），防止旧回调突然弹出成功结果。
- 放弃之后，旧任务不能显示成功、失败或抢走焦点。

---

## 2. 目录树与职责

沿用现有 `frontend/src/` 结构，新增文件如下：

```
frontend/src/
├── types/
│   ├── item.ts                         # 修改：priceInCents: number | null；新增 source: 'manual'|'sample'
│   ├── item-form.ts                    # 新增：表单草稿类型 DraftItem、校验错误类型 FieldErrors
│   └── storage.ts                      # 新增：存储版本、序列化 schema
├── stores/
│   └── items.ts                        # 新增：Pinia store —— 已保存物品的唯一响应式数据源
├── composables/
│   ├── itemsWorkspaceContext.ts        # 现有：provide/inject 键
│   ├── useItemsWorkspace.ts            # 现有：直接读 store 并派生搜索/筛选/详情/计数
│   ├── useItemForm.ts                  # 新增：表单草稿 + 校验 + 提交状态 + 防重复提交
│   ├── useConfirmExit.ts               # 新增：修改后退出的确认对话框状态
│   └── useFocusTrap.ts                 # 新增：对话框焦点限制
├── services/
│   └── items.ts                        # 修改：初始化数据 + 新增保存的业务入口；**不 import Pinia**
├── storage/                            # 新增：唯一访问 localStorage 的层
│   ├── items-storage.ts                # 读写 localStorage，版本迁移，schema 校验
│   └── storage-keys.ts                 # 常量键名
├── views/
│   ├── ItemsWorkspace.vue              # 现有：局部状态控制 ItemFormDialog 打开/关闭
│   └── (不新增 CreateItemView.vue)
├── components/items/
│   ├── ItemForm.vue                    # 新增：表单 UI，受控输入 + 字段错误
│   ├── ItemFormDialog.vue              # 新增：桌面对话框壳（scrim + focus trap）；手机全屏层
│   └── ItemFormField.vue               # 新增：通用字段 label + input + error 组合
└── utils/
    ├── validate.ts                     # 新增：纯校验函数（name/amount/date），禁副作用
    ├── format.ts                       # 新增：金额/日期格式化（与展示层共用）
    └── id.ts                           # 新增：生成唯一 id
```

### 2.1 现有文件修改清单

| 文件 | 修改内容 |
|---|---|
| `types/item.ts` | `priceInCents: number → number \| null`；新增 `source: 'manual' \| 'sample'`；新增 `package` 到 `IconKind`，`generic` 到 `ArtKind` |
| `services/items.ts` | 保留初始化数据入口；新增 `saveItem(draft)` 业务入口；**不 import Pinia** |
| `composables/useItemsWorkspace.ts` | **直接读 store 派生 `items`**，不通过 `getItems()` 包装；新增 `counts` 兼容 `source` 字段 |
| `views/ItemsWorkspace.vue` | 局部状态控制 `ItemFormDialog` 打开/关闭（不新增 `/items/create` 路由） |
| `components/items/ItemsToolbar.vue` | 「添加」按钮解除禁用，触发局部状态 |
| `components/items/ItemOverview.vue` | 兼容 `priceInCents === null` 显示「待补充」；`source === 'manual'` 时显示「手动录入 · 未核对」 |
| `components/items/ItemDetail.vue` | `art === 'generic'` 时渲染通用包裹图形（产品大图所在位置） |
| `components/items/ItemListRow.vue` | 新增 `IconKind.package` 映射 `Package` 图标 |
| `components/evidence/EvidenceList.vue` | `source === 'manual' && files.length === 0` 时显示「暂无凭证 · 手动录入」 |

### 2.2 禁止修改

- `mocks/items.ts` —— **运行时不得修改样本**；本次类型迁移允许给 4 个样本补充 `source: 'sample'`。
- 路由 `q/filter/id` 语义 —— 不复制进 Pinia。
- `provide/inject` 工作区单实例结构。

### 2.3 mocks 约束说明

- `mocks/items.ts` 导出 `readonly Item[]`，运行时不可变。
- 本次类型迁移新增必填字段 `source`，允许在类型定义迁移时给 4 个合成样本统一补充 `source: 'sample'`。
- 初始化样本由 `services/items` 读取，经 `storage` 写入成功后交给 `store`。

---

## 3. 状态归属、依赖方向与禁止事项

### 3.1 依赖方向

```
views/components → composables → Pinia store → services → storage → localStorage
types 与纯校验工具（utils/validate）可供上层使用，禁止反向依赖。
```

**关键约束**：
- `services/items.ts` **不得 import 或调用 Pinia**。
- `useItemsWorkspace` **直接读 store 并派生**搜索、筛选、详情和计数，不通过 service 包装。
- `getItemById` 的查询放在 store/派生逻辑中，不反向调用 service。
- `services/items` 负责初始化数据和新增保存的业务入口。
- `storage` 负责序列化、版本/schema 校验和 localStorage 读写。
- **删除 `services/storage.ts` 规划**（职责重复）。

### 3.2 实施顺序

```
types/validate → storage → service → store → UI
```

1. 类型与校验：`types/item.ts`、`types/item-form.ts`、`utils/validate.ts`
2. 存储层：`storage/items-storage.ts`、`storage/storage-keys.ts`
3. 服务层：`services/items.ts`（初始化 + `saveItem()`，不 import Pinia）
4. 状态层：`stores/items.ts`（Pinia store，显式 save → storage 流程）
5. UI 层：`composables/useItemForm.ts`、`useConfirmExit.ts`、`useFocusTrap.ts`、组件、视图

### 3.3 状态归属

| 状态 | 归属 | 说明 |
|---|---|---|
| 已保存物品列表 | **Pinia store `useItemsStore`** | 唯一响应式数据源；localStorage 持久化 |
| 表单草稿 + 字段错误 + 提交状态 | **composable `useItemForm`** | 不进 store，组件卸载即丢弃 |
| 搜索词 `q`、筛选 `filter`、选中 `id` | **路由 query/params**（现有） | 不复制进 Pinia |
| 工作区实例 | **provide/inject**（现有 FE-001-R2） | AppLayout 创建，ItemsWorkspace 消费 |
| 对话框焦点限制 | **composable `useFocusTrap`** | 临时状态，不持久化 |
| 未保存退出确认 | **composable `useConfirmExit`** | 临时状态 |

### 3.4 禁止事项

- ❌ 表单草稿和错误写入 Pinia store（store 只存已保存数据）。
- ❌ 把 `q/filter/id` 复制进 Pinia。
- ❌ 创建第二套物品数据（`useItemsWorkspace` 直接读 store）。
- ❌ storage 层以外直接访问 localStorage。
- ❌ 保存失败时更新列表或显示成功。
- ❌ 自动推算 `deadline` / 默认 0 金额 / 伪造凭证。
- ❌ 把手动录入标记为「合成样本」。
- ❌ 引入新依赖（如表单库、Zod）。
- ❌ 用 `$subscribe + debounce` 作为本期保存机制（改为显式 save → storage 流程）。

---

## 4. 存储设计

### 4.1 存储键与版本

```
key: 'aftercare.items'
value: JSON.stringify({ v: 1, items: Item[] })
```

- `v` 为 schema 版本号，用于未来迁移。
- 首次加载：若 `localStorage.getItem(key) === null`，写入 4 个合成样本（`source: 'sample'`）。

**注意**：读取伪代码使用 `raw === null`，不用 `!raw`（空字符串、坏 JSON、错误版本、无效条目均属于读取错误）。

### 4.2 读取校验

```
raw = localStorage.getItem(key)
if (raw === null) → 首次加载，写入样本
parsed = JSON.parse(raw)
// 整份校验失败即禁止写入，不跳过坏条目
if (!parsed || parsed.v !== 1 || !Array.isArray(parsed.items)) → 读取失败，不覆盖
parsed.items.forEach(item => validateItem(item))  // 字段类型 + 必填检查
  → 无效条目：整份失败，不覆盖原数据，UI 提示「数据读取失败，请检查浏览器存储」
```

**关键规则**：
- 只有 `getItem` 返回 `null` 才表示首次使用。
- **空数组 `[]` 是合法的空 items**，不能重新填入示例数据。
- 本期采用**整份校验失败即禁止写入**的方案：不跳过坏条目后继续写回，不自动重置或覆盖原始数据。
- 首次示例初始化写入失败的状态：不宣称已保存，UI 提示「示例数据加载失败」。

### 4.3 写入规则（保存流程）

```
校验草稿 → 构造候选记录集合 → service/storage 写入成功
  → 更新 Pinia 已保存数据 → 关闭表单并进入新物品详情
```

**写入失败**：
- Pinia 列表及计数保持原样。
- 保留草稿，显示失败并允许重试。
- **不得**先插入列表再等待保存，也不得伪造成功。

### 4.4 样本 `source` 字段补齐

- 现有 `mocks/items.ts` 中 4 个合成样本需补充 `source: 'sample'`。
- 类型定义中 `source` 为必填字段，迁移时需确保所有样本包含该字段。
- 初始化样本由 `services/items` 读取，经 `storage` 写入成功后交给 `store`。

---

## 5. 交互流程与异常状态

### 5.1 正常流程

```
用户点击「添加」 → ItemsWorkspace 局部状态打开 ItemFormDialog
  → 桌面：打开对话框（scrim + focus trap）；手机：全屏层
  → 焦点自动进入「物品名称」
  → 用户填写 → 字段校验实时反馈
  → 点击「保存」
    → 全局校验 → 有错：聚焦第一个错误字段
    → 无错：保存中状态（按钮 disabled，文字变化，锁定表单编辑和演示结果选择）
      → 捕获已校验的草稿快照
      → 构造 Item { source: 'manual', status: 'pending', files: [], events: [], ... }
      → service.saveItem() → storage 写入
      → 成功 → 更新 Pinia → 关闭表单 → 进入 /items/:newId，清空 q/filter（使新物品可见）
```

### 5.2 异常状态

| 状态 | 触发 | UI 表现 |
|---|---|---|
| 字段错误 | 输入不合规或名称为空 | 错误紧邻字段，输入内容保留，红色文字 + 红色边框 + `aria-invalid` |
| 保存中 | 点击「保存」 | 本期采用「保存中不能退出」：禁用全部表单字段、演示控制、顶部/底部保存和关闭/返回/取消 |
| 保存失败 | storage 写入失败 | toast「模拟保存失败，请重试」，保留草稿，字段重新可编辑 |
| 未保存退出 | 修改后点击「取消/遮罩/Esc」（仅非保存中） | 确认对话框「放弃已填写的内容？」→ 继续填写 / 放弃 |
| 保存成功 | 写入完成 | 只显示成功弹窗，不允许退出确认同时存在 |

### 5.3 对话框行为（桌面）

- 打开时：焦点进入「物品名称」（删除 activeElement 不为 body 就跳过的判断）；`#workspace-background` 设为 inert。
- Esc 关闭：保存中不响应 Esc。
- 焦点限制：Tab/Shift+Tab 不跳出对话框（focus trap，过滤 disabled、CSS 隐藏、inert 祖先元素；桌面不能把隐藏的手机按钮作为循环起点）。
- 关闭后：焦点恢复到「添加」按钮。
- 遮罩点击：同 Esc 逻辑（保存中不响应）。
- 取消/重开时：清除未完成的 `setTimeout` 回调（原型专用延迟计时器）与延迟聚焦任务；延迟聚焦执行前检查目标仍显示且无 inert 祖先。

### 5.4 确认退出焦点处理（inert 作用范围）

DOM 结构：`#app` 下新增 `#workspace-background` 只包装标题、工作区预览、添加入口；主表单、确认框、成功框均位于其外。

| 状态 | 背景 `#workspace-background` | 主表单 | 确认框 | 成功框 |
|---|---|---|---|---|
| 打开主表单 | inert | 可用，名称获焦 | 隐藏 | 隐藏 |
| 打开退出确认 | 继续 inert | inert | 可用，获焦 | 隐藏 |
| 继续填写 | 保持 inert | 解除 inert，恢复原焦点 | 隐藏 | 隐藏 |
| 保存成功 | 保持 inert | 隐藏 | 隐藏 | 可用，获焦 |
| 关闭全部 | 解除 inert | 隐藏 | 隐藏 | 隐藏 |

- 活动弹窗不能有 inert 祖先；不能靠移除子节点 inert 抵消祖先的 inert。
- 打开确认前记录焦点；确认显示后主表单设为 inert，背景保持 inert。
- 放弃时：关闭所有弹层，恢复「添加物品」按钮焦点。

### 5.5 手机全屏层

- 固定顶部工具栏：返回按钮 + 标题 + 保存按钮（触控高度 ≥44px）。
- 顶部和底部保存按钮共用提交逻辑与 disabled 状态。
- 仅主表单使用手机全屏样式；退出确认保持居中覆盖弹窗。
- 正文可滚动。
- 输入框 `font-size: 16px` 防 iOS 缩放。
- 软键盘弹出时，滚动使当前字段可见。

### 5.6 路由与状态

- **不新增 `/items/create` 路由**（降低复杂度）。
- 在现有 `ItemsWorkspace.vue` 中用局部状态控制 `ItemFormDialog` 打开/关闭。
- 打开/取消不修改 `q/filter/id`。
- 保存成功后进入新 `id`，并清除会隐藏它的 `q/filter`。
- 未保存修改的路由离开与刷新处理（仅草稿未保存时拦截，保存成功后的程序导航不再触发放弃确认）：
  - 刷新/关闭页面：`beforeunload` 事件。
  - 离开路由组件：`onBeforeRouteLeave`。
  - 复用组件时 params/query 变化：`onBeforeRouteUpdate`。

---

## 6. 对现有组件的影响

### 6.1 `ItemDetail` 兼容通用图形（产品大图所在位置）

- `art === 'generic'` 时渲染 CSS 包裹图形（矩形 + 胶带），不画成耳机。
- 产品大图位于 `ItemDetail`，不在 `ItemOverview`。

### 6.2 `ItemOverview` 兼容手动录入

- `priceInCents === null` 时金额显示「待补充」而非 `¥0.00`。
- `source === 'manual'` 时在概览底部显示「手动录入 · 未核对」。

### 6.3 `ItemListRow` 兼容通用图标

- 新增 `IconKind.package` 映射 `lucide-vue-next` 的 `Package` 图标。

### 6.4 来源文案检查

- 概览、凭证、时间线、全局页脚均检查来源文案。
- 手动录入**不能**继续显示「合成样本」或暗示商家已确认。

### 6.5 未知状态显示

- 未知金额：显示「待补充」。
- 未知商家：显示「—」。
- 未知日期：显示「待补充」。
- 未知承诺：显示「—」。
- 无凭证：`source === 'manual'` 时显示「暂无凭证 · 手动录入」。
- 无事件：显示「暂无时间线记录」。

### 6.6 排序规则

- 购买日期降序（新→旧）。
- 未知日期（`null`）置底。
- 相同日期的稳定排序（保持原始顺序）。

### 6.7 `useItemsWorkspace` 兼容

```ts
// 现有：const items = computed(() => getItems())
// 改为：直接读 store
import { useItemsStore } from '@/stores/items'

const store = useItemsStore()
const items = computed(() => store.items)
```

---

## 7. 后续分步实现计划

| 步骤 | 内容 | 依赖 |
|---|---|---|
| 1 | 修改 `types/item.ts`：`priceInCents: number \| null`，新增 `source`、`IconKind.package`、`ArtKind.generic` | — |
| 2 | 新增 `utils/validate.ts`、`utils/format.ts`、`utils/id.ts` | — |
| 3 | 新增 `storage/storage-keys.ts`、`storage/items-storage.ts` | 步骤 1 |
| 4 | 新增 `stores/items.ts` Pinia store（setup store，显式 save → storage 流程） | 步骤 1、3 |
| 5 | 修改 `services/items.ts`：初始化数据 + `saveItem()` 业务入口；**不 import Pinia** | 步骤 4 |
| 6 | 修改 `composables/useItemsWorkspace.ts`：直接读 store 派生 | 步骤 4 |
| 7 | 新增 `types/item-form.ts`、`composables/useItemForm.ts`、`useConfirmExit.ts`、`useFocusTrap.ts` | 步骤 1、2 |
| 8 | 新增 `components/items/ItemFormField.vue`、`ItemForm.vue`、`ItemFormDialog.vue` | 步骤 7 |
| 9 | 修改 `views/ItemsWorkspace.vue`：局部状态控制对话框（不新增路由） | 步骤 8 |
| 10 | 解除「添加」按钮禁用（ItemsToolbar） | 步骤 9 |
| 11 | 修改 `ItemOverview`、`ItemDetail`、`ItemListRow` 兼容 null 金额与通用图形 | 步骤 1 |
| 12 | 修改 `EvidenceList` 兼容手动录入来源文案 | 步骤 1 |
| 13 | lint + build + 浏览器验证 | 全部 |

---

## 8. 验收清单

| 编号 | 验收项 | 通过标准 |
|---|---|---|
| AC-01 | 字段必填校验 | 名称为空/纯空格 → 允许点击保存，聚焦名称字段并显示错误 |
| AC-02 | 金额校验 | 空串→null；负数/超限/两位以上小数→错误；0→有效；null 显示「待补充」 |
| AC-03 | 日期校验 | 空串→null；无效格式/未来日期→错误；null 显示「待补充」；本地日期比较 |
| AC-04 | 保存流程 | 新物品 status=pending，files=[]，events=[]，source='manual'，进入 /items/:id |
| AC-05 | 列表更新 | 保存后新物品出现在列表，按购买日期排序，null 日期置底 |
| AC-06 | 防重复提交 | 保存中按钮 disabled，连续点击只触发一次；锁定表单编辑和演示结果选择 |
| AC-07 | 保存中不能退出 | 保存中禁用全部表单字段、演示控制、关闭/返回/取消；Esc 和遮罩不响应 |
| AC-08 | 未保存退出 | 非保存中修改后退出弹出确认，继续填写/放弃；输入改回初始值后不判为脏 |
| AC-09 | 对话框焦点 | 打开自动聚焦名称；Esc 关闭（保存中不响应）；焦点不逃逸；关闭后恢复触发按钮 |
| AC-10 | 确认退出焦点 | 打开前记录焦点，底层 inert；确认内焦点限制；关闭后恢复原焦点 |
| AC-11 | 数据来源区分 | 手动录入不标「合成样本」；合成样本标 `source='sample'` |
| AC-12 | 持久化 | 刷新后手动录入保留；storage 写入失败不覆盖 store |
| AC-13 | 存储损坏 | localStorage 数据格式错误时不覆盖原数据，UI 提示失败 |
| AC-14 | 响应式 | 320/390/768/1024/1440px 无横向滚动，手机输入≥16px，触控≥44px |
| AC-15 | 路由 | 保存成功后清空 q/filter 使新物品可见；取消保留原上下文 |
| AC-16 | lint/build | `npm run lint`、`npm run build` 通过 |
| AC-17 | services 不依赖 Pinia | `services/items.ts` 不 import Pinia |
| AC-18 | useItemsWorkspace 直接读 store | 不通过 `getItems()` 包装 |
| AC-19 | 排序稳定 | 相同日期稳定排序，null 置底 |
| AC-20 | 异步回调清理 | 取消/重开时清除未完成回调，放弃后旧任务不显示成功/失败 |
| AC-21 | 字段可访问性 | 错误字段设置 `aria-invalid` + `aria-describedby`，不只改变边框 |
| AC-22 | 手机布局 | 手机顶部返回/标题/保存可达，确认弹窗居中覆盖，320px 按钮可达 |
| AC-23 | 模拟文案 | 使用「已生成「物品名称」的模拟记录，本原型没有保存数据」；失败为「模拟保存失败」 |
| AC-24 | Tab 焦点过滤 | Tab 循环过滤 disabled、CSS 隐藏、inert 元素；桌面不进入隐藏的手机按钮 |
| AC-25 | 成功单状态 | 保存完成只出现一个结果状态，不允许退出确认同时存在 |

---

## 9. 原型说明

`design/fe-002-create-item.html` 为独立原型文件，不覆盖 `apple-prototype.html`。

原型特点：
- 沿用项目 token（色值、字体、间距、圆角），与 FE-001 一致。
- **DOM 结构**：`#app` 内新增 `#workspace-background` 只包装标题、工作区预览、添加入口；主表单、确认框、成功框均位于其外，背景 inert 不影响活动弹窗。
- 桌面：居中对话框（`max-width: 480px`），适度宽度，带 scrim + focus trap。
- 手机：真全屏层（固定顶部工具栏 + 可滚动正文 + 底部操作），退出确认保持居中覆盖弹窗。
- 展示 6 种状态：初始 / 字段错误 / 保存中 / 保存失败 / 保存成功 / 未保存退出。
- **原型演示控制**：显式「模拟成功 / 模拟失败」按钮，可重复检查六种状态，不进入正式产品界面。
- 成功文案：「已生成「物品名称」的模拟记录，本原型没有保存数据」+ 显示输入名称。
- 「查看模拟详情」展示模拟详情预览，不只关闭弹窗。
- 保存中防重复提交，锁定表单编辑和演示结果选择；取消/重开时清除未完成回调。
- 遮罩点击、Esc、焦点限制、焦点恢复、错误字段关联（`aria-invalid` + `aria-describedby`）均已处理。
- 输入改回初始值后不判为有未保存修改。
- 日期使用本地比较，无 2020 年最早日期限制。
- 分类限定现有选项（未分类/数码/家电/家居/其他）。
- 所有字段有可见 label（不只有 placeholder）。
- 错误紧邻字段，输入内容不因失败消失。
- 手机输入 `font-size: 16px`，触控高度 ≥44px。
- `prefers-reduced-motion: reduce` 时 spinner 静态显示。
- 原型中的保存为模拟，页面明确标注「原型演示，不保存真实资料」。
- **模拟延迟计时器为原型专用**，正式保存不引入人为延迟。

**注意**：原型为静态 HTML/CSS/JS，仅用于视觉与交互演示，不代表最终实现代码。

---

**文档状态**：R4 原型、B1、B2、B3 本地手动添加主流程已验收。以上设计阶段的范围说明保留为设计背景。

## 负责人复验记录（2026-10-11）

B3-R1 在码道交付基础上完成局部收尾：统一弹窗/路由退出确认；恢复背景 inert、滚动和焦点；保留异常提示；金额使用文本输入与 decimal 键盘；补齐未知商家和承诺文案。未扩展存储层或后端。

- 实际运行：build（含类型检查）、oxlint、eslint、git diff --check 通过；原有字段校验 67 项、真实存储检查 15 项通过。
- 浏览器实际操作：空名称校验、七字段录入、金额 0 与金额未知、保存跳转、刷新保留、从 q/filter 筛选中新增后清空筛选、凭证空状态。
- 退出操作：继续填写保留草稿与焦点；浏览器后退取消后恢复原路由，确认放弃后关闭表单并导航；再次打开草稿清空；Tab 从末项循环回首项。
- 浏览器视口检查：1440/1024/768/390/320px，文档与表单正文无横向溢出，手机顶部返回/标题/保存显示正常。这是桌面浏览器视口检查，不代表真实手机软键盘验证。
- 本轮未在浏览器内强制制造存储配额异常或延长保存过程；失败/并发由现有真实模块检查覆盖，UI 的对应分支经过代码检查。未做远端 API 联调。
- 在 Codex 验收浏览器的 127.0.0.1:4181 下保留两条名称以“验收测试”开头的合成测试记录；不是用户真实资料，不属于代码样本初始化数据。
- 不得恢复旧 storage-check.cjs 或内联业务测试；现用 scripts/storage-check.mjs。
