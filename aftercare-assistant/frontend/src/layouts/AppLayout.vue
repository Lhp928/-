<script setup lang="ts">
import { onMounted, shallowRef } from 'vue'
import { provide } from 'vue'
import AppNavigation from '@/components/navigation/AppNavigation.vue'
import OcrKeySettingsDialog from '@/components/settings/OcrKeySettingsDialog.vue'
import { ItemsWorkspaceKey } from '@/composables/itemsWorkspaceContext'
import { useItemsWorkspace } from '@/composables/useItemsWorkspace'
import { useItemsStore } from '@/stores/items'
import { isApiMode } from '@/config/data-mode'

const itemsStore = useItemsStore()
const workspace = useItemsWorkspace()
const ocrSettingsOpen = shallowRef(false)

provide(ItemsWorkspaceKey, workspace)

const { filter, counts, setFilter } = workspace

onMounted(() => {
  if (itemsStore.status === 'idle') {
    itemsStore.initialize()
  }
})
</script>

<template>
  <div class="layout">
    <div class="shell">
      <AppNavigation
        :filter="filter"
        :storage-label="isApiMode() ? '服务端存储' : '本地资料 · 浏览器存储'"
        :all-count="counts.all"
        :pending-count="counts.pending"
        @navigate="setFilter"
        @settings="ocrSettingsOpen = true"
      />
      <main class="main">
        <RouterView />
      </main>
    </div>
    <footer class="app-footer">
      <span v-if="isApiMode()">资料保存在服务端。</span>
      <span v-else>资料保存在当前浏览器，清除浏览数据将丢失。</span>
      <span>提醒功能即将推出。</span>
    </footer>
    <OcrKeySettingsDialog v-model:open="ocrSettingsOpen" />
  </div>
</template>

<style scoped>
.layout {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}

.shell {
  display: grid;
  grid-template-columns: 150px minmax(0, 1fr);
  flex: 1;
}

.main {
  min-width: 0;
}

.app-footer {
  border-top: 1px solid var(--color-line);
  padding: 9px 25px;
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 10px;
  line-height: 1.4;
  color: var(--color-secondary);
  background: var(--color-chrome);
}

@media (max-width: 900px) {
  .shell {
    grid-template-columns: 132px minmax(0, 1fr);
  }
}

@media (max-width: 690px) {
  .shell {
    display: block;
  }
  .app-footer {
    padding: 12px 17px;
    flex-wrap: wrap;
  }
}
</style>
