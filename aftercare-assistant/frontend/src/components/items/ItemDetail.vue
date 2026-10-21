<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ChevronLeft, FileArchive, SquarePen, ClipboardCheck, Trash2 } from '@lucide/vue'
import type { Item } from '@/types/item'
import type { EvidenceFile } from '@/types/item'
import ItemOverview from './ItemOverview.vue'
import EvidenceList from '../evidence/EvidenceList.vue'
import TimelinePanel from './TimelinePanel.vue'
import EvidenceUploadDialog from '../evidence/EvidenceUploadDialog.vue'
import ImagePreviewDialog from '../evidence/ImagePreviewDialog.vue'
import EvidenceDeleteDialog from '../evidence/EvidenceDeleteDialog.vue'
import { useItemsStore } from '@/stores/items'
import { isApiMode } from '@/config/data-mode'

const props = defineProps<{
  item: Item | null
  showBack: boolean
  notFound: boolean
}>()

const emit = defineEmits<{
  back: []
  edit: []
  uploaded: [item: Item]
  verify: []
  export: []
  delete: []
  'preview-file': [file: EvidenceFile]
}>()

const tabs = [
  { id: 'overview', label: '概览' },
  { id: 'evidence', label: '凭证' },
  { id: 'timeline', label: '时间线' },
] as const

type TabId = (typeof tabs)[number]['id']

const activeTab = ref<TabId>('overview')

const uploadOpen = ref(false)
const previewOpen = ref(false)
const previewFile = ref<EvidenceFile | null>(null)
const deleteOpen = ref(false)
const deleteFile = ref<EvidenceFile | null>(null)
const itemsStore = useItemsStore()
const evidenceBusy = computed(() => itemsStore.saving || itemsStore.uploading || itemsStore.confirming || itemsStore.deleting)

function handleDelete(file: EvidenceFile): void {
  if (evidenceBusy.value) return
  deleteFile.value = file
  deleteOpen.value = true
}
watch(() => props.item?.id, () => { if (!itemsStore.deleting) deleteOpen.value = false })
watch(() => props.item?.files.map(file => file.id).join(','), () => {
  if (previewFile.value && !props.item?.files.some(file => file.id === previewFile.value?.id)) previewOpen.value = false
})

function selectTab(id: TabId): void {
  activeTab.value = id
}

function handleUpload(): void {
  uploadOpen.value = true
}

function handlePreview(file: EvidenceFile): void {
  previewFile.value = file
  previewOpen.value = true
}

function handleUploaded(item: Item): void {
  emit('uploaded', item)
}

function onTabKeydown(event: KeyboardEvent): void {
  const index = tabs.findIndex((tab) => tab.id === activeTab.value)
  const length = tabs.length
  let nextIndex = index

  switch (event.key) {
    case 'ArrowRight':
      nextIndex = (index + 1) % length
      break
    case 'ArrowLeft':
      nextIndex = (index - 1 + length) % length
      break
    case 'Home':
      nextIndex = 0
      break
    case 'End':
      nextIndex = length - 1
      break
    default:
      return
  }

  event.preventDefault()
  const nextTab = tabs[nextIndex]
  if (!nextTab) return
  activeTab.value = nextTab.id
  void nextTick(() => {
    document.getElementById(`tab-${nextTab.id}`)?.focus()
  })
}
</script>

<template>
  <article class="detail">
    <template v-if="notFound">
      <button type="button" class="back-link" @click="emit('back')">
        <ChevronLeft aria-hidden="true" />
        全部物品
      </button>
      <p class="empty-text">未找到该物品。</p>
    </template>

    <p v-else-if="!item" class="empty-text">没有匹配的物品。</p>

    <template v-else>
      <button v-if="showBack" type="button" class="back-link" @click="emit('back')">
        <ChevronLeft aria-hidden="true" />
        全部物品
      </button>

      <div class="detail-heading">
        <span class="breadcrumb">{{ item.category }}</span>
        <div class="detail-actions">
          <button
            v-if="isApiMode() && item.source !== 'sample'"
            type="button"
            class="icon-button item-delete-button"
            title="删除整个物品"
            aria-label="删除整个物品"
            :disabled="evidenceBusy"
            @click="emit('delete')"
          >
            <Trash2 aria-hidden="true" />
          </button>
          <button
            type="button"
            class="icon-button verify-button"
            title="核对信息"
            aria-label="核对信息"
            @click="emit('verify')"
          >
            <ClipboardCheck aria-hidden="true" />
          </button>
          <button
            type="button"
            class="icon-button"
            title="编辑信息"
            aria-label="编辑信息"
            @click="emit('edit')"
          >
            <SquarePen aria-hidden="true" />
          </button>
          <button
            type="button"
            class="icon-button"
            title="导出材料"
            aria-label="导出材料"
            @click="emit('export')"
          >
            <FileArchive aria-hidden="true" />
          </button>
        </div>
      </div>

      <div class="product-hero">
        <div class="product-art" aria-hidden="true">
          <div v-if="item.art === 'keyboard'" class="shape shape--keyboard">
            <span v-for="n in 30" :key="n"></span>
          </div>
          <div v-else-if="item.art === 'generic'" class="shape shape--generic" aria-hidden="true"></div>
          <div v-else class="shape" :class="`shape--${item.art}`"></div>
        </div>
        <div class="product-caption">
          <h2>{{ item.name }}</h2>
          <p>{{ item.model }}</p>
          <span class="mini-status" :class="{ done: item.status === 'confirmed' }">
            {{ item.status === 'confirmed' ? '已核对' : '待补充' }}
          </span>
        </div>
      </div>

      <div class="tabs" role="tablist" aria-label="物品详情">
        <button
          v-for="tab in tabs"
          :id="`tab-${tab.id}`"
          :key="tab.id"
          role="tab"
          type="button"
          :aria-selected="activeTab === tab.id"
          :aria-controls="`panel-${tab.id}`"
          :tabindex="activeTab === tab.id ? 0 : -1"
          @click="selectTab(tab.id)"
          @keydown="onTabKeydown"
        >
          {{ tab.label }}
          <span v-if="tab.id === 'evidence'" class="tab-count">{{ item.files.length }}</span>
        </button>
      </div>

      <div
        v-if="activeTab === 'overview'"
        id="panel-overview"
        role="tabpanel"
        aria-labelledby="tab-overview"
      >
        <ItemOverview :item="item" @edit="emit('edit')" />
      </div>
      <div
        v-else-if="activeTab === 'evidence'"
        id="panel-evidence"
        role="tabpanel"
        aria-labelledby="tab-evidence"
      >
        <EvidenceList :item="item" :busy="evidenceBusy" @upload="handleUpload" @preview="handlePreview" @delete="handleDelete" />
      </div>
      <div
        v-else
        id="panel-timeline"
        role="tabpanel"
        aria-labelledby="tab-timeline"
      >
        <TimelinePanel :events="item.events" :item="item" />
      </div>
    </template>

    <EvidenceUploadDialog
      v-model:open="uploadOpen"
      :item="item"
      @uploaded="handleUploaded"
    />
    <ImagePreviewDialog
      v-model:open="previewOpen"
      :item-id="item?.id ?? ''"
      :file-id="previewFile?.id ?? ''"
      :file-name="previewFile?.name ?? ''"
    />
    <EvidenceDeleteDialog v-model:open="deleteOpen" :item="item" :file="deleteFile" />
  </article>
</template>

<style scoped>
.detail {
  min-width: 0;
  padding: 22px 26px 24px;
}

.back-link {
  color: var(--color-blue);
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 10px 0;
  min-height: 44px;
}

.back-link :deep(svg) {
  width: 13px;
  height: 13px;
}

.empty-text {
  padding: 48px 0;
  text-align: center;
  color: var(--color-secondary);
  font-size: 12px;
}

.detail-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 20px;
}

.breadcrumb {
  font-size: 10px;
  color: var(--color-secondary);
}

.detail-actions {
  display: flex;
  gap: 3px;
  align-items: center;
}


.icon-button {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 6px;
  color: var(--color-secondary);
}

.icon-button:not(:disabled):hover {
  background: var(--color-fill);
}

.item-delete-button { width: 44px; height: 44px; color: #b42318; }
.item-delete-button:disabled { opacity: .45; cursor: default; }

.icon-button :deep(svg) {
  width: 16px;
  height: 16px;
}

.product-hero {
  display: flex;
  align-items: center;
  gap: 23px;
  padding: 6px 0 24px;
  border-bottom: 1px solid var(--color-line);
}

.product-art {
  width: 110px;
  height: 124px;
  display: grid;
  place-items: center;
  position: relative;
  flex-shrink: 0;
}

.product-art::after {
  content: '';
  position: absolute;
  bottom: 7px;
  width: 73px;
  height: 8px;
  border-radius: 50%;
  background: #0000000f;
  filter: blur(4px);
}

.product-caption {
  min-width: 0;
}

.product-caption h2 {
  font-size: var(--font-size-h2);
  line-height: 1.25;
  letter-spacing: -0.6px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.product-caption p {
  margin-top: 7px;
  color: var(--color-secondary);
  font-size: 11px;
  overflow-wrap: anywhere;
}

.mini-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--color-orange);
  font-size: 10px;
  padding: 4px 7px;
  background: var(--color-orange-fill);
  border-radius: 5px;
  margin-top: 12px;
}

.mini-status.done {
  background: var(--color-fill);
  color: var(--color-green);
}

.tabs {
  display: flex;
  gap: 24px;
  border-bottom: 1px solid var(--color-line);
  margin: 0 0 20px;
}

.tabs button {
  position: relative;
  padding: 13px 0 11px;
  font-size: 11px;
  color: var(--color-secondary);
  min-height: 38px;
}

.tabs button[aria-selected='true'] {
  color: var(--color-label);
  font-weight: 550;
}

.tabs button[aria-selected='true']::after {
  position: absolute;
  content: '';
  height: 2px;
  background: var(--color-label);
  left: 0;
  right: 0;
  bottom: -1px;
  border-radius: 2px;
}

.tab-count {
  margin-left: 4px;
  font-variant-numeric: tabular-nums;
  opacity: 0.75;
}

/* 产品示意图（CSS 绘图形，非 emoji / 图片） */
.shape--headphones {
  position: relative;
  width: 82px;
  height: 90px;
  border: 9px solid #5e626a;
  border-bottom: 0;
  border-radius: 47px 47px 0 0;
  transform: rotate(-9deg);
  box-shadow: inset 0 3px 0 #aaaeb4;
}

.shape--headphones::before,
.shape--headphones::after {
  content: '';
  position: absolute;
  top: 42px;
  width: 24px;
  height: 47px;
  background: linear-gradient(100deg, #777b83, #3b3d43);
  border: 4px solid #34363b;
  border-radius: 12px;
  box-shadow: inset 2px 0 0 #a0a3a8;
}

.shape--headphones::before {
  left: -14px;
  transform: rotate(-9deg);
}

.shape--headphones::after {
  right: -14px;
  transform: rotate(9deg);
}

.shape--coffee {
  width: 68px;
  height: 88px;
  position: relative;
  background: linear-gradient(90deg, #959ba0, #e1e4e6 28%, #b5bbc0 70%, #878d91);
  border-radius: 9px 9px 5px 5px;
  box-shadow: inset 0 2px 0 #fafafa;
}

.shape--coffee::before {
  content: '';
  position: absolute;
  left: 10px;
  right: 10px;
  top: 39px;
  height: 35px;
  background: #242528;
  border-radius: 4px 4px 0 0;
  border-bottom: 5px solid #6c7174;
}

.shape--coffee::after {
  content: '';
  position: absolute;
  left: 27px;
  top: 8px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 3px solid #5d656a;
  background: #dfe5e8;
  box-shadow: 0 48px 0 2px #ededeb;
}

.shape--lamp {
  height: 90px;
  width: 5px;
  position: relative;
  background: #62676d;
  transform: rotate(8deg);
  border-radius: 4px;
}

.shape--lamp::before {
  content: '';
  position: absolute;
  width: 70px;
  height: 15px;
  border-radius: 40%;
  background: linear-gradient(#d1d4d8, #848a91);
  left: -31px;
  bottom: 0;
}

.shape--lamp::after {
  content: '';
  position: absolute;
  width: 70px;
  height: 30px;
  border-radius: 40px 40px 8px 8px;
  background: linear-gradient(#dce0e4, #91979f);
  left: -31px;
  top: -2px;
  transform: rotate(-15deg);
}

.shape--keyboard {
  width: 105px;
  height: 51px;
  background: linear-gradient(#e2e4e7, #b2b7bc);
  border-radius: 6px;
  border: 1px solid #9ca0a6;
  transform: perspective(120px) rotateX(20deg) rotateZ(-7deg);
  padding: 5px;
  display: grid;
  grid-template-columns: repeat(10, 1fr);
  gap: 2px;
  box-shadow: 0 3px 0 #7f858b;
}

.shape--keyboard span {
  background: #f6f6f7;
  border-radius: 2px;
  border-bottom: 1px solid #9da2a8;
}

/* 通用物品示意图（手动录入默认） */
.shape--generic {
  width: 74px;
  height: 88px;
  background: var(--color-fill);
  border: 1.5px dashed var(--color-secondary);
  border-radius: 8px;
  position: relative;
}

.shape--generic::before {
  content: '';
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 40px;
  height: 32px;
  background: var(--color-secondary);
  opacity: 0.3;
  border-radius: 2px;
}

.shape--generic::after {
  content: '';
  position: absolute;
  top: 12px;
  left: 50%;
  transform: translateX(-50%);
  width: 24px;
  height: 6px;
  background: var(--color-secondary);
  opacity: 0.2;
  border-radius: 2px;
}

@media (max-width: 900px) {
  .detail {
    padding: 18px;
  }
  .product-hero {
    gap: 12px;
  }
  .product-art {
    width: 82px;
    height: 112px;
    transform: scale(0.85);
  }
  .product-caption h2 {
    font-size: 21px;
  }
}

@media (max-width: 690px) {
  .detail {
    padding: 0 22px 30px;
  }
  .detail-heading {
    margin: 4px 0 15px;
  }
  .back-link {
    margin: 17px 0 9px;
  }
  .product-hero {
    gap: 20px;
  }
  .product-art {
    width: 105px;
    height: 127px;
    transform: none;
  }
  .product-caption h2 {
    font-size: 24px;
  }
}

@media (max-width: 390px) {
  .product-hero {
    gap: 10px;
  }
  .product-caption h2 {
    font-size: 22px;
  }
}
</style>
