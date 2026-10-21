<script setup lang="ts">
import { FileImage, Plus, Trash2 } from '@lucide/vue'
import type { EvidenceFile, Item } from '@/types/item'
import { isApiMode } from '@/config/data-mode'

const props = defineProps<{
  item: Item
  busy?: boolean
}>()

const emit = defineEmits<{
  upload: []
  preview: [file: EvidenceFile]
  delete: [file: EvidenceFile]
}>()

const kindLabel: Record<EvidenceFile['kind'], string> = {
  receipt: '购买小票',
  warranty: '保修卡',
  chat: '聊天记录',
  screenshot: '订单截图',
}

function formatFileSize(bytes?: number): string {
  if (bytes === undefined) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function formatUploadedAt(uploadedAt?: string): string {
  if (!uploadedAt) return ''
  try {
    const d = new Date(uploadedAt)
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  } catch {
    return ''
  }
}

function canPreview(file: EvidenceFile): boolean {
  return isApiMode() && props.item.source !== 'sample' && !!file.id
}

function onFileClick(file: EvidenceFile): void {
  if (canPreview(file) && !props.busy) {
    emit('preview', file)
  }
}
</script>

<template>
  <div class="evidence">
    <p class="disclaimer">
      <span v-if="item.source === 'sample'">演示数据 · 合成样本，非真实凭证。</span>
      <span v-else>手动录入的信息，不代表凭证核验结果。</span>
    </p>

    <div class="evidence-actions">
      <button
        type="button"
        class="add-btn"
        :disabled="busy"
        @click="emit('upload')"
      >
        <Plus aria-hidden="true" />
        <span>添加凭证</span>
      </button>
    </div>

    <span v-if="item.files.length === 0" class="empty">
      <span v-if="item.source === 'manual'">暂无凭证 · 手动录入</span>
      <span v-else>暂无凭证。</span>
    </span>
    <ul v-else class="files">
      <li
        v-for="file in item.files"
        :key="file.id"
        class="file"
      >
        <button type="button" class="file-preview" :disabled="!canPreview(file) || busy" @click="onFileClick(file)">
          <span class="file-icon">
            <FileImage aria-hidden="true" />
          </span>
          <span class="file-body">
            <strong>{{ file.name }}</strong>
            <small>
              {{ kindLabel[file.kind] }}
              <span v-if="item.source === 'sample'">· 合成样本</span>
              <span v-else-if="file.sizeBytes">· {{ formatFileSize(file.sizeBytes) }}</span>
              <span v-if="file.uploadedAt"> · {{ formatUploadedAt(file.uploadedAt) }}</span>
            </small>
            <small v-if="item.source === 'sample'" class="sample-note">示例记录，无原始文件</small>
          </span>
        </button>
        <button v-if="canPreview(file)" type="button" class="delete-file" :disabled="busy" :aria-label="`删除凭证 ${file.name}`" @click="emit('delete', file)">
          <Trash2 aria-hidden="true" />
        </button>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.evidence {
  display: grid;
  gap: 12px;
}

.disclaimer {
  margin: 0;
  font-size: 10px;
  color: var(--color-secondary);
  line-height: 1.6;
}

.evidence-actions {
  display: flex;
}

.add-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--color-blue-button);
  padding: 8px 14px;
  border: 1px solid var(--color-line);
  border-radius: 8px;
  min-height: 36px;
}

.add-btn:hover {
  background: var(--color-fill);
}

.add-btn :deep(svg) {
  width: 15px;
  height: 15px;
}

.files {
  list-style: none;
}

.file {
  width: 100%;
  display: flex;
  align-items: center;
  text-align: left;
  gap: 12px;
  padding: 14px 0;
  border-bottom: 1px solid var(--color-line);
}

.file:last-child {
  border-bottom: 0;
}

.file-preview {
  display: flex;
  align-items: center;
  flex: 1;
  min-width: 0;
  gap: 12px;
  text-align: left;
  padding: 4px;
  cursor: pointer;
  border-radius: 6px;
}

.file-preview:hover:not(:disabled) {
  background: var(--color-fill);
}
.file-preview:disabled { cursor: default; }
.delete-file { display: grid; place-items: center; min-width: 44px; min-height: 44px; color: #b42318; border-radius: 7px; }
.delete-file svg { width: 17px; height: 17px; }
.delete-file:hover:not(:disabled) { background: var(--color-fill); }
.delete-file:disabled, .add-btn:disabled { opacity: .45; cursor: default; }

.file-icon {
  width: 32px;
  height: 39px;
  border: 1px solid var(--color-line);
  border-radius: 4px;
  background: var(--color-fill);
  display: grid;
  place-items: center;
  color: var(--color-secondary);
  flex-shrink: 0;
}

.file-icon :deep(svg) {
  width: 17px;
  height: 17px;
}

.file-body strong {
  font-weight: 500;
  font-size: 12px;
  display: block;
  overflow-wrap: anywhere;
}

.file-body small {
  font-size: 10px;
  display: block;
  color: var(--color-secondary);
  margin-top: 3px;
}

.sample-note {
  color: var(--color-secondary);
  opacity: 0.7;
}

.empty {
  color: var(--color-secondary);
  font-size: 12px;
}
</style>
