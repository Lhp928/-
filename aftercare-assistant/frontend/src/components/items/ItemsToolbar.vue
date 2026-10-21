<script setup lang="ts">
import { computed } from 'vue'
import { Plus, Search } from '@lucide/vue'

const props = defineProps<{
  title: string
  query: string
  resultCount: number
}>()

const emit = defineEmits<{
  'update:query': [value: string]
  add: []
}>()

// Use Vue's native v-model composition handling so IME drafts do not navigate.
const searchQuery = computed({
  get: () => props.query,
  set: (value: string) => emit('update:query', value),
})

function onAdd(): void {
  emit('add')
}
</script>

<template>
  <header class="toolbar">
    <div class="toolbar-title">
      <h1>{{ title }}</h1>
      <small>{{ resultCount }} 件</small>
    </div>
    <div class="toolbar-actions">
      <label class="search">
        <Search aria-hidden="true" />
        <input
          type="search"
          v-model="searchQuery"
          placeholder="搜索物品"
          aria-label="搜索物品"
        />
      </label>
      <button
        type="button"
        class="btn btn-primary"
        @click="onAdd"
        title="添加物品"
        aria-label="添加物品"
      >
        <Plus aria-hidden="true" />
        <span>添加</span>
      </button>
    </div>
  </header>
</template>

<style scoped>
.toolbar {
  min-height: 81px;
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 22px 26px 18px;
  background: var(--color-bg);
}

.toolbar-title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-shrink: 0;
}

.toolbar-title h1 {
  font-size: var(--font-size-h1);
  line-height: 1.2;
  letter-spacing: -0.8px;
  font-weight: 650;
}

.toolbar-title small {
  color: var(--color-secondary);
  font-size: 12px;
}

.toolbar-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.search {
  display: flex;
  align-items: center;
  gap: 6px;
  background: var(--color-fill);
  border-radius: 7px;
  padding: 6px 9px;
  max-width: 190px;
  color: var(--color-secondary);
  border: 1px solid transparent;
  transition: border-color 0.15s;
}

.search:focus-within {
  border-color: var(--color-blue);
  box-shadow: 0 0 0 1px var(--color-blue);
}

.search :deep(svg) {
  width: 16px;
  height: 16px;
}

.search input {
  width: 100%;
  min-width: 0;
  border: 0;
  background: none;
  outline: none;
  padding: 0;
  font-size: 12px;
  color: var(--color-label);
}

.btn {
  border: 1px solid var(--color-line);
  background: var(--color-bg);
  border-radius: 7px;
  padding: 7px 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 12px;
  min-height: 32px;
  white-space: nowrap;
}

.btn :deep(svg) {
  width: 15px;
  height: 15px;
}

.btn-primary {
  background: var(--color-blue-button);
  border-color: var(--color-blue-button);
  color: var(--color-white);
}

.soon-hint {
  font-size: 10px;
  color: var(--color-secondary);
  flex-shrink: 0;
}

@media (max-width: 900px) {
  .toolbar {
    padding: 20px 19px 16px;
  }
  .search {
    max-width: 130px;
  }
}

@media (max-width: 690px) {
  .toolbar {
    padding: 20px 17px 15px;
    min-height: 70px;
    flex-wrap: wrap;
  }
  .search {
    max-width: 135px;
  }
  .toolbar-title h1 {
    font-size: 26px;
  }
  .toolbar-title {
    gap: 8px;
  }
  .search input {
    font-size: 16px;
  }
  .btn {
    min-height: 40px;
  }
}

@media (max-width: 390px) {
  .search {
    max-width: 110px;
  }
  .toolbar-title small {
    display: none;
  }
  .toolbar-actions {
    gap: 6px;
  }
  .toolbar {
    gap: 8px;
  }
}
</style>