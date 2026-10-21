<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, ChevronRight, Info } from '@lucide/vue'
import type { Item } from '@/types/item'
import { centsToPriceLabel, isoDateToChinese } from '@/utils/format'

const props = defineProps<{
  item: Item
}>()

const emit = defineEmits<{
  edit: []
}>()

const priceLabel = computed<string>(() => {
  const label = centsToPriceLabel(props.item.priceInCents)
  return label ?? '待补充'
})

const purchaseLabel = computed<string>(() => isoDateToChinese(props.item.purchaseDate) ?? '待补充')
const deadlineLabel = computed<string>(() => props.item.deadline ?? '待补充')

const sourceLabel = computed<string>(() =>
  props.item.source === 'manual' ? '手动录入' : '合成样本',
)
</script>

<template>
  <div class="overview">
    <dl class="facts">
      <div>
        <dt>购买日期</dt>
        <dd>{{ purchaseLabel }}</dd>
      </div>
      <div>
        <dt>实付金额</dt>
        <dd>{{ priceLabel }}</dd>
      </div>
      <div>
        <dt>商家</dt>
        <dd>{{ item.merchant || '待补充' }}</dd>
      </div>
      <div>
        <dt>保修到期日</dt>
        <dd>{{ deadlineLabel }}</dd>
      </div>
    </dl>

    <section class="promise">
      <div class="section-title">
        <h3>商家承诺</h3>
        <button
          type="button"
          class="link"
          disabled
          title="查看原文（即将推出）"
          aria-label="查看承诺原文（即将推出）"
        >
          查看原文
          <ArrowUpRight aria-hidden="true" />
        </button>
      </div>
      <blockquote class="quote">
        {{ item.quote || '暂无商家承诺记录。' }}
        <footer>{{ item.merchant || '待补充' }} · {{ sourceLabel }}</footer>
      </blockquote>
    </section>

    <div v-if="item.missing" class="attention">
      <Info aria-hidden="true" />
      <p>{{ item.missing }}</p>
      <button type="button" title="补充信息" aria-label="补充信息" @click="emit('edit')">
        补充
        <ChevronRight aria-hidden="true" />
      </button>
    </div>

    <p v-if="item.source === 'sample'" class="disclaimer">演示数据 · 合成样本，非真实凭证。</p>
    <p v-else class="disclaimer">手动录入的信息，不代表凭证核验结果。</p>
  </div>
</template>

<style scoped>
.facts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px 24px;
  margin: 0 0 23px;
}

.facts dt {
  font-size: 10px;
  color: var(--color-secondary);
  margin-bottom: 5px;
}

.facts dd {
  margin: 0;
  font-size: 12px;
  font-weight: 450;
  overflow-wrap: anywhere;
}

.promise {
  border-top: 1px solid var(--color-line);
  padding-top: 18px;
}

.section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 11px;
  gap: 10px;
}

.section-title h3 {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}

.link {
  color: var(--color-blue);
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 2px 0;
}

.link :deep(svg) {
  width: 13px;
  height: 13px;
}

.quote {
  font-size: 12px;
  line-height: 1.75;
  overflow-wrap: anywhere;
  padding: 0 0 0 12px;
  border-left: 2px solid var(--color-line);
  margin: 12px 0;
  color: var(--color-label);
}

.quote footer {
  font-size: 10px;
  color: var(--color-secondary);
  margin-top: 5px;
}

.attention {
  display: flex;
  gap: 10px;
  align-items: center;
  background: var(--color-orange-fill);
  border-radius: 8px;
  padding: 11px 12px;
  margin-top: 18px;
  color: var(--color-orange);
}

.attention :deep(svg) {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
}

.attention p {
  font-size: 11px;
  line-height: 1.6;
}

.attention button {
  margin-left: auto;
  flex-shrink: 0;
  color: var(--color-orange);
  font-weight: 550;
  font-size: 11px;
  display: flex;
  gap: 3px;
  align-items: center;
}

.attention button :deep(svg) {
  width: 13px;
  height: 13px;
}

.disclaimer {
  margin-top: 18px;
  font-size: 10px;
  color: var(--color-secondary);
  line-height: 1.6;
}

@media (max-width: 690px) {
  .facts dd {
    font-size: 14px;
  }
  .facts dt {
    font-size: 11px;
  }
  .quote {
    font-size: 13px;
  }
}

@media (max-width: 390px) {
  .attention {
    flex-wrap: wrap;
  }
}
</style>
