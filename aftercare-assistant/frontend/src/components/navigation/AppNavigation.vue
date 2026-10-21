<script setup lang="ts">
import { Bell, CircleDashed, KeyRound, SquareStack } from '@lucide/vue'
import brandMark from '@/assets/brand/brand-mark.svg'
import type { ItemFilter } from '@/types/item'

defineProps<{
  filter: ItemFilter
  allCount: number
  pendingCount: number
  storageLabel: string
}>()

const emit = defineEmits<{
  navigate: [filter: ItemFilter]
  settings: []
}>()
</script>

<template>
  <aside class="sidebar">
    <div class="brand">
      <img class="brand-symbol" :src="brandMark" width="26" height="26" alt="" aria-hidden="true" />
      <span class="brand-name">售后有据</span>
    </div>

    <div class="nav-section">
      <div class="nav-caption">资料库</div>
      <nav class="nav" aria-label="资料库导航">
        <button
          type="button"
          class="nav-button"
          :aria-current="filter === 'all' ? 'page' : undefined"
          @click="emit('navigate', 'all')"
        >
          <SquareStack aria-hidden="true" />
          <span>全部物品</span>
          <span class="nav-count">{{ allCount }}</span>
        </button>
        <button
          type="button"
          class="nav-button"
          :aria-current="filter === 'pending' ? 'page' : undefined"
          @click="emit('navigate', 'pending')"
        >
          <CircleDashed aria-hidden="true" />
          <span>待补充</span>
          <span class="nav-count">{{ pendingCount }}</span>
        </button>
        <button type="button" class="nav-button" @click="emit('settings')">
          <KeyRound aria-hidden="true" />
          <span>OCR 设置</span>
        </button>
        <button
          type="button"
          class="nav-button nav-button--disabled"
          disabled
          title="提醒（即将推出）"
          aria-label="提醒（即将推出）"
        >
          <Bell aria-hidden="true" />
          <span>提醒</span>
        </button>
      </nav>
      <p class="nav-soon">提醒功能即将推出</p>
    </div>

    <div class="sidebar-bottom">
      <div class="account">
        <span class="avatar">我</span>
        <span>个人空间</span>
      </div>
      <span>{{ storageLabel }}</span>
    </div>
  </aside>
</template>

<style scoped>
.sidebar {
  background: var(--color-side);
  border-right: 1px solid var(--color-line);
  padding: 24px 11px 18px;
  display: flex;
  flex-direction: column;
  gap: 29px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 8px;
  font-size: 17px;
  font-weight: 650;
  letter-spacing: -0.4px;
}

.brand-name {
  white-space: nowrap;
}

.brand-symbol {
  width: 26px;
  height: 26px;
  display: block;
  flex-shrink: 0;
}

.nav-section {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.nav-caption {
  padding: 0 11px;
  margin-bottom: 7px;
  font-size: 10px;
  letter-spacing: 0.4px;
  color: var(--color-secondary);
}

.nav {
  display: grid;
  gap: 4px;
}

.nav-button {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  text-align: left;
  padding: 9px 10px;
  min-height: 36px;
  border-radius: 7px;
  font-size: 12px;
  color: var(--color-label);
}

.nav-button :deep(svg) {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
}

.nav-button[aria-current='page'] {
  background: var(--color-blue-button);
  color: var(--color-white);
  font-weight: 500;
}

.nav-count {
  margin-left: auto;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  opacity: 0.75;
  white-space: nowrap;
}

.nav-button--disabled {
  opacity: 0.4;
}

.nav-button--disabled span {
  white-space: nowrap;
}

.nav-soon {
  margin: 6px 0 0 11px;
  font-size: 10px;
  color: var(--color-secondary);
  line-height: 1.5;
}

.sidebar-bottom {
  margin-top: auto;
  display: grid;
  gap: 15px;
  padding: 0 8px;
  color: var(--color-secondary);
  font-size: 11px;
}

.account {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--color-label);
}

.avatar {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: var(--color-bg);
  font-size: 11px;
}

/* 移动端：横向导航，"即将推出" 移到按钮组之外 */
@media (max-width: 690px) {
  .sidebar {
    padding: 16px 15px 8px;
    border-right: 0;
    border-bottom: 1px solid var(--color-line);
    gap: 16px;
  }
  .sidebar-bottom {
    display: none;
  }
  .nav-section {
    flex-direction: row;
    flex-wrap: wrap;
    gap: 5px;
    align-items: center;
  }
  .nav-caption {
    display: none;
  }
  .nav {
    display: flex;
    gap: 5px;
    flex-wrap: wrap;
  }
  .nav-button {
    width: auto;
    gap: 6px;
    padding: 8px 11px;
    min-height: 38px;
    font-size: 12px;
    flex-shrink: 0;
  }
  .nav-count {
    margin-left: 4px;
  }
  .nav-soon {
    margin: 0;
    margin-left: auto;
    font-size: 10px;
    white-space: nowrap;
  }
  .brand {
    font-size: 18px;
  }
}

/* 极窄屏：让导航项换行，避免挤压 */
@media (max-width: 390px) {
  .nav-section {
    flex-direction: column;
    align-items: stretch;
  }
  .nav {
    width: 100%;
  }
  .nav-button {
    width: 100%;
  }
  .nav-soon {
    margin-left: 0;
    margin-top: 6px;
    text-align: right;
  }
}
</style>
