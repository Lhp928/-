<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed, ref, watch } from 'vue'
import type { EvidenceFile, Item } from '@/types/item'
import { useItemsStore } from '@/stores/items'
import { useExtractionStore } from '@/stores/extraction'
import { useExportStore } from '@/stores/export'
import { useDialogLayer } from '@/composables/useDialogLayer'
import { generateIdempotencyKey } from '@/services/http'
import { isApiMode } from '@/config/data-mode'

const props = defineProps<{ open: boolean; item: Item | null; file: EvidenceFile | null }>()
const emit = defineEmits<{ 'update:open': [value: boolean]; deleted: [item: Item] }>()
const store = useItemsStore()
const extraction = useExtractionStore()
const exports = useExportStore()
const dialogRef = ref<HTMLElement | null>(null)
const cancelRef = ref<HTMLButtonElement | null>(null)
const error = ref('')
const refreshing = ref(false)
const needsRefresh = ref(false)
const busy = computed(() => store.deleting || refreshing.value)
const openRef = computed(() => props.open)
const fileExists = computed(() => props.item?.files.some(file => file.id === props.file?.id) ?? false)
const canDelete = computed(() => isApiMode() && props.item?.source !== 'sample' &&
  !!props.item?.revision && fileExists.value && !busy.value && !needsRefresh.value)
let operation: { itemId: string; fileId: string; revision: number; key: string } | null = null

function close(): void { if (!busy.value) emit('update:open', false) }
const layer = useDialogLayer({ open: openRef, containerRef: dialogRef, onEscape: close,
  initialFocus: () => cancelRef.value })

watch(() => [props.open, props.item?.id, props.file?.id] as const, ([open, itemId, fileId], previous) => {
  if (!open) { layer.deactivate(); return }
  if (itemId !== operation?.itemId || fileId !== operation?.fileId) {
    operation = null
    error.value = ''
    needsRefresh.value = false
  }
  if (!previous?.[0]) layer.activate()
}, { immediate: true })

async function remove(): Promise<void> {
  if (!canDelete.value || !props.item?.revision || !props.file) return
  // 未知结果重试保留同一凭证、版本和幂等键，不推定服务端已失败。
  operation ??= { itemId: props.item.id, fileId: props.file.id, revision: props.item.revision, key: generateIdempotencyKey() }
  const current = operation
  error.value = ''
  const result = await store.deleteEvidence(current.itemId, current.fileId, current.revision, current.key)
  if (!result.ok) {
    needsRefresh.value = result.error.code === 'REVISION_CONFLICT' || result.error.code === 'NOT_FOUND'
    error.value = result.error.code === 'JOB_IN_PROGRESS'
      ? '该物品的识别或导出任务正在处理，请完成后再删除凭证。'
      : result.error.message
    return
  }
  if (extraction.jobItemId === current.itemId) extraction.reset()
  if (exports.jobItemId === current.itemId) exports.reset()
  operation = null
  emit('deleted', result.item)
  emit('update:open', false)
}

async function reload(): Promise<void> {
  if (busy.value || !needsRefresh.value || !props.item) return
  refreshing.value = true
  const result = await store.reloadItem(props.item.id)
  refreshing.value = false
  if (!result.ok) { error.value = result.error.message; return }
  operation = null
  needsRefresh.value = false
  error.value = result.item.files.some(file => file.id === props.file?.id)
    ? '已获取最新资料，请核对后再次点击删除。'
    : '该凭证已不在当前档案中，可关闭此窗口。'
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="delete-scrim" role="dialog" aria-modal="true" aria-labelledby="delete-evidence-title" @click.self="close">
      <section ref="dialogRef" class="delete-dialog" tabindex="-1">
        <h2 id="delete-evidence-title">删除这张凭证？</h2>
        <p class="filename">{{ file?.name }}</p>
        <p>此操作会移除该凭证，并使相关识别结果和导出材料失效。已填写的物品信息会保留，不会删除整个物品。</p>
        <p v-if="error" class="delete-error" role="alert">{{ formatUserMessage(error) }}</p>
        <button v-if="needsRefresh" type="button" class="refresh" :disabled="busy" @click="reload">重新获取最新资料</button>
        <div class="delete-actions">
          <button ref="cancelRef" type="button" :disabled="busy" @click="close">取消</button>
          <button type="button" class="danger" :disabled="!canDelete" :aria-busy="store.deleting" @click="remove">{{ store.deleting ? '正在删除…' : '删除凭证' }}</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.delete-scrim { position: fixed; inset: 0; z-index: 120; display: grid; place-items: center; padding: 20px; background: rgb(0 0 0 / 32%); }
.delete-dialog { width: 100%; max-width: 420px; max-height: 90dvh; overflow-y: auto; padding: 24px; border-radius: 16px; background: var(--color-bg); box-shadow: 0 24px 80px rgb(0 0 0 / 25%); }
.delete-dialog h2 { font-size: 18px; margin: 0 0 14px; }
.delete-dialog p { font-size: 13px; line-height: 1.65; margin: 10px 0; }
.filename { overflow-wrap: anywhere; font-weight: 550; }
.delete-error { color: var(--color-orange); }
.delete-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px; }
.delete-dialog button { min-height: 44px; padding: 10px 16px; border: 1px solid var(--color-line); border-radius: 8px; font-size: 13px; }
.delete-dialog .danger { background: #b42318; color: white; border-color: #b42318; }
.delete-dialog .refresh { color: var(--color-blue-button); }
.delete-dialog button:disabled { opacity: .45; cursor: default; }
</style>
