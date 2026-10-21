<script setup lang="ts">
import { computed, onBeforeMount, onBeforeUnmount, ref, nextTick, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import type { LocationQuery } from 'vue-router'
import ItemsToolbar from '@/components/items/ItemsToolbar.vue'
import ItemFilters from '@/components/items/ItemFilters.vue'
import ItemList from '@/components/items/ItemList.vue'
import ItemDetail from '@/components/items/ItemDetail.vue'
import ItemFormDialog from '@/components/items/ItemFormDialog.vue'
import ItemDeleteDialog from '@/components/items/ItemDeleteDialog.vue'
import OrderImportDialog from '@/components/items/OrderImportDialog.vue'
import VerifyDialog from '@/components/verification/VerifyDialog.vue'
import ExportDialog from '@/components/export/ExportDialog.vue'
import ImagePreviewDialog from '@/components/evidence/ImagePreviewDialog.vue'
import { useItemsWorkspaceContext } from '@/composables/itemsWorkspaceContext'
import { useItemForm } from '@/composables/useItemForm'
import { ORDER_IMPORT_PLACEHOLDER } from '@/composables/useOrderImport'
import { useItemsStore } from '@/stores/items'
import { useExtractionStore } from '@/stores/extraction'
import { useExportStore } from '@/stores/export'
import { isApiMode } from '@/config/data-mode'
import { generateIdempotencyKey } from '@/services/http'
import { formatUserMessage } from '@/utils/user-messages'

import type { Item } from '@/types/item'
import type { EvidenceFile } from '@/types/item'
import type { NewItemInput } from '@/types/item-form'

const route = useRoute()
const router = useRouter()

const {
  query,
  filter,
  filteredItems,
  counts,
  currentItem,
  highlightedId,
  notFound,
  isMobile,
  storeStatus,
  storeError,
  storeSaving,
  retryInit,
  setQuery,
  setFilter,
  selectItem,
  clearSelection,
} = useItemsWorkspaceContext()

const itemsStore = useItemsStore()
const extractionStore = useExtractionStore()
const exportStore = useExportStore()

const hasSelectedId = computed<boolean>(() => typeof route.params.id === 'string')
const pageTitle = computed<string>(() => (filter.value === 'pending' ? '待补充' : '物品'))

const loadingText = computed(() => isApiMode() ? '正在连接服务端…' : '正在读取本地档案…')

// ---------- 表单状态 ----------
const formOpen = ref(false)
const form = useItemForm()

const isSubmitting = computed<boolean>(() => storeSaving.value || itemsStore.deleting || form.submitStatus() === 'submitting')

const formDialog = ref<InstanceType<typeof ItemFormDialog> | null>(null)
const orderImportOpen = ref(false)
const orderImportDialog = ref<InstanceType<typeof OrderImportDialog> | null>(null)
const itemDeleteOpen = ref(false)
const itemDeleteId = ref<string | null>(null)
const itemDeleteTarget = computed(() => itemDeleteId.value ? itemsStore.getItemById(itemDeleteId.value) ?? null : null)

function openItemDelete(): void {
  if (!isApiMode() || storeStatus.value !== 'ready' || !currentItem.value || currentItem.value.source === 'sample') return
  if (isSubmitting.value || itemsStore.uploading || itemsStore.confirming || detailBusy.value || detailFailure.value ||
    formOpen.value || orderImportOpen.value || verifyOpen.value || exportOpen.value) return
  itemDeleteId.value = currentItem.value.id
  itemDeleteOpen.value = true
}

async function handleItemDeleted(itemId: string): Promise<void> {
  itemDeleteOpen.value = false
  if (verifyItemId.value === itemId) {
    resumeSequence++
    verifyOpen.value = false
    verifyPreviewOpen.value = false
    verifyPreviewFile.value = null
    verifyItemId.value = null
    verifyResumeError.value = null
  }
  if (exportItemId.value === itemId) { exportOpen.value = false; exportItemId.value = null }
  if (form.editItemId() === itemId) { formOpen.value = false; form.reset(); revisionConflict.value = false }
  if (importReviewItemId.value === itemId) importReviewItemId.value = null
  if (extractionStore.jobItemId === itemId) extractionStore.reset()
  if (exportStore.jobItemId === itemId) exportStore.reset()
  const nextQuery = { ...route.query }
  delete nextQuery.jobId
  delete nextQuery.importOrder
  await nextTick()
  await router.replace({ path: '/items', query: nextQuery })
}
watch(() => route.fullPath, () => { if (!itemsStore.deleting) itemDeleteOpen.value = false })

// ---------- 幂等操作管理 ----------
let addKey: string | null = null
let addInputSnapshot: string | null = null

function getAddKey(input: NewItemInput): string {
  const snapshot = JSON.stringify(input)
  if (addKey && addInputSnapshot === snapshot) {
    return addKey
  }
  addKey = generateIdempotencyKey()
  addInputSnapshot = snapshot
  return addKey
}

function clearAddKey(): void {
  addKey = null
  addInputSnapshot = null
}

// ---------- 409 版本冲突状态 ----------
const revisionConflict = ref<boolean>(false)
const conflictItemId = ref<string | null>(null)

function handleRevisionConflict(itemId: string): void {
  revisionConflict.value = true
  conflictItemId.value = itemId
  form.setSubmitError('物品已被修改，请重新获取最新资料后再试')
}

async function handleReloadLatest(): Promise<void> {
  if (!conflictItemId.value) return
  if (itemsStore.detailLoading) return
  const id = conflictItemId.value
  const result = await itemsStore.reloadItem(id)
  if (!formOpen.value || form.editItemId() !== id) return
  if (result.ok) {
    revisionConflict.value = false
    form.setSubmitError('已获取最新资料，草稿已保留；可继续保存修改或取消后查看最新资料。')
  } else {
    form.setSubmitError(`获取最新资料失败：${result.error.message}`)
  }
}

// ---------- 核对弹窗：固定目标，内部 jobId 导航不触发退出确认 ----------
const verifyOpen = ref(false)
const verifyItemId = ref<string | null>(null)
const verifyItem = computed(() => verifyItemId.value ? itemsStore.getItemById(verifyItemId.value) ?? null : null)
const verifyDialog = ref<InstanceType<typeof VerifyDialog> | null>(null)
const verifyPreviewOpen = ref(false)
const verifyPreviewFile = ref<EvidenceFile | null>(null)
const verifyResumeError = ref<string | null>(null)
const importReviewItemId = ref<string | null>(null)
const verifyStartInManual = ref(false)
const isOrderImportReview = computed(() => !!verifyItem.value &&
  verifyItem.value.name === ORDER_IMPORT_PLACEHOLDER && verifyItem.value.status === 'pending' &&
  (importReviewItemId.value === verifyItem.value.id ||
    (route.query.importOrder === '1' && route.params.id === verifyItem.value.id)))
let internalVerifyLocation: string | null = null
let closingForNavigation = false
let resumeSequence = 0

async function writeVerifyLocation(jobId: string | null): Promise<void> {
  const nextQuery = { ...route.query }
  if (jobId) nextQuery.jobId = jobId
  else delete nextQuery.jobId
  if (isOrderImportReview.value) nextQuery.importOrder = '1'
  const target = verifyItemId.value
    ? { name: 'item', params: { id: verifyItemId.value }, query: nextQuery }
    : { path: route.path, query: nextQuery }
  const fullPath = router.resolve(target).fullPath
  internalVerifyLocation = fullPath
  try { await router.replace(target) }
  finally { if (internalVerifyLocation === fullPath) internalVerifyLocation = null }
}

function openVerify(): void {
  if (storeStatus.value !== 'ready' || !currentItem.value || detailBusy.value || detailFailure.value) return
  if (isSubmitting.value || itemsStore.uploading || itemsStore.confirming || formOpen.value || orderImportOpen.value || exportOpen.value) return
  if (extractionStore.jobItemId && extractionStore.jobItemId !== currentItem.value.id) extractionStore.reset()
  verifyItemId.value = currentItem.value.id
  verifyStartInManual.value = isOrderImportReview.value && !extractionStore.jobId
  verifyResumeError.value = null
  verifyOpen.value = true
  if (extractionStore.jobId) void writeVerifyLocation(extractionStore.jobId)
}

function handleVerifyConfirmed(item: Item): void {
  verifyPreviewOpen.value = false
  verifyOpen.value = false
  extractionStore.setActive(false)
  extractionStore.reset()
  const nextQuery = { ...route.query }
  delete nextQuery.jobId
  delete nextQuery.importOrder
  importReviewItemId.value = null
  verifyStartInManual.value = false
  const search = query.value.toLowerCase()
  const matches = (!search || item.name.toLowerCase().includes(search) || item.merchant.toLowerCase().includes(search)) &&
    (filter.value === 'all' || item.status === filter.value)
  if (!matches) { delete nextQuery.q; delete nextQuery.filter }
  void router.replace({ name: 'item', params: { id: item.id }, query: nextQuery })
}

function handleVerifyPreviewFile(file: EvidenceFile): void {
  if (!isApiMode() || verifyItem.value?.source === 'sample') return
  verifyPreviewFile.value = file
  verifyPreviewOpen.value = true
}

function clearVerifyJob(): void {
  resumeSequence++
  verifyResumeError.value = null
  void writeVerifyLocation(null)
}
watch(() => extractionStore.pollError, error => { if (!error) verifyResumeError.value = null })

function handleVerifyOpenChange(open: boolean): void {
  verifyOpen.value = open
  if (!open) {
    resumeSequence++
    verifyPreviewOpen.value = false
    extractionStore.setActive(false)
    if (!closingForNavigation && route.query.jobId) void writeVerifyLocation(null)
  }
}

// jobId 仅关联明确的物品路由；数据准备后再恢复，不能按列表首项猜归属。
watch([() => route.query.jobId, () => route.params.id, storeStatus,
  () => typeof route.params.id === 'string' ? itemsStore.getItemById(route.params.id)?.id : null],
async ([jobId, itemId, status, loadedId]) => {
  if (typeof jobId !== 'string' || !jobId || typeof itemId !== 'string' || !loadedId) return
  if (!isApiMode() || status !== 'ready') return
  if (extractionStore.jobId === jobId && extractionStore.jobItemId === itemId) return
  const seq = ++resumeSequence
  verifyItemId.value = itemId
  verifyStartInManual.value = false
  verifyResumeError.value = null
  verifyOpen.value = true
  await nextTick()
  if (seq !== resumeSequence || !verifyOpen.value) return
  extractionStore.setActive(true)
  const result = await extractionStore.resumeJob(jobId, itemId)
  if (seq !== resumeSequence || !verifyOpen.value) return
  if (!result.ok) verifyResumeError.value = `恢复提取任务失败：${result.error.message}`
}, { immediate: true })

watch(() => extractionStore.jobId, newJobId => {
  if (!verifyOpen.value || extractionStore.jobItemId !== verifyItemId.value) return
  if (newJobId && route.query.jobId !== newJobId) void writeVerifyLocation(newJobId)
})

// ---------- 导出弹窗 ----------
const exportOpen = ref(false)
const exportItemId = ref<string | null>(null)
const exportItem = computed(() => exportItemId.value ? itemsStore.getItemById(exportItemId.value) ?? null : null)

function openExport(): void {
  if (storeStatus.value !== 'ready' || !currentItem.value || detailBusy.value || detailFailure.value) return
  if (isSubmitting.value || itemsStore.uploading || itemsStore.confirming || formOpen.value || orderImportOpen.value) return
  if (exportStore.creating || exportStore.downloading || verifyOpen.value || extractionStore.creating) return
  if ((exportItemId.value && exportItemId.value !== currentItem.value.id) ||
    (exportStore.jobItemId && exportStore.jobItemId !== currentItem.value.id)) exportStore.reset()
  exportItemId.value = currentItem.value.id
  exportOpen.value = true
}

function handleExportOpenChange(open: boolean): void {
  exportOpen.value = open
  if (!open) {
    exportStore.setActive(false)
  }
}

// ---------- 打开/关闭表单 ----------
function openAdd(): void {
  if (storeStatus.value !== 'ready' || isSubmitting.value || formOpen.value || orderImportOpen.value || verifyOpen.value || exportOpen.value) return
  form.reset()
  clearAddKey()
  revisionConflict.value = false
  formOpen.value = true
}

function openEdit(item: Item): void {
  if (storeStatus.value !== 'ready') return
  if (storeSaving.value || detailBusy.value || detailFailure.value) return
  if (formOpen.value || orderImportOpen.value || verifyOpen.value || exportOpen.value) return
  form.resetForEdit(item)
  revisionConflict.value = false
  formOpen.value = true
}

function handleEditRequest(): void {
  if (currentItem.value) {
    openEdit(currentItem.value)
  }
}

function handleDiscard(): void {
  formOpen.value = false
  form.reset()
  clearAddKey()
  revisionConflict.value = false
}

async function openOrderImport(): Promise<void> {
  // 先让旧弹窗恢复焦点与背景，再接管新的弹层。
  await nextTick()
  if (!isApiMode() || storeStatus.value !== 'ready' || formOpen.value || verifyOpen.value ||
    exportOpen.value || isSubmitting.value) return
  orderImportOpen.value = true
}

async function handleOrderReview(item: Item, jobId: string | null): Promise<void> {
  orderImportOpen.value = false
  await nextTick()
  importReviewItemId.value = item.id
  verifyItemId.value = item.id
  verifyStartInManual.value = jobId === null
  verifyResumeError.value = null
  verifyOpen.value = true
  const nextQuery: LocationQuery = { ...route.query, importOrder: '1' }
  delete nextQuery.q
  delete nextQuery.filter
  if (jobId) nextQuery.jobId = jobId
  else delete nextQuery.jobId
  const target = { name: 'item', params: { id: item.id }, query: nextQuery }
  const fullPath = router.resolve(target).fullPath
  internalVerifyLocation = fullPath
  try { await router.replace(target) }
  finally { if (internalVerifyLocation === fullPath) internalVerifyLocation = null }
}

// ---------- 提交 ----------
async function handleSubmit(): Promise<void> {
  if (isSubmitting.value) return
  if (storeStatus.value !== 'ready') return

  const result = form.validate()
  if (!result.ok) {
    await nextTick(() => {
      const firstError = document.querySelector('.field-error:not([hidden])') as HTMLElement | null
      if (firstError) {
        const input = firstError.closest('.field')?.querySelector('input, textarea, select') as HTMLElement | null
        if (input) input.focus()
      }
    })
    return
  }

  if (form.mode() === 'edit') {
    const editId = form.editItemId()
    if (!editId) return
    const changes = form.getEditChanges()
    if (!changes) {
      form.setSaved()
      formOpen.value = false
      return
    }
    form.setSubmitting()
    revisionConflict.value = false
    try {
      const updateResult = await itemsStore.update(editId, changes)
      if (updateResult.ok) {
        form.setSaved()
        formOpen.value = false
        const updatedItem = updateResult.item
        const search = query.value.toLowerCase()
        const stillMatchesSearch =
          search === '' ||
          updatedItem.name.toLowerCase().includes(search) ||
          updatedItem.merchant.toLowerCase().includes(search)
        const stillMatchesFilter = filter.value === 'all' || updatedItem.status === filter.value
        const nextQuery = { ...route.query }
        if (!stillMatchesSearch || !stillMatchesFilter) {
          delete nextQuery.q
          delete nextQuery.filter
        }
        void router.replace({ name: 'item', params: { id: editId }, query: nextQuery })
      } else {
        const err = updateResult.error
        if (err.code === 'VALIDATION_ERROR' && 'errors' in err && err.errors) {
          form.setFieldErrors(err.errors)
        } else if (err.code === 'REVISION_CONFLICT') {
          handleRevisionConflict(editId)
        } else if (err.code === 'NOT_FOUND') {
          form.setSubmitError('物品不存在，可能已被删除')
        } else {
          form.setSubmitError(err.message)
        }
      }
    } catch {
      form.setSubmitError('保存失败，请重试')
    }
    return
  }

  if (!result.normalized) return
  form.setSubmitting()
  try {
    const key = getAddKey(result.normalized)
    const addResult = await itemsStore.add(result.normalized, key)

    if (addResult.ok) {
      form.setSaved()
      formOpen.value = false
      clearAddKey()
      const nextQuery = { ...route.query }
      delete nextQuery.q
      delete nextQuery.filter
      void router.replace({ name: 'item', params: { id: addResult.item.id }, query: nextQuery })
    } else {
      const err = addResult.error
      if (err.code === 'VALIDATION_ERROR' && 'errors' in err && err.errors) {
        form.setFieldErrors(err.errors)
      } else if (err.code === 'REVISION_CONFLICT') {
        form.setSubmitError('版本冲突，请刷新后重试')
      } else {
        form.setSubmitError(err.message)
      }
    }
  } catch {
    form.setSubmitError('保存失败，请重试')
  }
}

// ---------- 路由守卫 ----------
async function guardNavigation(): Promise<boolean> {
  if (isSubmitting.value || itemsStore.uploading || itemsStore.confirming || orderImportDialog.value?.isBusy() || extractionStore.creating || exportStore.creating || exportStore.downloading) return false
  if (orderImportOpen.value) return orderImportDialog.value?.requestClose() ?? false
  if (verifyPreviewOpen.value) return false
  if (exportOpen.value) handleExportOpenChange(false)
  if (verifyOpen.value) {
    closingForNavigation = true
    try { return await verifyDialog.value?.requestClose() ?? false }
    finally { closingForNavigation = false }
  }
  if (!formOpen.value) return true
  return formDialog.value?.requestClose() ?? false
}
onBeforeRouteLeave(to => internalVerifyLocation === to.fullPath ? true : guardNavigation())
onBeforeRouteUpdate(async (to, from) => {
  if (internalVerifyLocation === to.fullPath) return true
  const allowed = await guardNavigation()
  if (!allowed) return false
  const inheritedJob = from.query.jobId && to.query.jobId === from.query.jobId
  const inheritedImport = from.params.id !== to.params.id && to.query.importOrder === '1'
  if (inheritedJob || inheritedImport) {
    const nextQuery = { ...to.query }
    if (inheritedJob) delete nextQuery.jobId
    if (inheritedImport) delete nextQuery.importOrder
    return { path: to.path, query: nextQuery, hash: to.hash, replace: true }
  }
  return true
})

// ---------- 刷新/关闭页面提示 ----------
function onBeforeUnload(event: BeforeUnloadEvent): void {
  if (isSubmitting.value || itemsStore.uploading || itemsStore.confirming || orderImportDialog.value?.isBusy() ||
    (orderImportOpen.value && orderImportDialog.value?.hasAttempt()) ||
    (formOpen.value && form.isDirty()) || extractionStore.creating || (verifyOpen.value && verifyDialog.value?.isDirty()) || exportStore.creating || exportStore.downloading) {
    event.preventDefault()
    event.returnValue = ''
  }
}

onBeforeMount(() => {
  window.addEventListener('beforeunload', onBeforeUnload)
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', onBeforeUnload)
  extractionStore.setActive(false)
  exportStore.setActive(false)
})

// 列表初始化完成后再获取详情；桌面默认预览也使用真实详情接口。
const detailTarget = computed(() => typeof route.params.id === 'string'
  ? route.params.id : (!isMobile.value ? currentItem.value?.id ?? null : null))
const detailBusy = computed(() => isApiMode() && itemsStore.detailItemId === detailTarget.value && itemsStore.detailLoading)
const detailFailure = computed(() => isApiMode() && itemsStore.detailItemId === detailTarget.value ? itemsStore.detailError : null)
function retryDetail(): void {
  if (detailTarget.value) void itemsStore.reloadItem(detailTarget.value)
}
watch([detailTarget, storeStatus], ([id, status], _old, onCleanup) => {
  if (!isApiMode() || status !== 'ready' || !id) return
  void itemsStore.reloadItem(id)
  onCleanup(() => itemsStore.cancelDetail())
}, { immediate: true })

// ---------- 加载/错误状态 ----------
const showLoading = computed<boolean>(() => storeStatus.value === 'loading' || storeStatus.value === 'idle')
const showError = computed<boolean>(() => storeStatus.value === 'error')

const workspaceClass = computed(() => ({
  workspace: true,
  'workspace--mobile-detail': hasSelectedId.value,
}))
</script>

<template>
  <div :class="workspaceClass">
    <!-- 加载中 -->
    <div v-if="showLoading" class="state-message">
      <p>{{ loadingText }}</p>
    </div>

    <!-- 读取失败 -->
    <div v-else-if="showError" class="state-message state-error">
      <p>档案读取失败：{{ formatUserMessage(storeError?.message) }}</p>
      <button class="btn btn-secondary" type="button" @click="retryInit">重试</button>
    </div>

    <!-- 正常展示 -->
    <template v-else>
      <div class="workspace-content">
        <ItemsToolbar
          :title="pageTitle"
          :query="query"
          :result-count="filteredItems.length"
          @update:query="setQuery"
          @add="openAdd"
        />

        <div class="filter-bar">
          <ItemFilters :model-value="filter" :counts="counts" @update:model-value="setFilter" />
          <span class="sort-hint">按购买日期排序</span>
        </div>

        <div class="workbench">
          <ItemList
            :items="filteredItems"
            :selected-id="highlightedId"
            empty-text="没有匹配的物品。"
            @select="selectItem"
          />
          <div v-if="detailBusy || detailFailure" class="state-message" role="status">
            <p v-if="detailBusy">正在获取最新资料…</p>
            <template v-else>
              <p>{{ detailFailure?.code === 'NOT_FOUND' ? '未找到该物品，可能已被删除。' : formatUserMessage(detailFailure?.message) }}</p>
              <button class="btn btn-secondary" type="button" @click="retryDetail">重新获取</button>
              <button v-if="hasSelectedId" class="btn btn-secondary" type="button" @click="clearSelection">返回列表</button>
            </template>
          </div>
          <ItemDetail
            v-show="!detailBusy && !detailFailure"
            :item="currentItem ?? null"
            :show-back="isMobile"
            :not-found="notFound"
            @back="clearSelection"
            @edit="handleEditRequest"
            @verify="openVerify"
            @export="openExport"
            @delete="openItemDelete"
          />
        </div>
      </div>
    </template>

    <!-- 添加/编辑物品对话框 -->
    <ItemDeleteDialog v-model:open="itemDeleteOpen" :item="itemDeleteTarget" @deleted="handleItemDeleted" />

    <ItemFormDialog
      ref="formDialog"
      v-model:open="formOpen"
      :mode="form.mode()"
      :form="form"
      :store-status="storeStatus"
      :store-saving="storeSaving || (revisionConflict && itemsStore.detailLoading)"
      :store-error="storeError?.message ?? null"
      :revision-conflict="revisionConflict"
      @submit="handleSubmit"
      @discard="handleDiscard"
      @reload-latest="handleReloadLatest"
      @import-order="openOrderImport"
    />

    <OrderImportDialog
      ref="orderImportDialog"
      v-model:open="orderImportOpen"
      @review="handleOrderReview"
    />

    <!-- 核对信息对话框 -->
    <VerifyDialog
      ref="verifyDialog"
      :open="verifyOpen"
      :item="verifyItem"
      :preview-open="verifyPreviewOpen"
      :resume-error="verifyResumeError"
      :auto-fill-candidates="isOrderImportReview"
      :auto-fill-job-id="isOrderImportReview ? extractionStore.jobId : null"
      :clear-initial-name="isOrderImportReview"
      :start-in-manual="verifyStartInManual"
      @update:open="handleVerifyOpenChange"
      @confirmed="handleVerifyConfirmed"
      @preview-file="handleVerifyPreviewFile"
      @clear-job="clearVerifyJob"
    />

    <!-- 核对弹窗内的原图预览 -->
    <ImagePreviewDialog
      v-model:open="verifyPreviewOpen"
      :item-id="verifyItemId ?? ''"
      :file-id="verifyPreviewFile?.id ?? ''"
      :file-name="verifyPreviewFile?.name ?? ''"
    />

    <!-- 导出材料对话框 -->
    <ExportDialog
      :open="exportOpen"
      :item="exportItem"
      @update:open="handleExportOpenChange"
    />
  </div>
</template>

<style scoped>
.filter-bar {
  padding: 0 26px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid var(--color-line);
}

.sort-hint {
  font-size: 11px;
  color: var(--color-secondary);
}

.workbench {
  display: grid;
  grid-template-columns: 230px minmax(0, 1fr);
  min-height: 586px;
}

.state-message {
  padding: 60px 24px;
  text-align: center;
  color: var(--color-secondary);
  font-size: 12px;
}

.state-error {
  color: var(--color-orange);
}

.state-error .btn {
  margin-top: 12px;
}

@media (max-width: 900px) {
  .filter-bar {
    padding-left: 19px;
    padding-right: 19px;
  }
  .workbench {
    grid-template-columns: 192px minmax(0, 1fr);
  }
}

@media (max-width: 690px) {
  .filter-bar {
    padding: 0 17px 15px;
  }
  .sort-hint {
    display: none;
  }
  .workbench {
    grid-template-columns: 1fr;
    min-height: 0;
  }
  .workspace :deep(.detail) {
    display: none;
  }
  .workspace.workspace--mobile-detail :deep(.list-column) {
    display: none;
  }
  .workspace.workspace--mobile-detail :deep(.detail) {
    display: block;
  }
}

@media (max-width: 390px) {
  .filter-bar {
    gap: 6px;
  }
}
</style>
