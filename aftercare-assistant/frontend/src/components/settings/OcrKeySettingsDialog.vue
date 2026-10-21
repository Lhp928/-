<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed, onUnmounted, shallowRef, useTemplateRef, watch } from 'vue'
import { KeyRound, Loader2, Trash2, X } from '@lucide/vue'
import { useDialogLayer } from '@/composables/useDialogLayer'
import { isApiMode } from '@/config/data-mode'
import { deleteOcrKey, fetchOcrKeyStatus, saveOcrKey } from '@/services/api/ocr-settings'
import type { ApiError } from '@/types/api'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ 'update:open': [value: boolean] }>()
const dialogRef = useTemplateRef<HTMLElement>('dialog')
const keyInput = useTemplateRef<HTMLInputElement>('key-input')
const keyValue = shallowRef('')
const configured = shallowRef<boolean | null>(null)
const loading = shallowRef(false)
const saving = shallowRef(false)
const deleting = shallowRef(false)
const confirmDelete = shallowRef(false)
const error = shallowRef('')
const notice = shallowRef('')
let session = 0
const busy = computed(() => saving.value || deleting.value)
const { activate, deactivate } = useDialogLayer({
  open: computed(() => props.open), containerRef: dialogRef,
  onEscape: close, initialFocus: () => keyInput.value && !keyInput.value.disabled ? keyInput.value : dialogRef.value,
})

function close(): void {
  if (!busy.value) emit('update:open', false)
}

async function loadStatus(): Promise<void> {
  const current = session
  loading.value = true
  error.value = ''
  try {
    const status = await fetchOcrKeyStatus()
    if (current === session && props.open) configured.value = status.configured
  } catch (cause) {
    if (current === session && props.open) error.value = (cause as ApiError).message
  } finally {
    if (current === session) loading.value = false
  }
}

async function save(): Promise<void> {
  if (busy.value || loading.value || !keyValue.value.trim() || !isApiMode()) return
  saving.value = true
  error.value = ''
  notice.value = ''
  confirmDelete.value = false
  try {
    configured.value = (await saveOcrKey(keyValue.value)).configured
    keyValue.value = ''
    notice.value = '密钥已保存，新的识别请求会立即使用此密钥。'
  } catch (cause) {
    error.value = (cause as ApiError).message
  } finally { saving.value = false }
}

async function remove(): Promise<void> {
  if (busy.value || loading.value || !confirmDelete.value) return
  deleting.value = true
  keyValue.value = ''
  error.value = ''
  notice.value = ''
  try {
    configured.value = (await deleteOcrKey()).configured
    confirmDelete.value = false
    notice.value = '密钥已删除，刷新或重启后也不会恢复。'
  } catch (cause) {
    error.value = (cause as ApiError).message
  } finally { deleting.value = false }
}

watch(() => props.open, open => {
  session++
  keyValue.value = ''
  configured.value = null
  confirmDelete.value = false
  error.value = ''
  notice.value = ''
  loading.value = false
  if (open) {
    activate()
    if (isApiMode()) void loadStatus()
  } else { deactivate() }
}, { immediate: true })
onUnmounted(() => { session++; keyValue.value = '' })
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="key-scrim" role="dialog" aria-modal="true" aria-labelledby="ocr-key-title" @click.self="close">
      <section ref="dialog" class="key-dialog" tabindex="-1">
        <header class="key-header">
          <h2 id="ocr-key-title"><KeyRound aria-hidden="true" />OCR API Key 设置</h2>
          <button type="button" class="icon-button" aria-label="关闭设置" :disabled="busy" @click="close"><X aria-hidden="true" /></button>
        </header>
        <div class="key-body">
          <p class="hint">用于订单图片识别和字段提取。密钥保存在后端，刷新和重启后仍有效；此处不会回显已保存的密钥。</p>
          <p v-if="!isApiMode()" class="message error">本地浏览器模式不支持配置密钥，请使用服务端模式。</p>
          <template v-else>
            <p class="status" role="status">
              <Loader2 v-if="loading" class="spinning" aria-hidden="true" />
              {{ loading ? '正在读取配置…' : configured === true ? '已配置密钥' : configured === false ? '尚未配置密钥' : '配置状态未确认' }}
            </p>
            <form @submit.prevent="save">
              <label for="ocr-api-key">{{ configured ? '替换密钥' : '输入密钥' }}</label>
              <input id="ocr-api-key" ref="key-input" v-model="keyValue" type="password" autocomplete="off"
                autocapitalize="off" :spellcheck="false" maxlength="512" placeholder="输入 DeepSeek API Key"
                :disabled="busy || loading" />
              <p class="hint">留空不会改变当前配置。OCR 与信息提取共用此密钥。</p>
              <button class="action primary" type="submit" :disabled="busy || loading || !keyValue.trim()" :aria-busy="saving">
                {{ saving ? '正在保存…' : '保存密钥' }}
              </button>
            </form>
            <div v-if="configured" class="delete-area">
              <template v-if="confirmDelete">
                <p>删除后，新的识别请求将无法使用此密钥，已保存的档案和凭证保留。</p>
                <div class="actions">
                  <button type="button" class="action secondary" :disabled="busy" @click="confirmDelete = false">取消</button>
                  <button type="button" class="action danger" :disabled="busy" @click="remove">{{ deleting ? '正在删除…' : '确认删除密钥' }}</button>
                </div>
              </template>
              <button v-else type="button" class="action danger" :disabled="busy || loading" @click="confirmDelete = true"><Trash2 aria-hidden="true" />删除已保存的密钥</button>
            </div>
          </template>
          <p v-if="error" class="message error" role="alert">{{ formatUserMessage(error) }}</p>
          <p v-if="notice" class="message success" role="status">{{ notice }}</p>
          <button v-if="error && !busy && isApiMode()" type="button" class="action secondary" @click="loadStatus">重新读取配置状态</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.key-scrim { position: fixed; inset: 0; z-index: 130; display: grid; place-items: center; padding: 20px; background: rgb(0 0 0 / 32%); }
.key-dialog { width: 100%; max-width: 480px; max-height: 90dvh; overflow-y: auto; background: var(--color-bg); border-radius: 16px; box-shadow: 0 24px 80px rgb(0 0 0 / 25%); }
.key-header { display: flex; justify-content: space-between; align-items: center; padding: 12px 18px; border-bottom: 1px solid var(--color-line); }
.key-header h2 { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 17px; font-weight: 600; }
.key-header svg, .action svg, .status svg { width: 17px; height: 17px; }
.icon-button { width: 44px; height: 44px; display: grid; place-items: center; }
.key-body { display: grid; gap: 16px; padding: 20px; }
.hint { margin: 0; color: var(--color-secondary); font-size: 12px; line-height: 1.6; }
.status { display: flex; gap: 7px; align-items: center; margin: 0; font-size: 13px; }
form { display: grid; gap: 10px; }
label { font-size: 13px; font-weight: 500; }
input { min-height: 44px; width: 100%; border: 1px solid var(--color-line); border-radius: 8px; padding: 10px 12px; background: var(--color-bg); color: var(--color-label); font: inherit; }
.action { min-height: 44px; padding: 9px 14px; border-radius: 8px; display: inline-flex; gap: 7px; align-items: center; justify-content: center; font-size: 13px; }
.primary { background: var(--color-blue-button); color: var(--color-white); }
.secondary { border: 1px solid var(--color-line); }
.danger { color: var(--color-orange); border: 1px solid var(--color-line); }
.delete-area { padding-top: 14px; border-top: 1px solid var(--color-line); font-size: 12px; line-height: 1.6; }
.actions { display: flex; gap: 8px; justify-content: flex-end; }
.message { margin: 0; padding: 10px 12px; border-radius: 8px; font-size: 12px; line-height: 1.6; background: var(--color-fill); }
.error { color: var(--color-orange); }
.success { color: var(--color-label); }
button:disabled { opacity: .45; cursor: default; }
.spinning { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .spinning { animation: none; } }
</style>
