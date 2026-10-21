<script setup lang="ts">
import type { TimelineEvent, Item } from '@/types/item'

defineProps<{
  events: readonly TimelineEvent[]
  item: Item
}>()
</script>

<template>
  <div class="timeline">
    <p class="disclaimer">
      <span v-if="item.source === 'sample'">演示数据 · 合成样本，非真实凭证。</span>
      <span v-else>手动录入的信息，不代表凭证核验结果。</span>
    </p>
    <span v-if="events.length === 0" class="empty">暂无时间线记录。</span>
    <ol v-else class="events">
      <li v-for="(event, index) in events" :key="index" class="event">
        <small>{{ event.date }}</small>
        <h3>{{ event.title }}</h3>
        <p>{{ event.note }}</p>
      </li>
    </ol>
  </div>
</template>

<style scoped>
.events {
  list-style: none;
}

.event {
  position: relative;
  margin-left: 4px;
  border-left: 1px solid var(--color-line);
  padding: 0 0 23px 18px;
}

.event:last-child {
  padding-bottom: 0;
}

.event::before {
  content: '';
  width: 5px;
  height: 5px;
  background: var(--color-secondary);
  position: absolute;
  left: -3px;
  top: 6px;
  border-radius: 50%;
}

.event small {
  font-size: 10px;
  color: var(--color-secondary);
}

.event h3 {
  font-size: 12px;
  font-weight: 550;
  margin-top: 4px;
}

.event p {
  font-size: 12px;
  margin-top: 5px;
  color: var(--color-label);
}

.empty {
  color: var(--color-secondary);
  font-size: 12px;
}

.disclaimer {
  margin: 0 0 16px;
  font-size: 10px;
  color: var(--color-secondary);
  line-height: 1.6;
}
</style>