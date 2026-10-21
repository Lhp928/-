<script setup lang="ts">
import type { Item } from '@/types/item'
import ItemListRow from './ItemListRow.vue'

defineProps<{
  items: readonly Item[]
  selectedId: string | null
  emptyText: string
}>()

const emit = defineEmits<{
  select: [id: string]
}>()
</script>

<template>
  <section class="list-column">
    <div class="list-heading">
      <span>最近购买</span>
      <span aria-live="polite">{{ items.length }} 件</span>
    </div>
    <div v-if="items.length > 0" class="list">
      <ItemListRow
        v-for="item in items"
        :key="item.id"
        :item="item"
        :selected="item.id === selectedId"
        @select="emit('select', $event)"
      />
    </div>
    <p v-else class="empty">{{ emptyText }}</p>
  </section>
</template>

<style scoped>
.list-column {
  border-right: 1px solid var(--color-line);
  padding: 14px 10px;
  background: var(--color-bg);
  min-width: 0;
}

.list-heading {
  display: flex;
  justify-content: space-between;
  color: var(--color-secondary);
  font-size: 10px;
  letter-spacing: 0.2px;
  padding: 1px 10px 11px;
}

.list {
  display: grid;
  gap: 3px;
}

.empty {
  padding: 32px 12px;
  text-align: center;
  color: var(--color-secondary);
  font-size: 12px;
}

@media (max-width: 690px) {
  .list-column {
    border-right: 0;
    padding: 17px 10px 28px;
  }
}
</style>