<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed, ref, watch } from 'vue'
import type { Item } from '@/types/item'
import { useItemsStore } from '@/stores/items'
import { useExtractionStore } from '@/stores/extraction'
import { useExportStore } from '@/stores/export'
import { useDialogLayer } from '@/composables/useDialogLayer'
import { generateIdempotencyKey } from '@/services/http'
import { isApiMode } from '@/config/data-mode'

const props = defineProps<{ open: boolean; item: Item | null }>()
const emit = defineEmits<{ 'update:open': [value: boolean]; deleted: [itemId: string] }>()
const store = useItemsStore()
const extraction = useExtractionStore()
const exports = useExportStore()
const dialogRef = ref<HTMLElement | null>(null)
const cancelRef = ref<HTMLButtonElement | null>(null)
const error = ref('')
const refreshing = ref(false)
const needsRefresh = ref(false)
const busy = computed(() => store.deleting || refreshing.value)
const canDelete = computed(() => isApiMode() && !!props.item?.revision &&
  props.item.source !== 'sample' && !busy.value && !needsRefresh.value)
let operation: { itemId: string; revision: number; key: string } | null = null

function close(): void { if (!busy.value) emit('update:open', false) }
const layer = useDialogLayer({ open: computed(() => props.open), containerRef: dialogRef,
  onEscape: close, initialFocus: () => cancelRef.value })
watch(() => [props.open, props.item?.id] as const, ([open, itemId], previous) => {
  if (!open) { layer.deactivate(); return }
  if (itemId && itemId !== operation?.itemId) {
    operation = null
    error.value = ''
    needsRefresh.value = false
  }
  if (!previous?.[0]) layer.activate()
}, { immediate: true })

async function remove(): Promise<void> {
  if (!canDelete.value || !props.item?.revision) return
  // 关闭重开及网络未知结果重试都沿用原目标、版本和幂等键。
  operation ??= { itemId: props.item.id, revision: props.item.revision, key: generateIdempotencyKey() }
  const current = operation
  error.value = ''
  const result = await store.deleteItem(current.itemId, current.revision, current.key)
  if (!result.ok) {
    needsRefresh.value = result.error.code === 'REVISION_CONFLICT' || result.error.code === 'NOT_FOUND'
    error.value = result.error.code === 'JOB_IN_PROGRESS'
      ? '该物品的识别或导出任务正在处理，请完成后再删除物品。'
      : result.error.message
    return
  }
  if (extraction.jobItemId === current.itemId) extraction.reset()
  if (exports.jobItemId === current.itemId) exports.reset()
  operation = null
  emit('update:open', false)
  emit('deleted', result.deletedItemId)
}

async function reload(): Promise<void> {
  if (busy.value || !needsRefresh.value || !props.item) return
  refreshing.value = true
  const result = await store.reloadItem(props.item.id)
  refreshing.value = false
  if (!result.ok) { error.value = result.error.message; return }
  operation = null
  needsRefresh.value = false
  error.value = '已获取最新资料，请核对物品后再次点击删除。'
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="item-delete-scrim" role="dialog" aria-modal="true" aria-labelledby="item-delete-title" @click.self="close">
      <section ref="dialogRef" class="item-delete-dialog" tabindex="-1">
        <h2 id="item-delete-title">删除整个物品？</h2>
        <p class="item-name">{{ item?.name }}</p>
        <p>将永久删除这个物品的全部信息，以及关联的票据、识别结果和导出材料。此操作无法撤销。</p>
        <p v-if="error" class="item-delete-error" role="alert">{{ formatUserMessage(error) }}</p>
        <button v-if="needsRefresh && item" type="button" class="refresh" :disabled="busy" @click="reload">重新获取最新资料</button>
        <div class="item-delete-actions">
          <button ref="cancelRef" type="button" :disabled="busy" @click="close">取消</button>
          <button type="button" class="danger" :disabled="!canDelete" :aria-busy="store.deleting" @click="remove">{{ store.deleting ? '正在删除…' : '删除整个物品' }}</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.item-delete-scrim { position: fixed; inset: 0; z-index: 120; display: grid; place-items: center; padding: 20px; background: rgb(0 0 0 / 32%); }
.item-delete-dialog { width: 100%; max-width: 420px; max-height: 90dvh; overflow-y: auto; padding: 24px; border-radius: 16px; background: var(--color-bg); box-shadow: 0 24px 80px rgb(0 0 0 / 25%); }
.item-delete-dialog h2 { font-size: 18px; margin: 0 0 14px; }
.item-delete-dialog p { font-size: 13px; line-height: 1.65; margin: 10px 0; }
.item-name { overflow-wrap: anywhere; font-weight: 550; }
.item-delete-error { color: var(--color-orange); }
.item-delete-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px; }
.item-delete-dialog button { min-height: 44px; padding: 10px 16px; border: 1px solid var(--color-line); border-radius: 8px; font-size: 13px; }
.item-delete-dialog .danger { background: #b42318; color: white; border-color: #b42318; }
.item-delete-dialog .refresh { color: var(--color-blue-button); }
.item-delete-dialog button:disabled { opacity: .45; cursor: default; }
</style>
