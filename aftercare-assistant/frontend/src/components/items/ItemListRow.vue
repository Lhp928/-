<script setup lang="ts">
import { computed } from 'vue'
import { Coffee, Headphones, Keyboard, LampDesk, Package } from '@lucide/vue'
import type { Component } from 'vue'
import type { IconKind, Item } from '@/types/item'

const props = defineProps<{
  item: Item
  selected: boolean
}>()

const emit = defineEmits<{
  select: [id: string]
}>()

const iconMap: Record<IconKind, Component> = {
  headphones: Headphones,
  coffee: Coffee,
  'lamp-desk': LampDesk,
  keyboard: Keyboard,
  package: Package,
}

const monthLabel = computed<string>(() => {
  if (!props.item.purchaseDate) return '日期待补充'
  return props.item.purchaseDate.slice(0, 7).replace('-', '.')
})
</script>

<template>
  <button
    type="button"
    class="item"
    :aria-current="selected ? 'true' : undefined"
    @click="emit('select', item.id)"
  >
    <span class="thumb">
      <component :is="iconMap[item.icon]" aria-hidden="true" />
    </span>
    <span class="body">
      <span class="name">{{ item.name }}</span>
      <span class="meta">{{ item.merchant || '商家待补充' }} · {{ monthLabel }}</span>
      <span class="status" :class="{ ok: item.status === 'confirmed' }">
        {{ item.status === 'confirmed' ? '已核对' : '待补充' }}
      </span>
    </span>
  </button>
</template>

<style scoped>
.item {
  display: flex;
  align-items: center;
  gap: 11px;
  width: 100%;
  text-align: left;
  padding: 12px 10px;
  border-radius: 9px;
  position: relative;
  min-width: 0;
}

.item[aria-current='true'] {
  background: var(--color-selected);
}

.thumb {
  width: 44px;
  height: 48px;
  background: var(--color-fill);
  border: 1px solid #e3e3e5;
  border-radius: 8px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.thumb :deep(svg) {
  width: 23px;
  height: 23px;
  color: var(--color-secondary);
}

.body {
  display: block;
  min-width: 0;
}

.name {
  display: block;
  font-size: 12px;
  line-height: 1.4;
  font-weight: 550;
  overflow-wrap: anywhere;
}

.meta {
  display: block;
  font-size: 10px;
  overflow-wrap: anywhere;
  color: var(--color-secondary);
  margin-top: 4px;
  line-height: 1.5;
}

.status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  margin-top: 6px;
  color: var(--color-orange);
}

.status::before {
  content: '';
  width: 4px;
  height: 4px;
  background: currentColor;
  border-radius: 50%;
}

.status.ok {
  color: var(--color-secondary);
}

@media (max-width: 900px) {
  .item {
    gap: 8px;
    padding: 11px 8px;
  }
  .thumb {
    width: 35px;
    height: 43px;
  }
  .name {
    font-size: 11px;
  }
}

@media (max-width: 690px) {
  .item {
    padding: 15px 11px;
    gap: 15px;
  }
  .thumb {
    width: 48px;
    height: 55px;
  }
  .name {
    font-size: 14px;
  }
  .meta,
  .status {
    font-size: 11px;
  }
}
</style>
